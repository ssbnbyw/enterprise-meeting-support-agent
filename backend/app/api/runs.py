import json
from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas.runs import RunResumeInput
from app.models import AgentRun, AppUser, ApprovalRequest, Meeting, Member, Ticket
from app.observability.trace_store import enqueue_trace
from app.observability.tracing import span
from app.services.approvals import (
    ApprovalConflict,
    ApprovalForbidden,
    create_access_request,
    decide_access_request,
)
from app.services.auth import ROLE_SUPPORT
from app.services.identity import get_current_identity, require_support_or_admin
from app.services.members import resolve_member_reference
from app.services.tickets import (
    ALLOWED_STATUS_TRANSITIONS,
    InvalidTicketReference,
    InvalidTicketTransition,
    update_ticket_details,
    update_ticket_status,
)

router = APIRouter(tags=["agent-runs"])

RUN_TICKET_STATUS = {
    "waiting_for_input": "waiting_for_applicant",
    "waiting_for_approval": "waiting_approval",
    "ready_to_reply": "in_progress",
    "access_granted": "in_progress",
    "approval_rejected": "escalated",
    "escalated": "escalated",
}


def persist_run_status(session_factory: Any, run_id: str, ticket_id: str, final_status: str) -> None:
    with session_factory() as session:
        current_run = session.get(AgentRun, run_id)
        ticket = session.get(Ticket, ticket_id)
        if current_run is not None:
            current_run.status = final_status
        if ticket is not None and final_status in RUN_TICKET_STATUS:
            target_status = RUN_TICKET_STATUS[final_status]
            if ticket.status != target_status:
                try:
                    if (
                        target_status not in ALLOWED_STATUS_TRANSITIONS[ticket.status]
                        and "in_progress" in ALLOWED_STATUS_TRANSITIONS[ticket.status]
                    ):
                        update_ticket_status(
                            session,
                            tenant_id=ticket.tenant_id,
                            ticket_id=ticket.id,
                            new_status="in_progress",
                        )
                    update_ticket_status(
                        session,
                        tenant_id=ticket.tenant_id,
                        ticket_id=ticket.id,
                        new_status=target_status,
                    )
                except InvalidTicketTransition:
                    pass
        session.commit()


def encode_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def run_event_stream(
    graph: Any,
    initial_state: dict[str, Any],
    thread_id: str,
    on_finished: Callable[[str], None] | None = None,
    trace_id: str | None = None,
    *,
    trace_path: str | None = None,
    trace_route: str | None = None,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> Iterator[str]:
    from app.observability.tracing import (
        get_trace_id, log_trace, record_error, set_trace_context, start_trace,
    )
    trace_id = trace_id or get_trace_id()
    trace = start_trace(trace_id, method="POST", path=trace_path or "/agent-runs/stream")
    if tenant_id or user_id:
        set_trace_context(tenant_id=tenant_id, user_id=user_id)
    config = {"configurable": {"thread_id": thread_id}}
    final_status = "failed"
    interrupt_status = "waiting_for_input"
    workflow_error: str | None = None
    try:
        with span("workflow.stream", thread_id=thread_id) as stream_span:
            for update in graph.stream(initial_state, config, stream_mode="updates"):
                for node, values in update.items():
                    if node == "__interrupt__":
                        for item in values:
                            interrupt_value = item.value if isinstance(item.value, dict) else {}
                            if interrupt_value.get("kind") == "recording_access_approval":
                                interrupt_status = "waiting_for_approval"
                            stream_span["interrupt_kind"] = interrupt_value.get("kind")
                            if interrupt_value.get("missing_fields"):
                                stream_span["missing_fields"] = interrupt_value.get("missing_fields")
                            trace["spans"].append({
                                "span": "workflow.interrupt", "duration_ms": 0.0,
                                "kind": interrupt_value.get("kind"),
                                "missing_fields": interrupt_value.get("missing_fields"),
                                "eligible_approver_ids": interrupt_value.get("eligible_approver_ids"),
                            })
                            yield encode_sse("interrupt", item.value)
                    else:
                        node_status = values.get("status") if isinstance(values, dict) else None
                        trace["spans"].append({
                            "span": f"workflow.{node}", "duration_ms": 0.0,
                            "status": node_status, "observed_step": True,
                        })
                        yield encode_sse("step", {"node": node, "status": node_status})
            snapshot = graph.get_state(config)
            state = snapshot.values
            final_status = interrupt_status if snapshot.next else state.get("status", "completed")
            stream_span["final_status"] = final_status
            stream_span["interrupted"] = bool(snapshot.next)
            stream_span["diagnosis"] = state.get("diagnosis")
        yield encode_sse(
            "completed",
            {
                "status": state.get("status", "completed"),
                "diagnosis": state.get("diagnosis"),
                "reply_draft": state.get("reply_draft"),
                "next_action": state.get("next_action"),
                "evidence": state.get("evidence", []),
                "interrupted": bool(snapshot.next),
                "trace_id": trace["trace_id"],
            },
        )
    except Exception as error:
        workflow_error = type(error).__name__
        record_error(error, stage="workflow")
        yield encode_sse("error", {"code": "workflow_execution_failed", "trace_id": trace["trace_id"]})
    finally:
        payload = log_trace(trace, method="POST", path=trace_path or "/agent-runs/stream",
                            status=200, stream_status=final_status)
        if trace_path is not None and payload is not None:
            enqueue_trace(
                trace, method="POST", path=trace_path, route=trace_route or trace_path,
                status_code=200, error=workflow_error,
            )
        if on_finished is not None:
            on_finished(final_status)


@router.post(
    "/tickets/{ticket_id}/diagnose",
    status_code=status.HTTP_200_OK,
    response_class=StreamingResponse,
)
def start_diagnosis(
    ticket_id: str,
    request: Request,
    tenant_id: str = Query(min_length=1),
    session: Session = Depends(get_session),
) -> StreamingResponse:
    require_support_or_admin()
    ticket = session.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == tenant_id)
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")
    graph = getattr(request.app.state, "workflow_graph", None)
    if graph is None:
        raise HTTPException(status_code=503, detail="workflow runtime is not ready")

    thread_id = str(uuid4())
    applicant_member_id = ticket.applicant_member_id
    if not applicant_member_id and ticket.applicant_user_id:
        applicant_user = session.get(AppUser, ticket.applicant_user_id)
        if applicant_user is not None and applicant_user.member_id:
            applicant_member_id = applicant_user.member_id
            ticket.applicant_member_id = applicant_member_id
    agent_run = AgentRun(ticket_id=ticket.id, thread_id=thread_id, status="running")
    session.add(agent_run)
    session.commit()
    run_id = agent_run.id
    initial_state = {
        "ticket_id": ticket.id,
        "tenant_id": tenant_id,
        "applicant_member_id": applicant_member_id,
        "recording_asset_id": ticket.recording_asset_id,
        "description": ticket.description,
        "status": "running",
    }
    def persist_status(final_status: str) -> None:
        persist_run_status(request.app.state.session_factory, run_id, ticket.id, final_status)

    identity = get_current_identity()
    return StreamingResponse(
        run_event_stream(
            graph, initial_state, thread_id, persist_status,
            getattr(getattr(request, "state", None), "trace_id", None),
            trace_path=f"/tickets/{ticket.id}/diagnose",
            trace_route="/tickets/{ticket_id}/diagnose",
            tenant_id=tenant_id,
            user_id=identity.user_id if identity.authenticated else None,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Agent-Run-Id": run_id},
    )


@router.post("/agent-runs/{run_id}/resume", response_class=StreamingResponse)
def resume_diagnosis(
    run_id: str,
    body: RunResumeInput,
    request: Request,
    tenant_id: str = Query(min_length=1),
    actor_member_id: str | None = Header(default=None, alias="X-Demo-Actor-Id"),
    session: Session = Depends(get_session),
) -> StreamingResponse:
    require_support_or_admin()
    identity = get_current_identity()
    if identity.authenticated and body.action == "approval":
        if not identity.member_id:
            raise HTTPException(
                status_code=403,
                detail="当前账号未绑定企业成员，无法作为审批人；请改用已绑定审批成员的账号登录（演示可用 creator@northstar.example）",
            )
        actor_member_id = identity.member_id
    agent_run = session.scalar(
        select(AgentRun)
        .join(Ticket, Ticket.id == AgentRun.ticket_id)
        .where(AgentRun.id == run_id, Ticket.tenant_id == tenant_id)
    )
    if agent_run is None:
        raise HTTPException(status_code=404, detail="agent run not found")
    graph = getattr(request.app.state, "workflow_graph", None)
    if graph is None:
        raise HTTPException(status_code=503, detail="workflow runtime is not ready")
    config = {"configurable": {"thread_id": agent_run.thread_id}}
    snapshot = graph.get_state(config)
    if not snapshot.next or not snapshot.tasks or not snapshot.tasks[0].interrupts:
        raise HTTPException(status_code=409, detail="agent run is not waiting for input")
    interrupt_value = snapshot.tasks[0].interrupts[0].value

    if body.action == "information":
        if interrupt_value.get("kind") != "request_information" or body.answers is None:
            raise HTTPException(status_code=409, detail="run is not waiting for information")
        required = set(interrupt_value.get("missing_fields", []))
        if not body.answers or set(body.answers) - required:
            raise HTTPException(status_code=422, detail="answers must match requested fields")
        changes: dict[str, str | None] = {}
        canonical_answers = {key: value.strip() for key, value in body.answers.items() if isinstance(value, str)}
        if "applicant_member_id" in canonical_answers:
            raw_applicant = canonical_answers["applicant_member_id"]
            member = resolve_member_reference(session, raw_applicant)
            if member is None and raw_applicant.lower() in {"我", "本人", "申请人", "applicant", "me", "self"}:
                ticket = session.get(Ticket, agent_run.ticket_id)
                if ticket is not None and ticket.applicant_user_id:
                    applicant_user = session.get(AppUser, ticket.applicant_user_id)
                    if applicant_user is not None and applicant_user.member_id:
                        member = session.get(Member, applicant_user.member_id)
            if member is None:
                raise HTTPException(
                    status_code=422,
                    detail="申请人不存在：请填写有效的成员 ID、姓名或邮箱（演示可用 member-applicant / Kai Zhang / kai@northstar.example）",
                )
            canonical_answers["applicant_member_id"] = member.id
            changes["applicant_member_id"] = member.id
        if "recording_asset_id" in canonical_answers:
            changes["recording_asset_id"] = canonical_answers["recording_asset_id"]
        if meeting_no := canonical_answers.get("meeting_no"):
            meeting = session.scalar(
                select(Meeting).where(
                    Meeting.tenant_id == tenant_id,
                    Meeting.meeting_no == meeting_no,
                )
            )
            if meeting is None:
                raise HTTPException(status_code=422, detail="会议号未在当前租户找到，请填写例如 846-210-375")
            changes["meeting_id"] = meeting.id
        try:
            update_ticket_details(
                session,
                tenant_id=tenant_id,
                ticket_id=agent_run.ticket_id,
                changes=changes,
            )
        except InvalidTicketReference as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        resume_value: dict[str, Any] = canonical_answers
    else:
        if interrupt_value.get("kind") != "recording_access_approval":
            raise HTTPException(status_code=409, detail="run is not waiting for approval")
        if not actor_member_id:
            raise HTTPException(status_code=422, detail="approver identity is required")
        if actor_member_id not in interrupt_value.get("eligible_approver_ids", []):
            raise HTTPException(status_code=403, detail="actor is not an eligible approver")
        if body.decision is None:
            raise HTTPException(status_code=422, detail="approval decision is required")
        recording_asset_id = interrupt_value.get("recording_asset_id")
        if not isinstance(recording_asset_id, str):
            raise HTTPException(status_code=409, detail="approval interrupt has no recording asset")
        try:
            approval = session.scalar(
                select(ApprovalRequest).where(ApprovalRequest.agent_run_id == run_id)
            )
            if approval is None:
                approval = create_access_request(
                    session,
                    tenant_id=tenant_id,
                    ticket_id=agent_run.ticket_id,
                    recording_asset_id=recording_asset_id,
                    idempotency_key=f"agent-run-{run_id}-access",
                    agent_run_id=run_id,
                )
            decide_access_request(
                session,
                tenant_id=tenant_id,
                approval_id=approval.id,
                actor_member_id=actor_member_id,
                decision=body.decision,
                note=body.note,
            )
        except ApprovalForbidden as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except ApprovalConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        resume_value = {"actor_member_id": actor_member_id, "decision": body.decision}

    def persist_status(final_status: str) -> None:
        persist_run_status(
            request.app.state.session_factory,
            run_id,
            agent_run.ticket_id,
            final_status,
        )

    agent_run.status = "running"
    session.commit()
    return StreamingResponse(
        run_event_stream(
            graph, Command(resume=resume_value), agent_run.thread_id, persist_status,
            getattr(getattr(request, "state", None), "trace_id", None),
            trace_path=f"/agent-runs/{run_id}/resume",
            trace_route="/agent-runs/{run_id}/resume",
            tenant_id=tenant_id,
            user_id=identity.user_id if identity.authenticated else None,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Agent-Run-Id": run_id},
    )

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ApprovalRequest, AuditEvent, RecordingAsset, Ticket
from app.policies.recording_access import AccessOutcome, evaluate_recording_access
from app.services.tickets import TicketNotFound, update_ticket_status
from app.observability.tracing import get_trace_id


class ApprovalConflict(Exception):
    pass


class ApprovalForbidden(Exception):
    pass


class ApprovalNotFound(Exception):
    pass


def create_access_request(
    session: Session,
    *,
    tenant_id: str,
    ticket_id: str,
    recording_asset_id: str,
    idempotency_key: str,
    agent_run_id: str | None = None,
) -> ApprovalRequest:
    existing = session.scalar(
        select(ApprovalRequest).where(ApprovalRequest.idempotency_key == idempotency_key)
    )
    if existing is not None:
        same_request = (
            existing.tenant_id == tenant_id
            and existing.ticket_id == ticket_id
            and existing.recording_asset_id == recording_asset_id
        )
        if not same_request:
            raise ApprovalConflict("idempotency key is already used for another request")
        return existing

    ticket = session.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == tenant_id)
    )
    if ticket is None:
        raise TicketNotFound
    if ticket.applicant_member_id is None or ticket.recording_asset_id != recording_asset_id:
        raise ApprovalConflict("ticket is missing applicant or matching recording context")
    if ticket.status not in {"open", "in_progress"}:
        raise ApprovalConflict("ticket cannot enter approval from its current status")

    decision = evaluate_recording_access(
        session,
        tenant_id=tenant_id,
        applicant_member_id=ticket.applicant_member_id,
        recording_asset_id=recording_asset_id,
    )
    if decision.outcome != AccessOutcome.APPROVAL_REQUIRED or not decision.can_create_request:
        raise ApprovalConflict("current recording policy does not allow an access request")

    request = ApprovalRequest(
        tenant_id=tenant_id,
        ticket_id=ticket_id,
        recording_asset_id=recording_asset_id,
        requested_by_member_id=ticket.applicant_member_id,
        status="pending",
        idempotency_key=idempotency_key,
        operation="add_recording_access",
        agent_run_id=agent_run_id,
        payload={"applicant_member_id": ticket.applicant_member_id},
    )
    session.add(request)
    if ticket.status == "open":
        update_ticket_status(
            session, tenant_id=tenant_id, ticket_id=ticket_id, new_status="in_progress"
        )
    update_ticket_status(
        session, tenant_id=tenant_id, ticket_id=ticket_id, new_status="waiting_approval"
    )
    session.flush()

    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            ticket_id=ticket_id,
            action="access_request_created",
            target_type="recording_asset",
            target_id=recording_asset_id,
            outcome="pending",
            trace_id=get_trace_id(),
            details={"approval_request_id": request.id, "idempotency_key": idempotency_key},
        )
    )
    return request


def decide_access_request(
    session: Session,
    *,
    tenant_id: str,
    approval_id: str,
    actor_member_id: str,
    decision: str,
    note: str,
) -> ApprovalRequest:
    request = session.scalar(
        select(ApprovalRequest)
        .where(ApprovalRequest.id == approval_id, ApprovalRequest.tenant_id == tenant_id)
        .with_for_update()
    )
    if request is None:
        raise ApprovalNotFound
    if decision not in {"approved", "rejected"}:
        raise ApprovalConflict("unsupported approval decision")
    if request.status != "pending":
        if (
            request.decided_by_member_id == actor_member_id
            and request.status == ("executed" if decision == "approved" else "rejected")
        ):
            return request
        raise ApprovalConflict("approval request is no longer pending")

    applicant_id = request.payload.get("applicant_member_id")
    if not isinstance(applicant_id, str):
        raise ApprovalConflict("approval request is missing its applicant")
    current = evaluate_recording_access(
        session,
        tenant_id=tenant_id,
        applicant_member_id=applicant_id,
        recording_asset_id=request.recording_asset_id,
    )
    if current.outcome != AccessOutcome.APPROVAL_REQUIRED:
        raise ApprovalConflict("recording policy changed while approval was pending")
    if actor_member_id not in current.eligible_approver_ids:
        raise ApprovalForbidden("actor is not currently eligible to approve this recording")

    now = datetime.now(timezone.utc)
    request.decided_by_member_id = actor_member_id
    request.decision_note = note
    request.decided_at = now
    request.version += 1
    request.status = "rejected"
    if decision == "approved":
        asset = session.scalar(
            select(RecordingAsset)
            .where(
                RecordingAsset.id == request.recording_asset_id,
                RecordingAsset.tenant_id == tenant_id,
            )
            .with_for_update()
        )
        if asset is None:
            raise ApprovalConflict("recording asset disappeared before execution")
        if applicant_id not in asset.allowed_member_ids:
            asset.allowed_member_ids = [*asset.allowed_member_ids, applicant_id]
        request.status = "executed"

    ticket = session.get(Ticket, request.ticket_id)
    if ticket is None or ticket.tenant_id != tenant_id:
        raise ApprovalConflict("ticket disappeared before decision")
    if ticket.status == "waiting_approval":
        ticket.status = "in_progress"

    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            ticket_id=request.ticket_id,
            action="access_request_decided",
            target_type="approval_request",
            target_id=request.id,
            actor_member_id=actor_member_id,
            outcome=request.status,
            trace_id=get_trace_id(),
            details={"decision": decision, "note": note},
        )
    )
    if decision == "approved":
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                ticket_id=request.ticket_id,
                action="recording_access_granted",
                target_type="recording_asset",
                target_id=request.recording_asset_id,
                actor_member_id=actor_member_id,
                outcome="success",
                trace_id=get_trace_id(),
                details={"applicant_member_id": applicant_id},
            )
        )
    session.flush()
    return request


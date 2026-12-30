import re
import secrets
import json
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas.conversations import (
    ConfirmCreate, ConversationRead, DraftRead, DraftUpdate, MessageCreate, MessageRead,
)
from app.api.schemas.tickets import TicketRead
from app.models import AuditEvent, Conversation, ConversationMessage, Meeting, Ticket
from app.observability.trace_store import enqueue_trace
from app.observability.tracing import get_trace_id, log_trace, record_error, set_trace_context, span, start_trace
from app.services.assistant import generate_reply
from app.models.ticket import compute_sla_due
from app.services.auth import ROLE_APPLICANT, ROLE_KNOWLEDGE_ADMIN
from app.services.identity import acting_as, get_current_identity
from app.services.drafts import build_ticket_draft
from app.services.notifications import notify_ticket_created

router = APIRouter(prefix="/conversations", tags=["conversations"])
SessionDependency = Annotated[Session, Depends(get_session)]
DEFAULT_TENANT = "tenant-northstar"


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"


def _get_conversation(session: Session, tenant_id: str, conversation_id: str) -> Conversation:
    conversation = session.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.tenant_id == tenant_id
    ))
    if conversation is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    identity = get_current_identity()
    if identity.authenticated and identity.role == ROLE_APPLICANT:
        if conversation.created_by_user_id != identity.user_id:
            raise HTTPException(status_code=404, detail="conversation not found")
    return conversation


def _read(session: Session, conversation: Conversation) -> dict:
    messages = session.scalars(select(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation.id
    ).order_by(ConversationMessage.created_at, ConversationMessage.id)).all()
    return {"id": conversation.id, "tenant_id": conversation.tenant_id,
            "status": conversation.status, "messages": messages}


@router.get("")
def list_conversations(session: SessionDependency, tenant_id: str = DEFAULT_TENANT,
                       limit: int = 30) -> list[dict]:
    identity = get_current_identity()
    if identity.authenticated and identity.role == ROLE_KNOWLEDGE_ADMIN:
        raise HTTPException(status_code=403, detail="当前账号角色无权查看会话")
    bounded_limit = max(1, min(limit, 100))
    statement = select(Conversation).where(Conversation.tenant_id == tenant_id)
    if identity.authenticated and identity.role == ROLE_APPLICANT:
        statement = statement.where(Conversation.created_by_user_id == identity.user_id)
    conversations = session.scalars(
        statement.order_by(Conversation.updated_at.desc(), Conversation.created_at.desc()).limit(bounded_limit)
    ).all()
    summaries: list[dict] = []
    for conversation in conversations:
        messages = session.scalars(select(ConversationMessage).where(
            ConversationMessage.conversation_id == conversation.id
        ).order_by(ConversationMessage.created_at, ConversationMessage.id)).all()
        first_user = next((item for item in messages if item.role == "user"), None)
        last_message = messages[-1] if messages else None
        title = (first_user.content.strip()[:60] if first_user is not None else "新会话")
        summaries.append({
            "id": conversation.id,
            "tenant_id": conversation.tenant_id,
            "status": conversation.status,
            "title": title or "新会话",
            "preview": (last_message.content.strip()[:120] if last_message is not None else ""),
            "message_count": len(messages),
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
            "has_draft": bool(conversation.draft),
        })
    return summaries


@router.post("", response_model=ConversationRead, status_code=201)
def create_conversation(session: SessionDependency, tenant_id: str = DEFAULT_TENANT) -> dict:
    identity = get_current_identity()
    if identity.authenticated and identity.role == ROLE_KNOWLEDGE_ADMIN:
        raise HTTPException(status_code=403, detail="当前账号角色无权发起会话")
    conversation = Conversation(
        tenant_id=tenant_id,
        created_by_user_id=identity.user_id if identity.authenticated else None,
    )
    session.add(conversation)
    session.flush()
    return _read(session, conversation)


@router.get("/{conversation_id}", response_model=ConversationRead)
def read_conversation(conversation_id: str, session: SessionDependency,
                      tenant_id: str = DEFAULT_TENANT) -> dict:
    return _read(session, _get_conversation(session, tenant_id, conversation_id))


@router.post("/{conversation_id}/messages", response_model=ConversationRead)
def send_message(conversation_id: str, payload: MessageCreate, request: Request, session: SessionDependency,
                 tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    if conversation.status == "submitted":
        raise HTTPException(status_code=409, detail="ticket already submitted")
    prior_user_messages = session.scalars(select(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation.id,
        ConversationMessage.role == "user").order_by(ConversationMessage.created_at, ConversationMessage.id)).all()
    latest_created = session.scalar(select(ConversationMessage.created_at).where(
        ConversationMessage.conversation_id == conversation.id
    ).order_by(ConversationMessage.created_at.desc()).limit(1))

    def _next_message_time() -> datetime:
        nonlocal latest_created
        candidate = datetime.now(timezone.utc)
        if latest_created is not None:
            existing = latest_created if latest_created.tzinfo is not None else latest_created.replace(tzinfo=timezone.utc)
            if candidate <= existing:
                candidate = existing + timedelta(microseconds=1)
        latest_created = candidate
        return candidate

    user_time = _next_message_time()
    user_message = ConversationMessage(conversation_id=conversation.id, role="user", content=payload.content,
                                       created_at=user_time)
    session.add(user_message)
    session.flush()
    graph = getattr(request.app.state, "conversation_graph", None)
    if graph is not None:
        graph.invoke({"tenant_id": tenant_id, "conversation_id": conversation.id,
                      "history": [payload.content]},
                     {"configurable": {"thread_id": f"{tenant_id}:{conversation.id}"}})
    provider = getattr(request.app.state, "model_provider", None)
    with span("conversation.answer", history_turns=len(prior_user_messages)) as answer_span:
        reply = generate_reply(
            session,
            provider,
            tenant_id=tenant_id,
            query=payload.content,
            history=[message.content for message in prior_user_messages],
            answer_mode=getattr(request.app.state, "answer_mode", "extractive"),
        )
        answer_span["answered"] = bool(reply.meta.get("answered"))
        answer_span["intent"] = reply.meta.get("intent")
    with span("conversation.persist", citations=len(reply.citations)):
        session.add(ConversationMessage(conversation_id=conversation.id, role="assistant",
                                        content=reply.content, citations=reply.citations, meta=reply.meta,
                                        created_at=_next_message_time()))
        session.flush()
    return _read(session, conversation)


@router.post("/{conversation_id}/messages/stream", response_class=StreamingResponse)
def stream_message(conversation_id: str, payload: MessageCreate, request: Request,
                   session: SessionDependency, tenant_id: str = DEFAULT_TENANT) -> StreamingResponse:
    trace_id = getattr(getattr(request, "state", None), "trace_id", None) or get_trace_id()
    captured_identity = get_current_identity()

    def events():
        trace = start_trace(trace_id, method="POST", path=f"/conversations/{conversation_id}/messages/stream")
        if captured_identity.authenticated:
            set_trace_context(tenant_id=captured_identity.tenant_id, user_id=captured_identity.user_id)
        else:
            set_trace_context(tenant_id=tenant_id)
        stream_path = f"/conversations/{conversation_id}/messages/stream"
        engine = getattr(request.app.state, "engine", None)
        yield _sse("status", {"status": "retrieving", "conversation_id": conversation_id, "trace_id": trace["trace_id"]})
        try:
            with acting_as(captured_identity):
                result = send_message(conversation_id, payload, request, session, tenant_id)
            session.commit()
            messages = [MessageRead.model_validate(item).model_dump(mode="json") for item in result["messages"]]
            yield _sse("message", {"messages": messages, "trace_id": trace["trace_id"]})
            yield _sse("completed", {"status": result["status"], "conversation_id": conversation_id,
                                     "trace_id": trace["trace_id"]})
            log_trace(trace, method="POST", path=stream_path, status=200)
            enqueue_trace(trace, method="POST", path=stream_path,
                          route="/conversations/{conversation_id}/messages/stream", status_code=200)
        except HTTPException as error:
            session.rollback()
            record_error(f"http_{error.status_code}", stage="stream")
            yield _sse("error", {"code": f"conversation_http_{error.status_code}", "trace_id": trace["trace_id"]})
            log_trace(trace, method="POST", path=stream_path, status=error.status_code,
                      error=f"http_{error.status_code}")
            enqueue_trace(trace, method="POST", path=stream_path,
                          route="/conversations/{conversation_id}/messages/stream",
                          status_code=error.status_code, error=f"http_{error.status_code}")
        except Exception as error:
            session.rollback()
            record_error(error, stage="stream")
            yield _sse("error", {"code": "conversation_processing_failed", "trace_id": trace["trace_id"]})
            log_trace(trace, method="POST", path=stream_path, status=500, error=type(error).__name__)
            enqueue_trace(trace, method="POST", path=stream_path,
                          route="/conversations/{conversation_id}/messages/stream",
                          status_code=500, error=type(error).__name__)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/{conversation_id}/draft", response_model=DraftRead)
def create_draft(conversation_id: str, session: SessionDependency,
                 tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    if conversation.status == "submitted":
        raise HTTPException(status_code=409, detail="ticket already submitted")
    try:
        draft = build_ticket_draft(session, tenant_id=tenant_id, conversation=conversation)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    conversation.draft = draft
    conversation.confirmation_token = secrets.token_urlsafe(24)
    conversation.status = "draft"
    session.flush()
    return {"draft": draft, "confirmation_token": conversation.confirmation_token}


@router.patch("/{conversation_id}/draft", response_model=DraftRead)
def edit_draft(conversation_id: str, payload: DraftUpdate, session: SessionDependency,
               tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    if not conversation.draft or conversation.status == "submitted":
        raise HTTPException(status_code=409, detail="draft is not editable")
    conversation.draft = {**conversation.draft, **payload.model_dump()}
    session.flush()
    return {"draft": conversation.draft, "confirmation_token": conversation.confirmation_token}


@router.delete("/{conversation_id}/draft", status_code=204)
def cancel_draft(conversation_id: str, session: SessionDependency,
                 tenant_id: str = DEFAULT_TENANT) -> None:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    if conversation.status == "submitted":
        raise HTTPException(status_code=409, detail="submitted ticket cannot be cancelled")
    conversation.draft = None
    conversation.confirmation_token = None
    conversation.status = "active"


@router.post("/{conversation_id}/draft/associate/{ticket_id}")
def associate_related_ticket(conversation_id: str, ticket_id: str, session: SessionDependency,
                             tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    ticket = session.scalar(select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == tenant_id))
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")
    if ticket.status == "resolved":
        raise HTTPException(status_code=409, detail="resolved ticket cannot be associated")
    if not conversation.draft:
        raise HTTPException(status_code=409, detail="draft is not available")
    conversation.draft = {**conversation.draft, "ticket_id": ticket.id}
    conversation.status = "submitted"
    return {"ticket": TicketRead.model_validate(ticket), "associated": True}


@router.post("/{conversation_id}/confirm", status_code=201)
def confirm_draft(conversation_id: str, payload: ConfirmCreate, session: SessionDependency,
                  tenant_id: str = DEFAULT_TENANT,
                  idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)] = "") -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    existing_ticket = session.scalar(select(Ticket).where(Ticket.conversation_id == conversation.id))
    if existing_ticket is not None:
        conversation.status = "submitted"
        conversation.draft = {**(conversation.draft or {}), "ticket_id": existing_ticket.id}
        return {"ticket": TicketRead.model_validate(existing_ticket), "created": False}
    if conversation.status == "submitted" and conversation.draft and conversation.draft.get("ticket_id"):
        ticket = session.get(Ticket, conversation.draft["ticket_id"])
        if ticket:
            return {"ticket": TicketRead.model_validate(ticket), "created": False}
    if conversation.status != "draft" or not secrets.compare_digest(conversation.confirmation_token or "", payload.confirmation_token):
        raise HTTPException(status_code=403, detail="有效的工单确认凭证是必需的")
    meeting_id = None
    meeting_no = conversation.draft.get("meeting_no", "").strip()
    if meeting_no and not re.fullmatch(r"\d{3}-\d{3}-\d{3}", meeting_no):
        raise HTTPException(status_code=422, detail="会议号格式应为 000-000-000")
    if meeting_no:
        meeting = session.scalar(select(Meeting).where(Meeting.tenant_id == tenant_id,
            Meeting.meeting_no == meeting_no))
        if meeting is None:
            raise HTTPException(status_code=422, detail="会议号未在当前租户演示数据中找到")
        meeting_id = meeting.id
    claimed = session.execute(update(Conversation).where(
        Conversation.id == conversation.id,
        Conversation.tenant_id == tenant_id,
        Conversation.status == "draft",
        Conversation.confirmation_token == payload.confirmation_token,
    ).values(status="creating"))
    if claimed.rowcount != 1:
        existing_ticket = session.scalar(select(Ticket).where(Ticket.conversation_id == conversation.id))
        if existing_ticket is not None:
            return {"ticket": TicketRead.model_validate(existing_ticket), "created": False}
        raise HTTPException(status_code=409, detail="工单草稿正在提交或已失效")
    identity = get_current_identity()
    created_at = datetime.now(timezone.utc)
    with span("ticket.create", conversation_id=conversation.id, priority=conversation.draft["priority"]) as create_span:
        ticket = Ticket(tenant_id=tenant_id, meeting_id=meeting_id, conversation_id=conversation.id,
                        title=conversation.draft["title"],
                        description=conversation.draft["description"], category=conversation.draft["category"],
                        priority=conversation.draft["priority"],
                        created_at=created_at,
                        sla_due_at=compute_sla_due(conversation.draft["priority"], created_at),
                        applicant_user_id=identity.user_id if identity.authenticated else None)
        session.add(ticket)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            existing_ticket = session.scalar(select(Ticket).where(Ticket.conversation_id == conversation_id))
            if existing_ticket is not None and existing_ticket.tenant_id == tenant_id:
                return {"ticket": TicketRead.model_validate(existing_ticket), "created": False}
            raise
        create_span["ticket_id"] = ticket.id
    conversation.status = "submitted"
    conversation.draft = {**conversation.draft, "ticket_id": ticket.id, "idempotency_key": idempotency_key}
    session.add(AuditEvent(
        tenant_id=tenant_id, ticket_id=ticket.id, action="ticket_created",
        target_type="ticket", target_id=ticket.id, outcome="success",
        trace_id=get_trace_id(),
        details={"source": "conversation_confirm", "category": ticket.category,
                 "priority": ticket.priority, "idempotency_key": idempotency_key},
    ))
    notify_ticket_created(session, ticket)
    session.flush()
    return {"ticket": TicketRead.model_validate(ticket), "created": True}

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas.tickets import (
    TicketAssignInput,
    TicketDetailsUpdate,
    TicketInternalUpdate,
    TicketRead,
    TicketReplyCreate,
    TicketStatusUpdate,
)
from app.api.schemas.conversations import MessageRead
from app.models import AgentRun, Conversation, ConversationMessage
from app.observability.tracing import span
from app.services.auth import ROLE_APPLICANT, ROLE_KNOWLEDGE_ADMIN
from app.services.identity import get_current_identity, require_roles, require_support_or_admin
from app.services.notifications import notify_support_reply, notify_ticket_resolved
from app.services.tickets import (
    InvalidTicketReference,
    InvalidTicketTransition,
    TicketNotFound,
    add_support_reply,
    assign_ticket,
    export_tickets_csv,
    get_ticket,
    list_ticket_audit,
    list_ticket_replies,
    list_tickets,
    ticket_stats,
    update_ticket_details,
    update_ticket_status,
)

router = APIRouter(prefix="/tickets", tags=["tickets"])
SessionDependency = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[TicketRead])
def read_tickets(
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
    status: Annotated[str | None, Query(min_length=1)] = None,
    category: Annotated[str | None, Query(min_length=1)] = None,
    priority: Annotated[str | None, Query(min_length=1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    q: Annotated[str | None, Query(max_length=200)] = None,
    assignee: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    sort: Annotated[str, Query(pattern="^(newest|oldest|priority|sla)$")] = "newest",
) -> list[TicketRead]:
    identity = get_current_identity()
    if identity.authenticated and identity.role == ROLE_KNOWLEDGE_ADMIN:
        raise HTTPException(status_code=403, detail="当前账号角色无权查看工单")
    applicant_filter = identity.user_id if identity.authenticated and identity.role == ROLE_APPLICANT else None
    return list_tickets(session, tenant_id=tenant_id, status=status, limit=limit,
                        category=category, priority=priority, applicant_user_id=applicant_filter,
                        q=q, assignee=assignee, sort=sort)


@router.get("/stats")
def read_ticket_stats(
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
) -> dict:
    require_support_or_admin()
    return ticket_stats(session, tenant_id=tenant_id)


@router.get("/export")
def export_tickets(
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
) -> Response:
    require_support_or_admin()
    content = export_tickets_csv(session, tenant_id=tenant_id)
    return Response(
        content="\ufeff" + content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tickets.csv"'},
    )


def _check_ticket_visibility(ticket) -> None:
    identity = get_current_identity()
    if not identity.authenticated:
        return
    if identity.role == ROLE_APPLICANT and ticket.applicant_user_id != identity.user_id:
        raise HTTPException(status_code=404, detail="ticket not found")


@router.get("/{ticket_id}", response_model=TicketRead)
def read_ticket(ticket_id: str, tenant_id: str, session: SessionDependency) -> TicketRead:
    try:
        ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    _check_ticket_visibility(ticket)
    return TicketRead.model_validate(ticket)


@router.get("/{ticket_id}/context")
def read_ticket_context(ticket_id: str, tenant_id: str, session: SessionDependency) -> dict:
    require_support_or_admin()
    try:
        ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    conversation = session.scalar(select(Conversation).where(
        Conversation.id == ticket.conversation_id, Conversation.tenant_id == tenant_id
    )) if ticket.conversation_id else None
    messages = session.scalars(select(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation.id
    ).order_by(ConversationMessage.created_at, ConversationMessage.id)).all() if conversation else []
    runs = session.scalars(select(AgentRun).where(AgentRun.ticket_id == ticket.id)
                           .order_by(AgentRun.created_at.desc())).all()
    return {"ticket": TicketRead.model_validate(ticket), "conversation_status": conversation.status if conversation else None,
            "draft": conversation.draft if conversation else None,
            "messages": [MessageRead.model_validate(message) for message in messages],
            "replies": [
                {"id": reply.id, "author_role": reply.author_role, "author_name": reply.author_name,
                 "body": reply.body, "created_at": reply.created_at}
                for reply in list_ticket_replies(session, ticket.id)
            ],
            "runs": [{"id": run.id, "status": run.status, "last_error": run.last_error,
                      "thread_id": run.thread_id, "updated_at": run.updated_at} for run in runs]}


@router.patch("/{ticket_id}/details", response_model=TicketRead)
def update_details(
    ticket_id: str,
    tenant_id: str,
    update: TicketDetailsUpdate,
    session: SessionDependency,
) -> TicketRead:
    require_support_or_admin()
    try:
        return update_ticket_details(
            session,
            tenant_id=tenant_id,
            ticket_id=ticket_id,
            changes=update.model_dump(exclude_unset=True),
        )
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except InvalidTicketReference as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.patch("/{ticket_id}/status", response_model=TicketRead)
def update_status(
    ticket_id: str,
    tenant_id: str,
    update: TicketStatusUpdate,
    session: SessionDependency,
) -> TicketRead:
    require_support_or_admin()
    try:
        with span("ticket.status_change", ticket_id=ticket_id, new_status=update.status) as status_span:
            ticket = update_ticket_status(
                session,
                tenant_id=tenant_id,
                ticket_id=ticket_id,
                new_status=update.status,
                actor=update.actor,
                reason=update.reason,
            )
            status_span["ticket_status"] = ticket.status
            if update.status == "resolved":
                notify_ticket_resolved(session, ticket)
        return ticket
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except InvalidTicketTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.patch("/{ticket_id}/assign", response_model=TicketRead)
def assign(ticket_id: str, tenant_id: str, update: TicketAssignInput,
           session: SessionDependency) -> TicketRead:
    identity = require_support_or_admin()
    actor = identity.display_name if identity.authenticated else update.actor
    try:
        ticket = assign_ticket(
            session, tenant_id=tenant_id, ticket_id=ticket_id,
            assignee=update.assignee, actor=actor,
        )
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except InvalidTicketTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return TicketRead.model_validate(ticket)


@router.get("/{ticket_id}/audit")
def read_ticket_audit(ticket_id: str, tenant_id: str, session: SessionDependency) -> list[dict]:
    require_support_or_admin()
    try:
        return list_ticket_audit(session, tenant_id=tenant_id, ticket_id=ticket_id)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error


@router.patch("/{ticket_id}/internal", response_model=TicketRead)
def update_internal(ticket_id: str, tenant_id: str, update: TicketInternalUpdate,
                    session: SessionDependency) -> TicketRead:
    require_support_or_admin()
    try:
        ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(ticket, field, value)
    session.flush()
    return ticket


@router.post("/{ticket_id}/replies")
def create_reply(ticket_id: str, tenant_id: str, payload: TicketReplyCreate,
                 session: SessionDependency) -> dict:
    """Send a reply that the applicant can read on their tracking page."""
    require_support_or_admin()
    try:
        with span("ticket.reply", ticket_id=ticket_id, new_status=payload.new_status or "") as reply_span:
            ticket, reply = add_support_reply(
                session,
                tenant_id=tenant_id,
                ticket_id=ticket_id,
                body=payload.body,
                actor=payload.actor,
                new_status=payload.new_status,
            )
            reply_span["ticket_status"] = ticket.status
            reply_span["reply_id"] = reply.id
        notify_support_reply(session, ticket, reply)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except InvalidTicketTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {
        "ticket": TicketRead.model_validate(ticket),
        "reply": {
            "id": reply.id,
            "ticket_id": reply.ticket_id,
            "author_role": reply.author_role,
            "author_name": reply.author_name,
            "body": reply.body,
            "created_at": reply.created_at,
        },
    }


from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas.tickets import TicketDetailsUpdate, TicketInternalUpdate, TicketRead, TicketStatusUpdate
from app.api.schemas.conversations import MessageRead
from app.models import AgentRun, Conversation, ConversationMessage
from app.services.tickets import (
    InvalidTicketReference,
    InvalidTicketTransition,
    TicketNotFound,
    get_ticket,
    list_tickets,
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
) -> list[TicketRead]:
    return list_tickets(session, tenant_id=tenant_id, status=status, limit=limit,
                        category=category, priority=priority)


@router.get("/{ticket_id}", response_model=TicketRead)
def read_ticket(ticket_id: str, tenant_id: str, session: SessionDependency) -> TicketRead:
    try:
        return get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error


@router.get("/{ticket_id}/context")
def read_ticket_context(ticket_id: str, tenant_id: str, session: SessionDependency) -> dict:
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
            "runs": [{"id": run.id, "status": run.status, "last_error": run.last_error,
                      "thread_id": run.thread_id, "updated_at": run.updated_at} for run in runs]}


@router.patch("/{ticket_id}/details", response_model=TicketRead)
def update_details(
    ticket_id: str,
    tenant_id: str,
    update: TicketDetailsUpdate,
    session: SessionDependency,
) -> TicketRead:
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
    try:
        return update_ticket_status(
            session,
            tenant_id=tenant_id,
            ticket_id=ticket_id,
            new_status=update.status,
            actor=update.actor,
            reason=update.reason,
        )
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except InvalidTicketTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.patch("/{ticket_id}/internal", response_model=TicketRead)
def update_internal(ticket_id: str, tenant_id: str, update: TicketInternalUpdate,
                    session: SessionDependency) -> TicketRead:
    try:
        ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(ticket, field, value)
    session.flush()
    return ticket


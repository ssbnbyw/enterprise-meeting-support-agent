from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas.tickets import TicketDetailsUpdate, TicketRead, TicketStatusUpdate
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
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[TicketRead]:
    return list_tickets(session, tenant_id=tenant_id, status=status, limit=limit)


@router.get("/{ticket_id}", response_model=TicketRead)
def read_ticket(ticket_id: str, tenant_id: str, session: SessionDependency) -> TicketRead:
    try:
        return get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error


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
        )
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except InvalidTicketTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


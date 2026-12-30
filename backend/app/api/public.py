from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas.tickets import PublicReplyCreate, TicketCsatCreate
from app.observability.tracing import set_trace_context
from app.services.notifications import (
    notify_applicant_reply,
    notify_csat_submitted,
)
from app.services.tickets import (
    InvalidTicketReference,
    InvalidTicketTransition,
    TicketNotFound,
    add_applicant_reply,
    build_public_ticket,
    get_ticket_by_token,
    submit_ticket_csat,
)

router = APIRouter(prefix="/public", tags=["public-tracking"])
SessionDependency = Annotated[Session, Depends(get_session)]


@router.get("/tickets/{tracking_token}")
def read_public_ticket(tracking_token: str, session: SessionDependency) -> dict:
    """Capability-URL ticket status page: only holders of the tracking token can read it."""
    try:
        ticket = get_ticket_by_token(session, tracking_token)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    set_trace_context(tenant_id=ticket.tenant_id)
    return build_public_ticket(session, ticket)


@router.post("/tickets/{tracking_token}/replies", status_code=201)
def reply_public_ticket(tracking_token: str, payload: PublicReplyCreate, session: SessionDependency) -> dict:
    """Applicant adds information through the capability URL."""
    try:
        ticket, reply = add_applicant_reply(session, tracking_token=tracking_token, body=payload.body)
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except InvalidTicketTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    set_trace_context(tenant_id=ticket.tenant_id)
    notify_applicant_reply(session, ticket, reply)
    session.flush()
    return {
        "ticket": build_public_ticket(session, ticket),
        "reply": {
            "id": reply.id,
            "author_role": reply.author_role,
            "author_name": reply.author_name,
            "body": reply.body,
            "created_at": reply.created_at,
        },
    }


@router.post("/tickets/{tracking_token}/csat", status_code=201)
def rate_public_ticket(tracking_token: str, payload: TicketCsatCreate, session: SessionDependency) -> dict:
    """Applicant submits satisfaction rating after the ticket is resolved."""
    try:
        ticket = submit_ticket_csat(
            session, tracking_token=tracking_token, rating=payload.rating, comment=payload.comment
        )
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except InvalidTicketReference as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except InvalidTicketTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    set_trace_context(tenant_id=ticket.tenant_id)
    notify_csat_submitted(session, ticket)
    session.flush()
    return build_public_ticket(session, ticket)

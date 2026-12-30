from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, Meeting, Member, RecordingAsset, Ticket


class TicketNotFound(Exception):
    pass


class InvalidTicketReference(Exception):
    pass


class InvalidTicketTransition(Exception):
    pass


ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_progress", "escalated"},
    "in_progress": {"waiting_for_applicant", "waiting_approval", "resolved", "escalated"},
    "waiting_for_applicant": {"in_progress", "escalated"},
    "waiting_approval": {"in_progress", "resolved", "escalated"},
    "escalated": {"in_progress", "resolved"},
    "resolved": set(),
}


def list_tickets(
    session: Session, *, tenant_id: str, status: str | None, limit: int,
    category: str | None = None, priority: str | None = None,
) -> list[Ticket]:
    statement = select(Ticket).where(Ticket.tenant_id == tenant_id)
    if status is not None:
        statement = statement.where(Ticket.status == status)
    if category is not None:
        statement = statement.where(Ticket.category == category)
    if priority is not None:
        statement = statement.where(Ticket.priority == priority)
    return list(session.scalars(statement.order_by(Ticket.created_at.desc()).limit(limit)))


def get_ticket(session: Session, *, tenant_id: str, ticket_id: str) -> Ticket:
    ticket = session.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == tenant_id)
    )
    if ticket is None:
        raise TicketNotFound
    return ticket


def update_ticket_details(
    session: Session,
    *,
    tenant_id: str,
    ticket_id: str,
    changes: dict[str, str | None],
) -> Ticket:
    ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    applicant_id = changes.get("applicant_member_id")
    if "applicant_member_id" in changes and applicant_id is not None:
        if session.get(Member, applicant_id) is None:
            raise InvalidTicketReference("applicant member does not exist")

    meeting_id = changes.get("meeting_id")
    if "meeting_id" in changes and meeting_id is not None:
        meeting = session.get(Meeting, meeting_id)
        if meeting is None or meeting.tenant_id != tenant_id:
            raise InvalidTicketReference("meeting does not belong to this tenant")

    asset_id = changes.get("recording_asset_id")
    if "recording_asset_id" in changes and asset_id is not None:
        asset = session.get(RecordingAsset, asset_id)
        if asset is None or asset.tenant_id != tenant_id:
            raise InvalidTicketReference("recording asset does not belong to this tenant")

    for field_name, value in changes.items():
        setattr(ticket, field_name, value)
    session.flush()
    return ticket


def update_ticket_status(
    session: Session, *, tenant_id: str, ticket_id: str, new_status: str,
    actor: str = "system", reason: str = "workflow status update",
) -> Ticket:
    ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    if new_status not in ALLOWED_STATUS_TRANSITIONS[ticket.status]:
        raise InvalidTicketTransition(f"cannot move ticket from {ticket.status} to {new_status}")
    previous_status = ticket.status
    ticket.status = new_status
    session.add(AuditEvent(tenant_id=tenant_id, ticket_id=ticket_id, action="ticket_status_changed",
        target_type="ticket", target_id=ticket_id, outcome="success",
        details={"from": previous_status, "to": new_status, "actor": actor, "reason": reason}))
    session.flush()
    return ticket


import csv
import io
from datetime import datetime, timedelta, timezone as dt_timezone

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.models import AuditEvent, Meeting, Member, RecordingAsset, Ticket, TicketReply
from app.models.ticket import SLA_HOURS_BY_PRIORITY
from app.observability.tracing import get_trace_id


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

STATUS_LABELS: dict[str, str] = {
    "open": "待处理",
    "in_progress": "处理中",
    "waiting_for_applicant": "等待补充",
    "waiting_approval": "等待审批",
    "resolved": "已解决",
    "escalated": "已转交",
}


def _now() -> datetime:
    return datetime.now(dt_timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=dt_timezone.utc)
    return value.astimezone(dt_timezone.utc)


def list_tickets(
    session: Session,
    *,
    tenant_id: str,
    status: str | None,
    limit: int,
    category: str | None = None,
    priority: str | None = None,
    applicant_user_id: str | None = None,
    q: str | None = None,
    assignee: str | None = None,
    sort: str = "newest",
) -> list[Ticket]:
    statement = select(Ticket).where(Ticket.tenant_id == tenant_id)
    if status is not None:
        statement = statement.where(Ticket.status == status)
    if category is not None:
        statement = statement.where(Ticket.category == category)
    if priority is not None:
        statement = statement.where(Ticket.priority == priority)
    if applicant_user_id is not None:
        statement = statement.where(Ticket.applicant_user_id == applicant_user_id)
    if assignee is not None:
        statement = statement.where(Ticket.assignee == assignee)
    if q:
        needle = f"%{q.strip()}%"
        statement = statement.where(or_(
            Ticket.title.ilike(needle),
            Ticket.description.ilike(needle),
            Ticket.id.ilike(needle),
            Ticket.category.ilike(needle),
            Ticket.assignee.ilike(needle),
        ))
    if sort == "oldest":
        statement = statement.order_by(Ticket.created_at.asc(), Ticket.id.asc())
    elif sort == "priority":
        priority_rank = case(
            (Ticket.priority == "urgent", 0),
            (Ticket.priority == "high", 1),
            (Ticket.priority == "normal", 2),
            else_=3,
        )
        statement = statement.order_by(priority_rank.asc(), Ticket.created_at.desc())
    elif sort == "sla":
        tickets = list(session.scalars(statement))
        tickets.sort(key=lambda ticket: (_aware(ticket.effective_sla_due), ticket.id))
        return tickets[:limit]
    else:
        statement = statement.order_by(Ticket.created_at.desc(), Ticket.id.desc())
    return list(session.scalars(statement.limit(limit)))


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


def add_support_reply(
    session: Session,
    *,
    tenant_id: str,
    ticket_id: str,
    body: str,
    actor: str = "support-agent",
    new_status: str | None = None,
) -> tuple[Ticket, TicketReply]:
    """Persist a user-visible support reply and optionally move ticket status."""
    ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    if new_status is not None and new_status != ticket.status:
        update_ticket_status(
            session,
            tenant_id=tenant_id,
            ticket_id=ticket_id,
            new_status=new_status,
            actor=actor,
            reason="支持回复并更新状态",
        )
    if ticket.first_response_at is None:
        ticket.first_response_at = _now()
    reply = TicketReply(ticket_id=ticket.id, author_role="support", author_name=actor, body=body)
    session.add(reply)
    session.flush()
    return ticket, reply


def add_applicant_reply(session: Session, *, tracking_token: str, body: str) -> tuple[Ticket, TicketReply]:
    """Applicant replies through the capability URL; moves waiting tickets forward."""
    ticket = get_ticket_by_token(session, tracking_token)
    if ticket.status == "resolved":
        raise InvalidTicketTransition("resolved ticket cannot receive more replies")
    if ticket.status in {"open", "waiting_for_applicant"}:
        update_ticket_status(
            session,
            tenant_id=ticket.tenant_id,
            ticket_id=ticket.id,
            new_status="in_progress",
            actor="applicant",
            reason="申请人通过进度页补充信息",
        )
    reply = TicketReply(ticket_id=ticket.id, author_role="applicant", author_name="申请人", body=body)
    session.add(reply)
    session.add(AuditEvent(
        tenant_id=ticket.tenant_id, ticket_id=ticket.id, action="applicant_replied",
        target_type="ticket", target_id=ticket.id, outcome="success", trace_id=get_trace_id(),
        details={"reply_id": reply.id, "length": len(body)},
    ))
    session.flush()
    return ticket, reply


def submit_ticket_csat(
    session: Session, *, tracking_token: str, rating: int, comment: str | None = None,
) -> Ticket:
    if not 1 <= rating <= 5:
        raise InvalidTicketReference("rating must be between 1 and 5")
    ticket = get_ticket_by_token(session, tracking_token)
    if ticket.status != "resolved":
        raise InvalidTicketTransition("only resolved tickets can be rated")
    if ticket.csat_rating is not None:
        raise InvalidTicketTransition("ticket has already been rated")
    ticket.csat_rating = rating
    ticket.csat_comment = comment
    ticket.csat_submitted_at = _now()
    session.add(AuditEvent(
        tenant_id=ticket.tenant_id, ticket_id=ticket.id, action="ticket_csat_submitted",
        target_type="ticket", target_id=ticket.id, outcome="success", trace_id=get_trace_id(),
        details={"rating": rating},
    ))
    session.flush()
    return ticket


def get_ticket_by_token(session: Session, tracking_token: str) -> Ticket:
    ticket = session.scalar(select(Ticket).where(Ticket.tracking_token == tracking_token))
    if ticket is None:
        raise TicketNotFound
    return ticket


def list_ticket_replies(session: Session, ticket_id: str) -> list[TicketReply]:
    return list(
        session.scalars(
            select(TicketReply).where(TicketReply.ticket_id == ticket_id).order_by(TicketReply.created_at, TicketReply.id)
        )
    )


def build_public_ticket(session: Session, ticket: Ticket) -> dict:
    """Return the applicant-visible ticket view and timeline (no internal fields)."""
    timeline: list[dict] = [
        {
            "kind": "created",
            "label": "工单已创建",
            "detail": ticket.title,
            "created_at": ticket.created_at,
        }
    ]
    audits = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.ticket_id == ticket.id, AuditEvent.action == "ticket_status_changed")
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ).all()
    for event in audits:
        details = event.details or {}
        target = details.get("to", ticket.status)
        timeline.append(
            {
                "kind": "status",
                "label": f"状态更新为「{STATUS_LABELS.get(target, target)}」",
                "detail": details.get("reason") or "",
                "status": target,
                "created_at": event.created_at,
            }
        )
    replies = list_ticket_replies(session, ticket.id)
    for reply in replies:
        timeline.append(
            {
                "kind": "reply",
                "label": "支持人员回复" if reply.author_role == "support" else "申请人补充",
                "detail": reply.body,
                "author": reply.author_name,
                "created_at": reply.created_at,
            }
        )
    timeline.sort(key=lambda item: (_aware(item["created_at"]), 0 if item["kind"] == "created" else 1))
    return {
        "ticket": {
            "id": ticket.id,
            "title": ticket.title,
            "category": ticket.category,
            "priority": ticket.priority,
            "status": ticket.status,
            "status_label": STATUS_LABELS.get(ticket.status, ticket.status),
            "meeting_no": ticket.meeting_no,
            "assignee": ticket.assignee,
            "sla_due_at": ticket.effective_sla_due,
            "sla_breached": ticket.sla_breached,
            "created_at": ticket.created_at,
            "resolved_at": ticket.resolved_at,
        },
        "timeline": timeline,
        "replies": [
            {
                "id": reply.id,
                "author_role": reply.author_role,
                "author_name": reply.author_name,
                "body": reply.body,
                "created_at": reply.created_at,
            }
            for reply in replies
        ],
        "can_reply": ticket.status != "resolved",
        "csat": {
            "rating": ticket.csat_rating,
            "comment": ticket.csat_comment,
            "submitted_at": ticket.csat_submitted_at,
        },
        "can_rate": ticket.status == "resolved" and ticket.csat_rating is None,
    }


def update_ticket_status(
    session: Session, *, tenant_id: str, ticket_id: str, new_status: str,
    actor: str = "system", reason: str = "workflow status update",
) -> Ticket:
    ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    if new_status not in ALLOWED_STATUS_TRANSITIONS[ticket.status]:
        raise InvalidTicketTransition(f"cannot move ticket from {ticket.status} to {new_status}")
    previous_status = ticket.status
    ticket.status = new_status
    if new_status == "resolved" and ticket.resolved_at is None:
        ticket.resolved_at = _now()
    session.add(AuditEvent(tenant_id=tenant_id, ticket_id=ticket_id, action="ticket_status_changed",
        target_type="ticket", target_id=ticket_id, outcome="success", trace_id=get_trace_id(),
        details={"from": previous_status, "to": new_status, "actor": actor, "reason": reason}))
    session.flush()
    return ticket


def assign_ticket(session: Session, *, tenant_id: str, ticket_id: str, assignee: str, actor: str = "support") -> Ticket:
    ticket = get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    if ticket.status == "resolved":
        raise InvalidTicketTransition("resolved ticket cannot be reassigned")
    previous = ticket.assignee
    ticket.assignee = assignee.strip()
    session.add(AuditEvent(
        tenant_id=tenant_id, ticket_id=ticket_id, action="ticket_assigned",
        target_type="ticket", target_id=ticket_id, outcome="success", trace_id=get_trace_id(),
        details={"from": previous, "to": ticket.assignee, "actor": actor},
    ))
    session.flush()
    return ticket


def list_ticket_audit(session: Session, *, tenant_id: str, ticket_id: str) -> list[dict]:
    get_ticket(session, tenant_id=tenant_id, ticket_id=ticket_id)
    events = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.tenant_id == tenant_id, AuditEvent.ticket_id == ticket_id)
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ).all()
    return [
        {
            "id": event.id,
            "action": event.action,
            "outcome": event.outcome,
            "details": event.details,
            "trace_id": event.trace_id,
            "actor_member_id": event.actor_member_id,
            "created_at": event.created_at,
        }
        for event in events
    ]


def ticket_stats(session: Session, *, tenant_id: str) -> dict:
    now = _now()
    tickets = list(session.scalars(select(Ticket).where(Ticket.tenant_id == tenant_id)))
    by_status = {status: 0 for status in STATUS_LABELS}
    by_priority: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for ticket in tickets:
        by_status[ticket.status] = by_status.get(ticket.status, 0) + 1
        by_priority[ticket.priority] = by_priority.get(ticket.priority, 0) + 1
        by_category[ticket.category] = by_category.get(ticket.category, 0) + 1

    first_responses: list[float] = []
    resolutions: list[float] = []
    ratings: list[int] = []
    for ticket in tickets:
        created = _aware(ticket.created_at)
        if ticket.first_response_at is not None and created is not None:
            delta = (_aware(ticket.first_response_at) - created).total_seconds() / 60
            if delta >= 0:
                first_responses.append(delta)
        if ticket.resolved_at is not None and created is not None:
            delta = (_aware(ticket.resolved_at) - created).total_seconds() / 60
            if delta >= 0:
                resolutions.append(delta)
        if ticket.csat_rating is not None:
            ratings.append(ticket.csat_rating)

    daily: list[dict] = []
    for offset in range(6, -1, -1):
        day = (now - timedelta(days=offset)).date()
        created_count = sum(
            1 for ticket in tickets
            if _aware(ticket.created_at) is not None and _aware(ticket.created_at).date() == day
        )
        resolved_count = sum(
            1 for ticket in tickets
            if ticket.resolved_at is not None and _aware(ticket.resolved_at).date() == day
        )
        daily.append({"date": day.isoformat(), "created": created_count, "resolved": resolved_count})

    def _avg(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 1) if values else None

    return {
        "total": len(tickets),
        "unresolved": sum(1 for ticket in tickets if ticket.status != "resolved"),
        "by_status": by_status,
        "by_priority": by_priority,
        "by_category": by_category,
        "sla_breached": sum(1 for ticket in tickets if ticket.sla_breached),
        "sla_policy_hours": dict(SLA_HOURS_BY_PRIORITY),
        "avg_first_response_minutes": _avg(first_responses),
        "avg_resolution_minutes": _avg(resolutions),
        "csat_count": len(ratings),
        "csat_average": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "csat_satisfaction_rate": round(sum(1 for value in ratings if value >= 4) / len(ratings), 3) if ratings else None,
        "daily": daily,
        "generated_at": now,
    }


def export_tickets_csv(session: Session, *, tenant_id: str) -> str:
    tickets = list(session.scalars(
        select(Ticket).where(Ticket.tenant_id == tenant_id).order_by(Ticket.created_at.desc())
    ))
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "id", "title", "status", "priority", "category", "assignee", "meeting_no",
        "applicant_member_id", "created_at", "first_response_at", "resolved_at",
        "sla_due_at", "sla_breached", "csat_rating",
    ])
    for ticket in tickets:
        writer.writerow([
            ticket.id, ticket.title, ticket.status, ticket.priority, ticket.category,
            ticket.assignee or "", ticket.meeting_no or "", ticket.applicant_member_id or "",
            ticket.created_at.isoformat() if ticket.created_at else "",
            ticket.first_response_at.isoformat() if ticket.first_response_at else "",
            ticket.resolved_at.isoformat() if ticket.resolved_at else "",
            ticket.effective_sla_due.isoformat() if ticket.effective_sla_due else "",
            str(ticket.sla_breached).lower(), ticket.csat_rating if ticket.csat_rating is not None else "",
        ])
    return buffer.getvalue()

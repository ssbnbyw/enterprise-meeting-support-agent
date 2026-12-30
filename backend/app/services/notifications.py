"""Notification outbox: enqueue ticket events and dispatch via console/webhook.

Delivery is intentionally small and dependency-free. The default ``console``
channel simulates delivery by logging a structured line and marking the record
as sent, which keeps local demos and tests deterministic. Set
``NOTIFY_CHANNEL=webhook`` and ``NOTIFY_WEBHOOK_URL=...`` to POST JSON events
to an external endpoint; failures stay on the record for manual retry.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.request
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppUser, Member, Notification, Ticket, TicketReply
from app.observability.tracing import get_trace_id

_logger = logging.getLogger("app.notifications")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def resolve_channel() -> str:
    configured = os.getenv("NOTIFY_CHANNEL", "").strip().lower()
    if configured in {"console", "webhook"}:
        return configured
    return "webhook" if os.getenv("NOTIFY_WEBHOOK_URL", "").strip() else "console"


def _applicant_recipient(session: Session, ticket: Ticket) -> str | None:
    if ticket.applicant_user_id:
        user = session.get(AppUser, ticket.applicant_user_id)
        if user is not None and user.email:
            return user.email
    if ticket.applicant_member_id:
        member = session.get(Member, ticket.applicant_member_id)
        if member is not None and member.email:
            return member.email
    return None


def _support_recipient(session: Session, ticket: Ticket) -> str | None:
    override = os.getenv("NOTIFY_SUPPORT_EMAIL", "").strip()
    if override:
        return override
    user = session.scalar(
        select(AppUser).where(
            AppUser.tenant_id == ticket.tenant_id,
            AppUser.role.in_(["support", "admin"]),
            AppUser.is_active.is_(True),
        ).order_by(AppUser.email)
    )
    return user.email if user is not None else None


def enqueue_notification(
    session: Session,
    *,
    ticket: Ticket,
    event: str,
    subject: str,
    body: str,
    recipient: str | None = None,
    channel: str | None = None,
) -> Notification:
    record = Notification(
        tenant_id=ticket.tenant_id,
        ticket_id=ticket.id,
        event=event,
        channel=channel or resolve_channel(),
        recipient=recipient,
        subject=subject[:240],
        body=body[:4000],
        status="pending",
        attempts=0,
        trace_id=get_trace_id(),
    )
    session.add(record)
    session.flush()
    return record


def notify_ticket_created(session: Session, ticket: Ticket) -> Notification:
    return enqueue_notification(
        session, ticket=ticket, event="ticket_created",
        subject=f"工单已创建：{ticket.title}",
        body=f"你的工单 {ticket.id} 已创建，当前状态：待处理。我们会在工单进度页同步处理进展与回复。",
        recipient=_applicant_recipient(session, ticket),
    )


def notify_support_reply(session: Session, ticket: Ticket, reply: TicketReply) -> Notification:
    status_hint = "工单已解决，欢迎在进度页评价。" if ticket.status == "resolved" else f"当前状态：{ticket.status}。"
    return enqueue_notification(
        session, ticket=ticket, event="ticket_replied",
        subject=f"你的工单有新回复：{ticket.title}",
        body=f"支持人员回复：{reply.body}\n\n{status_hint}",
        recipient=_applicant_recipient(session, ticket),
    )


def notify_applicant_reply(session: Session, ticket: Ticket, reply: TicketReply) -> Notification:
    return enqueue_notification(
        session, ticket=ticket, event="applicant_replied",
        subject=f"申请人补充了工单：{ticket.title}",
        body=f"申请人在工单 {ticket.id} 补充：{reply.body}",
        recipient=_support_recipient(session, ticket),
    )


def notify_ticket_resolved(session: Session, ticket: Ticket) -> Notification:
    return enqueue_notification(
        session, ticket=ticket, event="ticket_resolved",
        subject=f"工单已解决：{ticket.title}",
        body=f"你的工单 {ticket.id} 已解决，请到进度页查看处理记录并提交满意度评价。",
        recipient=_applicant_recipient(session, ticket),
    )


def notify_csat_submitted(session: Session, ticket: Ticket) -> Notification:
    rating_text = f"{ticket.csat_rating} / 5" if ticket.csat_rating is not None else "未评分"
    return enqueue_notification(
        session, ticket=ticket, event="csat_submitted",
        subject=f"收到新的满意度评价：{ticket.title}",
        body=f"工单 {ticket.id} 收到满意度评价：{rating_text}。{ticket.csat_comment or ''}".strip(),
        recipient=_support_recipient(session, ticket),
    )


def _console_send(notification: Notification) -> None:
    _logger.info(json.dumps({
        "event": "notification_delivered",
        "channel": "console",
        "notification_id": notification.id,
        "tenant_id": notification.tenant_id,
        "ticket_id": notification.ticket_id,
        "event_type": notification.event,
        "recipient": notification.recipient,
        "subject": notification.subject,
    }, ensure_ascii=False))


def _webhook_send(notification: Notification) -> None:
    url = os.getenv("NOTIFY_WEBHOOK_URL", "").strip()
    if not url:
        raise RuntimeError("NOTIFY_WEBHOOK_URL is not configured")
    payload = json.dumps({
        "id": notification.id,
        "tenant_id": notification.tenant_id,
        "ticket_id": notification.ticket_id,
        "event": notification.event,
        "recipient": notification.recipient,
        "subject": notification.subject,
        "body": notification.body,
        "trace_id": notification.trace_id,
        "created_at": notification.created_at.isoformat() if notification.created_at else None,
    }, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=payload, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "meeting-support-notify/1.0"},
    )
    timeout = float(os.getenv("NOTIFY_TIMEOUT_SECONDS", "5"))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if not 200 <= getattr(response, "status", 200) < 300:
            raise RuntimeError(f"webhook returned status {getattr(response, 'status', 'unknown')}")


def deliver_notification(notification: Notification, sender=None) -> Notification:
    """Attempt one delivery and update status/attempts/last_error."""
    resolved_sender = sender
    if resolved_sender is None:
        resolved_sender = _webhook_send if notification.channel == "webhook" else _console_send
    notification.attempts = (notification.attempts or 0) + 1
    try:
        resolved_sender(notification)
        notification.status = "sent"
        notification.sent_at = _now()
        notification.last_error = None
    except Exception as error:
        notification.status = "failed"
        notification.last_error = f"{type(error).__name__}: {error}"[:500]
    return notification


def dispatch_pending_notifications(
    session: Session,
    *,
    tenant_id: str | None = None,
    notification_ids: list[str] | None = None,
    sender=None,
    limit: int = 100,
) -> dict:
    statement = select(Notification).where(Notification.status.in_(["pending", "failed"]))
    if tenant_id is not None:
        statement = statement.where(Notification.tenant_id == tenant_id)
    if notification_ids is not None:
        if not notification_ids:
            return {"dispatched": 0, "sent": 0, "failed": 0, "results": []}
        statement = statement.where(Notification.id.in_(notification_ids))
    records = list(session.scalars(statement.order_by(Notification.created_at.asc()).limit(limit)))
    sent = failed = 0
    results: list[dict] = []
    for record in records:
        if record.status == "failed":
            # Explicit retry is required for previously failed records unless
            # the caller targets specific ids (the retry endpoint).
            continue
        deliver_notification(record, sender=sender)
        if record.status == "sent":
            sent += 1
        else:
            failed += 1
        results.append(serialize_notification(record))
    session.flush()
    return {"dispatched": len(results), "sent": sent, "failed": failed, "results": results}


def retry_notification(session: Session, *, tenant_id: str, notification_id: str, sender=None) -> Notification | None:
    record = session.scalar(
        select(Notification).where(Notification.id == notification_id, Notification.tenant_id == tenant_id)
    )
    if record is None:
        return None
    record.status = "pending"
    session.flush()
    deliver_notification(record, sender=sender)
    session.flush()
    return record


def serialize_notification(record: Notification) -> dict:
    return {
        "id": record.id,
        "tenant_id": record.tenant_id,
        "ticket_id": record.ticket_id,
        "event": record.event,
        "channel": record.channel,
        "recipient": record.recipient,
        "subject": record.subject,
        "body": record.body,
        "status": record.status,
        "attempts": record.attempts,
        "last_error": record.last_error,
        "trace_id": record.trace_id,
        "created_at": record.created_at,
        "sent_at": record.sent_at,
    }

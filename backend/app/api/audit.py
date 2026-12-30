from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.models import AuditEvent
from app.services.identity import require_support_or_admin

router = APIRouter(tags=["audit"])
SessionDependency = Annotated[Session, Depends(get_session)]


@router.get("/audit-events")
def list_audit_events(
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
    ticket_id: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    require_support_or_admin()
    statement = select(AuditEvent).where(AuditEvent.tenant_id == tenant_id)
    if ticket_id is not None:
        statement = statement.where(AuditEvent.ticket_id == ticket_id)
    events = session.scalars(
        statement.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit)
    ).all()
    return [
        {
            "id": event.id,
            "tenant_id": event.tenant_id,
            "ticket_id": event.ticket_id,
            "agent_run_id": event.agent_run_id,
            "action": event.action,
            "target_type": event.target_type,
            "target_id": event.target_id,
            "outcome": event.outcome,
            "details": event.details,
            "trace_id": event.trace_id,
            "created_at": event.created_at,
        }
        for event in events
    ]

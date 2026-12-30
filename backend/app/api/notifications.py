from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.models import Notification
from app.services.identity import require_support_or_admin
from app.services.notifications import (
    dispatch_pending_notifications,
    retry_notification,
    serialize_notification,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])
SessionDependency = Annotated[Session, Depends(get_session)]


@router.get("")
def list_notifications(
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
    ticket_id: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    status: Annotated[str | None, Query(pattern="^(pending|sent|failed)$")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    require_support_or_admin()
    statement = select(Notification).where(Notification.tenant_id == tenant_id)
    if ticket_id:
        statement = statement.where(Notification.ticket_id == ticket_id)
    if status:
        statement = statement.where(Notification.status == status)
    records = session.scalars(
        statement.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)
    ).all()
    return [serialize_notification(record) for record in records]


@router.post("/dispatch")
def dispatch_notifications(
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
) -> dict:
    require_support_or_admin()
    result = dispatch_pending_notifications(session, tenant_id=tenant_id)
    session.flush()
    return result


@router.post("/{notification_id}/retry")
def retry_notification_endpoint(
    notification_id: str,
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
) -> dict:
    require_support_or_admin()
    record = retry_notification(session, tenant_id=tenant_id, notification_id=notification_id)
    if record is None:
        raise HTTPException(status_code=404, detail="notification not found")
    session.flush()
    return serialize_notification(record)

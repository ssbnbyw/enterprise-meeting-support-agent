from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.models import TraceRecord
from app.observability.trace_store import flush_pending_traces
from app.services.identity import require_support_or_admin

router = APIRouter(prefix="/traces", tags=["traces"])
SessionDependency = Annotated[Session, Depends(get_session)]


def _summarize(record: TraceRecord) -> dict:
    return {
        "trace_id": record.trace_id,
        "tenant_id": record.tenant_id,
        "user_id": record.user_id,
        "method": record.method,
        "path": record.path,
        "route": record.route,
        "status_code": record.status_code,
        "duration_ms": record.duration_ms,
        "span_count": len(record.spans or []),
        "error_count": len(record.errors or []),
        "created_at": record.created_at,
    }


@router.get("")
def list_traces(
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
    path: Annotated[str | None, Query(max_length=200)] = None,
    status_code: Annotated[int | None, Query(ge=100, le=599)] = None,
    error_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    require_support_or_admin()
    flush_pending_traces(session.get_bind())
    statement = select(TraceRecord).where(TraceRecord.tenant_id == tenant_id)
    if path:
        statement = statement.where(TraceRecord.path.contains(path))
    if status_code is not None:
        statement = statement.where(TraceRecord.status_code == status_code)
    records = session.scalars(
        statement.order_by(TraceRecord.created_at.desc(), TraceRecord.trace_id.desc()).limit(limit * 2 if error_only else limit)
    ).all()
    if error_only:
        records = [record for record in records if record.errors or record.status_code >= 400][:limit]
    return [_summarize(record) for record in records]


@router.get("/{trace_id}")
def read_trace(
    trace_id: str,
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
) -> dict:
    require_support_or_admin()
    flush_pending_traces(session.get_bind())
    record = session.scalar(
        select(TraceRecord).where(TraceRecord.trace_id == trace_id, TraceRecord.tenant_id == tenant_id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="trace not found")
    return {
        **_summarize(record),
        "spans": record.spans or [],
        "errors": record.errors or [],
    }

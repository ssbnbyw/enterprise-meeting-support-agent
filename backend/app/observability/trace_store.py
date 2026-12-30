"""Persist request traces into the ``trace_records`` table.

Traces are first queued in memory when a request finalizes (its database
session may still hold a write transaction, especially on SQLite). Pending
traces are flushed at the start of the next request, when a trace API is
queried, or on shutdown. Persistence is best-effort and never breaks a user
request.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any

_logger = logging.getLogger("app.trace")

_PENDING: list[dict[str, Any]] = []
_PENDING_LOCK = threading.Lock()
_MAX_PENDING = 1000


def _insert(engine, payload: dict[str, Any]) -> None:
    from sqlalchemy import insert

    from app.models.trace_record import TraceRecord

    with engine.begin() as connection:
        connection.execute(insert(TraceRecord.__table__).values(**payload))


def flush_pending_traces(engine) -> None:
    if engine is None:
        return
    with _PENDING_LOCK:
        if not _PENDING:
            return
        pending = list(_PENDING)
        _PENDING.clear()
    remaining: list[dict[str, Any]] = []
    for payload in pending:
        try:
            _insert(engine, payload)
        except Exception:
            remaining.append(payload)
    if remaining:
        with _PENDING_LOCK:
            _PENDING[:0] = (remaining + _PENDING)[:_MAX_PENDING]


def pending_trace_count() -> int:
    with _PENDING_LOCK:
        return len(_PENDING)


def enqueue_trace(trace: dict[str, Any] | None, *, method: str, path: str,
                  route: str | None, status_code: int, error: str | None = None) -> None:
    if trace is None:
        return
    try:
        spans = json.loads(json.dumps(trace.get("spans") or [], ensure_ascii=False, default=str))
        errors = json.loads(json.dumps(trace.get("errors") or [], ensure_ascii=False, default=str))
        if error and not any(item.get("type") == error for item in errors if isinstance(item, dict)):
            errors.append({"type": error, "stage": "http"})
        duration_ms = trace.get("duration_ms")
        if duration_ms is None:
            started_wall = trace.get("started_wall_ms")
            if started_wall:
                duration_ms = datetime.now(timezone.utc).timestamp() * 1000 - float(started_wall)
            else:
                duration_ms = 0.0
        payload = {
            "trace_id": str(trace["trace_id"])[:64],
            "tenant_id": (trace.get("tenant_id") or None),
            "user_id": (trace.get("user_id") or None),
            "method": str(method)[:8],
            "path": str(path)[:300],
            "route": (str(route)[:300] if route else None),
            "status_code": int(status_code),
            "duration_ms": round(float(duration_ms), 2),
            "spans": spans,
            "errors": errors,
            "created_at": datetime.now(timezone.utc),
        }
        with _PENDING_LOCK:
            _PENDING.append(payload)
            del _PENDING[:-_MAX_PENDING]
    except Exception as exc:  # pragma: no cover - defensive guard
        try:
            _logger.warning(json.dumps({
                "event": "trace_enqueue_failed",
                "trace_id": trace.get("trace_id") if isinstance(trace, dict) else None,
                "error": type(exc).__name__,
                "message": str(exc)[:200],
            }, ensure_ascii=False))
        except Exception:
            pass

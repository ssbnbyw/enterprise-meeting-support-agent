"""Lightweight full-request tracing.

Every HTTP request gets a trace id (from ``X-Request-Id`` or generated), returned
in the same response header, persisted in assistant ``meta.trace_id`` and emitted
as one structured JSON log line with per-stage spans (scope guard, retrieval,
LLM answer, persistence). This makes it possible to locate whether a failure
came from scope guard, retrieval, model call/fallback, or the database.
"""
from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

_TRACE: ContextVar[dict[str, Any] | None] = ContextVar("request_trace", default=None)

_logger = logging.getLogger("app.trace")
_logger.setLevel(logging.INFO)
if not logging.getLogger().handlers and not _logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(_handler)


def new_trace_id() -> str:
    return uuid.uuid4().hex[:24]


def start_trace(trace_id: str | None = None, *, method: str = "", path: str = "") -> dict[str, Any]:
    trace = {
        "trace_id": trace_id or new_trace_id(),
        "started_at": time.perf_counter(),
        "started_wall_ms": time.time() * 1000,
        "method": method,
        "path": path,
        "tenant_id": None,
        "user_id": None,
        "spans": [],
        "errors": [],
    }
    _TRACE.set(trace)
    return trace


def set_trace_context(*, tenant_id: str | None = None, user_id: str | None = None) -> None:
    trace = _TRACE.get()
    if trace is None:
        return
    if tenant_id:
        trace["tenant_id"] = tenant_id
    if user_id:
        trace["user_id"] = user_id


def finish_trace(trace: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """Return the final JSON-serializable trace payload (also logs it)."""
    trace["duration_ms"] = round((time.perf_counter() - trace["started_at"]) * 1000, 2)
    payload = {
        "event": "request_trace",
        "trace_id": trace["trace_id"],
        "tenant_id": trace.get("tenant_id"),
        "user_id": trace.get("user_id"),
        "duration_ms": trace["duration_ms"],
        "spans": trace["spans"],
        "errors": trace["errors"],
        **fields,
    }
    return payload


def current_trace() -> dict[str, Any] | None:
    return _TRACE.get()


def get_trace_id() -> str | None:
    trace = _TRACE.get()
    return trace["trace_id"] if trace is not None else None


@contextmanager
def span(name: str, *, record_errors: bool = True, **fields: Any) -> Iterator[dict[str, Any]]:
    trace = _TRACE.get()
    entry: dict[str, Any] = {"span": name, "duration_ms": 0.0, **fields}
    if trace is not None:
        trace["spans"].append(entry)
    started = time.perf_counter()
    try:
        yield entry
    except Exception as error:
        if record_errors:
            entry["error"] = type(error).__name__
            record_error(error, stage=name, **fields)
        raise
    finally:
        entry["duration_ms"] = round((time.perf_counter() - started) * 1000, 2)


def record_error(error: BaseException | str, **fields: Any) -> None:
    trace = _TRACE.get()
    if trace is None:
        return
    trace["errors"].append({
        "type": error if isinstance(error, str) else type(error).__name__,
        **fields,
    })


def log_trace(trace: dict[str, Any] | None, **fields: Any) -> dict[str, Any] | None:
    if trace is None:
        return None
    payload = finish_trace(trace, **fields)
    _logger.info(json.dumps(payload, ensure_ascii=False, default=str))
    return payload

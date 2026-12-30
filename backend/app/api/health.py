from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from app.observability.metrics import render_prometheus

router = APIRouter(tags=["health"])


@router.get("/")
def api_root() -> dict[str, str]:
    return {
        "service": "Meeting Support Agent API",
        "status": "ok",
        "health": "/health",
        "docs": "/docs",
    }


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
def readiness_check(request: Request) -> JSONResponse:
    checks: dict[str, str] = {}
    engine = getattr(request.app.state, "engine", None)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"
    provider = getattr(request.app.state, "model_provider", None)
    checks["model_provider"] = type(provider).__name__ if provider is not None else "missing"
    checks["workflow"] = "ok" if getattr(request.app.state, "workflow_graph", None) is not None else "missing"
    ready = (
        checks["database"] == "ok"
        and provider is not None
        and checks["workflow"] == "ok"
    )
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "degraded", "checks": checks},
    )


@router.get("/metrics")
def metrics() -> Response:
    return Response(content=render_prometheus(), media_type="text/plain; version=0.0.4; charset=utf-8")

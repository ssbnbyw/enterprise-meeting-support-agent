import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.approvals import router as approvals_router
from app.api.audit import router as audit_router
from app.api.conversations import router as conversations_router
from app.api.knowledge import router as knowledge_router
from app.api.members import router as members_router
from app.api.notifications import router as notifications_router
from app.api.feedback import router as feedback_router
from app.api.evaluations import router as evaluations_router
from app.api.public import router as public_router
from app.api.runs import router as runs_router
from app.api.tickets import router as tickets_router
from app.api.traces import router as traces_router
from app.db.session import make_engine, make_session_factory
from app.observability.metrics import inc, observe
from app.observability.trace_store import enqueue_trace, flush_pending_traces
from app.observability.tracing import log_trace, new_trace_id, record_error, set_trace_context, start_trace
from app.providers.settings import ModelSettings, build_model_provider
from app.services.auth import AuthError, AuthSettings, verify_access_token
from app.services.identity import identity_from_claims, reset_current_identity, set_current_identity
from app.services.rate_limit import SlidingWindowLimiter
from app.workflow.runtime import compile_runtime_graph
from app.workflow.conversation import compile_conversation_graph

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_PUBLIC_TICKET_PATH = re.compile(r"^/public/tickets/[^/]+")


def _trace_path(path: str) -> str:
    """Redact capability tokens from public tracking paths before logging/persisting."""
    return _PUBLIC_TICKET_PATH.sub("/public/tickets/{tracking_token}", path)


def _int_setting(value: int | None, env_name: str, default: int) -> int:
    if value is not None:
        return value
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return default
    try:
        parsed = int(raw)
    except ValueError as error:
        raise ValueError(f"{env_name} must be an integer") from error
    if parsed < 0:
        raise ValueError(f"{env_name} must be non-negative")
    return parsed


def create_app(
    database_url: str | None = None,
    *,
    model_provider=None,
    checkpoint_db_path: str | None = None,
    answer_mode: str | None = None,
    auth_settings: AuthSettings | None = None,
    rate_limit_per_minute: int | None = None,
    login_rate_limit_per_minute: int | None = None,
    max_body_bytes: int | None = None,
) -> FastAPI:
    resolved_database_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./dev.db")
    resolved_answer_mode = answer_mode or os.getenv("ASSISTANT_ANSWER_MODE", "extractive")
    if resolved_answer_mode not in {"extractive", "llm"}:
        raise ValueError("ASSISTANT_ANSWER_MODE must be extractive or llm")
    engine = make_engine(resolved_database_url)
    session_factory = make_session_factory(engine)
    resolved_rate_limit = _int_setting(rate_limit_per_minute, "RATE_LIMIT_PER_MINUTE", 0)
    resolved_login_limit = _int_setting(login_rate_limit_per_minute, "LOGIN_RATE_LIMIT_PER_MINUTE", 10)
    resolved_max_body = _int_setting(max_body_bytes, "MAX_REQUEST_BYTES", 2_000_000)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        provider = model_provider if model_provider is not None else build_model_provider(
            ModelSettings.from_environment()
        )
        application.state.model_provider = provider
        if resolved_database_url.startswith(("postgresql://", "postgresql+psycopg://")):
            from langgraph.checkpoint.postgres import PostgresSaver

            checkpoint_url = resolved_database_url.replace("postgresql+psycopg://", "postgresql://", 1)
            with PostgresSaver.from_conn_string(checkpoint_url) as checkpointer:
                checkpointer.setup()
                application.state.workflow_graph = compile_runtime_graph(
                    session_factory, provider, checkpointer
                )
                application.state.conversation_graph = compile_conversation_graph(checkpointer)
                yield
                flush_pending_traces(engine)
        else:
            from langgraph.checkpoint.sqlite import SqliteSaver

            checkpoint_path = checkpoint_db_path or os.getenv("CHECKPOINT_DB_PATH", "./dev-checkpoints.sqlite")
            with SqliteSaver.from_conn_string(checkpoint_path) as checkpointer:
                application.state.workflow_graph = compile_runtime_graph(
                    session_factory, provider, checkpointer
                )
                application.state.conversation_graph = compile_conversation_graph(checkpointer)
                yield
                flush_pending_traces(engine)
        if model_provider is None and hasattr(provider, "close"):
            provider.close()

    resolved_auth = auth_settings or AuthSettings.from_environment()
    application = FastAPI(
        title="Meeting Support Agent API",
        version="0.2.0",
        description="Independent simulation of enterprise meeting support workflows.",
        lifespan=lifespan,
    )
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.answer_mode = resolved_answer_mode
    application.state.auth_settings = resolved_auth
    application.state.rate_limit_per_minute = resolved_rate_limit
    rate_limiter = SlidingWindowLimiter(resolved_rate_limit) if resolved_rate_limit > 0 else None
    login_limiter = SlidingWindowLimiter(resolved_login_limit) if resolved_login_limit > 0 else None
    application.state.rate_limiter = rate_limiter
    application.state.login_rate_limiter = login_limiter
    allowed_origins = [
        origin.strip()
        for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    ]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS", "DELETE"],
        allow_headers=["Accept", "Authorization", "Content-Type", "Idempotency-Key", "X-Demo-Actor-Id", "X-Request-Id"],
        expose_headers=["X-Agent-Run-Id", "X-Request-Id", "X-RateLimit-Remaining", "Retry-After"],
    )

    public_exact = {"/", "/health", "/readyz", "/metrics", "/docs", "/redoc", "/openapi.json", "/auth/login"}

    def _is_public(path: str) -> bool:
        return path in public_exact or path.startswith("/public/")

    def _is_stream_managed_path(path: str) -> bool:
        return (
            path.endswith("/messages/stream")
            or (path.startswith("/tickets/") and path.endswith("/diagnose"))
            or (path.startswith("/agent-runs/") and path.endswith("/resume"))
        )

    @application.middleware("http")
    async def platform_middleware(request: Request, call_next):
        started = time.perf_counter()
        flush_pending_traces(engine)
        incoming = (request.headers.get("X-Request-Id") or "").strip()
        trace_id = incoming if 8 <= len(incoming) <= 64 else new_trace_id()
        raw_path = request.url.path
        trace_path = _trace_path(raw_path)
        trace = start_trace(trace_id, method=request.method, path=trace_path)
        request.state.trace_id = trace_id
        path = raw_path
        requested_tenant = request.query_params.get("tenant_id")
        if requested_tenant:
            set_trace_context(tenant_id=requested_tenant)
        is_public = _is_public(path) or request.method == "OPTIONS"
        client_host = request.client.host if request.client else "unknown"
        identity = None
        identity_token = None
        rate_headers: dict[str, str] = {}
        route_path = path
        no_persist_paths = {"/", "/health", "/readyz", "/metrics", "/openapi.json", "/docs", "/redoc"}

        def finalize(response, *, status_code: int | None = None, error: str | None = None):
            nonlocal identity_token
            if identity_token is not None:
                reset_current_identity(identity_token)
                identity_token = None
            response.headers["X-Request-Id"] = trace_id
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            if not is_public:
                response.headers.setdefault("Cache-Control", "no-store")
            for header_name, header_value in rate_headers.items():
                response.headers.setdefault(header_name, header_value)
            resolved_status = status_code or response.status_code
            inc("http_requests_total", labels={"method": request.method, "path": route_path, "status": str(resolved_status)})
            observe("http_request_duration_seconds", time.perf_counter() - started,
                    labels={"method": request.method, "path": route_path})
            if not _is_stream_managed_path(path):
                log_trace(trace, method=request.method, path=trace_path, status=resolved_status, error=error)
                if path not in no_persist_paths and request.method != "OPTIONS":
                    enqueue_trace(
                        trace,
                        method=request.method,
                        path=trace_path,
                        route=route_path,
                        status_code=resolved_status,
                        error=error,
                    )
            return response

        try:
            content_length = int(request.headers.get("content-length") or 0)
        except ValueError:
            content_length = 0
        if resolved_max_body > 0 and content_length > resolved_max_body:
            return finalize(JSONResponse(
                status_code=413, content={"detail": "payload_too_large", "trace_id": trace_id}
            ))

        header_value = (request.headers.get("Authorization") or "").strip()
        if header_value:
            scheme, _, token = header_value.partition(" ")
            if scheme.lower() != "bearer" or not token.strip():
                return finalize(JSONResponse(
                    status_code=401, content={"detail": "invalid_authorization_header", "trace_id": trace_id}
                ))
            try:
                claims = verify_access_token(token.strip(), secret=resolved_auth.secret)
            except AuthError:
                inc("auth_token_rejections_total", labels={"reason": "invalid"})
                return finalize(JSONResponse(
                    status_code=401, content={"detail": "invalid_or_expired_token", "trace_id": trace_id}
                ))
            identity = identity_from_claims(claims)
            identity_token = set_current_identity(identity)
            set_trace_context(tenant_id=identity.tenant_id, user_id=identity.user_id)
            requested_tenant = request.query_params.get("tenant_id")
            if requested_tenant and requested_tenant != identity.tenant_id:
                return finalize(JSONResponse(
                    status_code=403, content={"detail": "tenant_mismatch", "trace_id": trace_id}
                ))
        elif resolved_auth.required and not is_public:
            inc("auth_token_rejections_total", labels={"reason": "missing"})
            return finalize(JSONResponse(
                status_code=401, content={"detail": "authentication_required", "trace_id": trace_id}
            ))

        limit_check = None
        if path == "/auth/login" and request.method == "POST" and login_limiter is not None:
            limit_check = (login_limiter, f"login:{client_host}", "login")
        elif rate_limiter is not None and not is_public:
            subject = f"user:{identity.user_id}" if identity is not None and identity.user_id else f"ip:{client_host}"
            limit_check = (rate_limiter, subject, "api")
        if limit_check is not None:
            active_limiter, key, scope = limit_check
            allowed, retry_after, remaining = active_limiter.check(key)
            if not allowed:
                inc("rate_limited_total", labels={"scope": scope})
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "rate_limited", "retry_after": retry_after, "trace_id": trace_id},
                )
                response.headers["Retry-After"] = str(retry_after)
                response.headers["X-RateLimit-Remaining"] = "0"
                return finalize(response)
            rate_headers["X-RateLimit-Remaining"] = str(remaining)

        try:
            response = await call_next(request)
        except Exception as error:
            record_error(error, stage="http")
            return finalize(
                JSONResponse(status_code=500, content={"detail": "internal_error", "trace_id": trace_id}),
                status_code=500, error=type(error).__name__,
            )
        route = request.scope.get("route")
        if route is not None and getattr(route, "path", None):
            route_path = route.path
        return finalize(response)

    application.include_router(auth_router)
    application.include_router(health_router)
    application.include_router(conversations_router)
    application.include_router(knowledge_router)
    application.include_router(feedback_router)
    application.include_router(evaluations_router)
    application.include_router(tickets_router)
    application.include_router(traces_router)
    application.include_router(notifications_router)
    application.include_router(members_router)
    application.include_router(audit_router)
    application.include_router(approvals_router)
    application.include_router(runs_router)
    application.include_router(public_router)
    return application


app = create_app()

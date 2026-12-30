import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.approvals import router as approvals_router
from app.api.conversations import router as conversations_router
from app.api.knowledge import router as knowledge_router
from app.api.feedback import router as feedback_router
from app.api.evaluations import router as evaluations_router
from app.api.runs import router as runs_router
from app.api.tickets import router as tickets_router
from app.db.session import make_engine, make_session_factory
from app.providers.settings import ModelSettings, build_model_provider
from app.workflow.runtime import compile_runtime_graph
from app.workflow.conversation import compile_conversation_graph

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def create_app(database_url: str | None = None) -> FastAPI:
    resolved_database_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./dev.db")
    engine = make_engine(resolved_database_url)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        settings = ModelSettings.from_environment()
        model_provider = build_model_provider(settings)
        application.state.model_provider = model_provider
        if resolved_database_url.startswith(("postgresql://", "postgresql+psycopg://")):
            from langgraph.checkpoint.postgres import PostgresSaver

            checkpoint_url = resolved_database_url.replace("postgresql+psycopg://", "postgresql://", 1)
            with PostgresSaver.from_conn_string(checkpoint_url) as checkpointer:
                checkpointer.setup()
                application.state.workflow_graph = compile_runtime_graph(
                    session_factory, model_provider, checkpointer
                )
                application.state.conversation_graph = compile_conversation_graph(checkpointer)
                yield
        else:
            from langgraph.checkpoint.sqlite import SqliteSaver

            checkpoint_path = os.getenv("CHECKPOINT_DB_PATH", "./dev-checkpoints.sqlite")
            with SqliteSaver.from_conn_string(checkpoint_path) as checkpointer:
                application.state.workflow_graph = compile_runtime_graph(
                    session_factory, model_provider, checkpointer
                )
                application.state.conversation_graph = compile_conversation_graph(checkpointer)
                yield
        if hasattr(model_provider, "close"):
            model_provider.close()

    application = FastAPI(
        title="Meeting Support Agent API",
        version="0.1.0",
        description="Independent simulation of enterprise meeting support workflows.",
        lifespan=lifespan,
    )
    application.state.engine = engine
    application.state.session_factory = session_factory
    allowed_origins = [
        origin.strip()
        for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    ]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Accept", "Content-Type", "Idempotency-Key", "X-Demo-Actor-Id"],
        expose_headers=["X-Agent-Run-Id"],
    )
    application.include_router(health_router)
    application.include_router(conversations_router)
    application.include_router(knowledge_router)
    application.include_router(feedback_router)
    application.include_router(evaluations_router)
    application.include_router(tickets_router)
    application.include_router(approvals_router)
    application.include_router(runs_router)
    return application


app = create_app()


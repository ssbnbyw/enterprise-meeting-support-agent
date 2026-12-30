from fastapi.middleware.cors import CORSMiddleware

from app.main import create_app


def test_frontend_origin_can_read_run_id_header_and_call_resume_api() -> None:
    application = create_app("sqlite+pysqlite:///:memory:")
    cors = next(item for item in application.user_middleware if item.cls is CORSMiddleware)

    assert "http://localhost:5173" in cors.kwargs["allow_origins"]
    assert "POST" in cors.kwargs["allow_methods"]
    assert "X-Demo-Actor-Id" in cors.kwargs["allow_headers"]
    assert "X-Agent-Run-Id" in cors.kwargs["expose_headers"]
    assert "X-Request-Id" in cors.kwargs["expose_headers"]
    assert "DELETE" in cors.kwargs["allow_methods"]
    application.state.engine.dispose()

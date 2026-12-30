import json
import os
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.main import create_app
from app.providers.model_gateway import (
    ModelProviderError,
    ModelTimeoutError,
    OpenAICompatibleModelProvider,
)
from app.providers.settings import ModelSettings, build_model_provider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.services.auth import AuthSettings
from app.services.demo_seed import seed_demo_data


@contextmanager
def make_client(tmp_path, **overrides):
    database_url = f"sqlite+pysqlite:///{(tmp_path / 'hardening.sqlite').as_posix()}"
    engine = make_engine(database_url)
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    provider = overrides.pop("model_provider", None) or __import__(
        "app.providers.model_gateway", fromlist=["MockModelProvider"]
    ).MockModelProvider()
    with factory() as session:
        seed_demo_data(session)
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
        session.commit()
    defaults = dict(
        model_provider=provider,
        checkpoint_db_path=str(tmp_path / "checkpoints.sqlite"),
        answer_mode="extractive",
        auth_settings=AuthSettings(secret="test-secret", required=False, token_ttl_hours=1),
        rate_limit_per_minute=0,
        login_rate_limit_per_minute=0,
    )
    defaults.update(overrides)
    application = create_app(database_url, **defaults)
    try:
        with TestClient(application) as client:
            yield client
    finally:
        application.state.engine.dispose()
        engine.dispose()


def test_readyz_and_prometheus_metrics(tmp_path) -> None:
    with make_client(tmp_path) as client:
        ready = client.get("/readyz")
        assert ready.status_code == 200
        payload = ready.json()
        assert payload["status"] == "ready"
        assert payload["checks"]["database"] == "ok"
        assert payload["checks"]["model_provider"] == "MockModelProvider"
        assert payload["checks"]["workflow"] == "ok"

        client.get("/tickets?tenant_id=tenant-northstar")
        client.post("/auth/login", json={"email": "kai@northstar.example", "password": "Demo@1234"})
        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "text/plain" in metrics.headers["content-type"]
        body = metrics.text
        assert "http_requests_total" in body
        assert "http_request_duration_seconds_bucket" in body
        assert "auth_logins_total" in body
        assert 'status="200"' in body


def test_rate_limiting_enforces_api_limit_login_limit_and_exemptions(tmp_path) -> None:
    with make_client(tmp_path, rate_limit_per_minute=2, login_rate_limit_per_minute=2) as client:
        assert client.get("/tickets?tenant_id=tenant-northstar").status_code == 200
        assert client.get("/tickets?tenant_id=tenant-northstar").status_code == 200
        limited = client.get("/tickets?tenant_id=tenant-northstar")
        assert limited.status_code == 429
        assert limited.json()["detail"] == "rate_limited"
        assert int(limited.headers["Retry-After"]) >= 1
        assert limited.headers["X-RateLimit-Remaining"] == "0"

        # Health, metrics and capability tracking endpoints are exempt from the API bucket.
        for _ in range(5):
            assert client.get("/health").status_code == 200
            assert client.get("/readyz").status_code == 200
        assert client.get("/public/tickets/unknown-token").status_code == 404

        # Login has its own stricter bucket and ignores valid credentials once exhausted.
        assert client.post("/auth/login", json={"email": "kai@northstar.example", "password": "bad"}).status_code == 401
        assert client.post("/auth/login", json={"email": "kai@northstar.example", "password": "bad"}).status_code == 401
        blocked = client.post("/auth/login", json={"email": "kai@northstar.example", "password": "Demo@1234"})
        assert blocked.status_code == 429
        assert blocked.json()["detail"] == "rate_limited"


def test_security_headers_request_id_and_body_limit(tmp_path) -> None:
    with make_client(tmp_path, max_body_bytes=120) as client:
        response = client.get("/tickets?tenant_id=tenant-northstar", headers={"X-Request-Id": "trace-header-1234"})
        assert response.status_code == 200
        assert response.headers["X-Request-Id"] == "trace-header-1234"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert response.headers["Cache-Control"] == "no-store"

        rejected = client.get("/tickets?tenant_id=tenant-northstar", headers={"Authorization": "Bearer broken"})
        assert rejected.status_code == 401
        assert rejected.headers["X-Frame-Options"] == "DENY"
        assert "X-Request-Id" in rejected.headers

        too_large = client.post(
            "/auth/login",
            content=json.dumps({"email": "kai@northstar.example", "password": "x" * 200}),
            headers={"Content-Type": "application/json"},
        )
        assert too_large.status_code == 413
        assert too_large.json()["detail"] == "payload_too_large"


def _provider(handler, **kwargs) -> OpenAICompatibleModelProvider:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatibleModelProvider(
        base_url="https://llm.example/v1/",
        api_key="test-key",
        chat_model="chat-model",
        embedding_model="embedding-model",
        client=client,
        retry_backoff_seconds=0,
        **kwargs,
    )


def test_model_provider_retries_transient_errors_with_backoff() -> None:
    calls = {"count": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(503, text="temporary")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    provider = _provider(flaky, max_retries=1)
    assert provider.generate_json(system_prompt="s", user_prompt="u") == {"ok": True}
    assert calls["count"] == 2
    assert provider.stats["retries"] == 1
    provider.close()


def test_model_provider_retries_timeout_and_respects_non_retryable() -> None:
    attempts = {"timeout": 0}

    def timeout_then_ok(request: httpx.Request) -> httpx.Response:
        attempts["timeout"] += 1
        if attempts["timeout"] == 1:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    provider = _provider(timeout_then_ok, max_retries=2)
    assert provider.generate_json(system_prompt="s", user_prompt="u") == {"ok": True}
    assert attempts["timeout"] == 2
    provider.close()

    bad_requests = {"count": 0}

    def bad_request(request: httpx.Request) -> httpx.Response:
        bad_requests["count"] += 1
        return httpx.Response(400, text="bad")

    provider = _provider(bad_request, max_retries=2)
    with pytest.raises(ModelProviderError) as error:
        provider.generate_json(system_prompt="s", user_prompt="u")
    assert error.value.status_code == 400
    assert bad_requests["count"] == 1
    provider.close()

    always_down = {"count": 0}

    def down(request: httpx.Request) -> httpx.Response:
        always_down["count"] += 1
        return httpx.Response(429, text="slow down")

    provider = _provider(down, max_retries=1)
    with pytest.raises(ModelProviderError):
        provider.generate_json(system_prompt="s", user_prompt="u")
    assert always_down["count"] == 2
    provider.close()


def test_model_settings_validate_retry_configuration(monkeypatch) -> None:
    monkeypatch.setenv("MODEL_PROVIDER", "openai_compatible")
    monkeypatch.setenv("MODEL_BASE_URL", "https://api.example/v1")
    monkeypatch.setenv("MODEL_API_KEY", "test-key")
    monkeypatch.setenv("MODEL_CHAT_MODEL", "chat")
    monkeypatch.setenv("MODEL_EMBEDDING_PROVIDER", "local")
    monkeypatch.setenv("MODEL_MAX_RETRIES", "2")
    settings = ModelSettings.from_environment()
    assert settings.max_retries == 2
    provider = build_model_provider(settings)
    assert provider._max_retries == 2
    provider.close()

    monkeypatch.setenv("MODEL_MAX_RETRIES", "-1")
    with pytest.raises(ValueError, match="between 0 and 5"):
        ModelSettings.from_environment()
    monkeypatch.setenv("MODEL_MAX_RETRIES", "abc")
    with pytest.raises(ValueError, match="must be an integer"):
        ModelSettings.from_environment()
    assert ModelTimeoutError("x", retryable=True).retryable is True

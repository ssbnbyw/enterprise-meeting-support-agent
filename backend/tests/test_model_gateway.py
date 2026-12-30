import json

import httpx
import pytest

from app.providers.model_gateway import (
    InvalidModelResponse,
    ModelProviderError,
    ModelTimeoutError,
    MockModelProvider,
    OpenAICompatibleModelProvider,
)
from app.providers.settings import ModelSettings, build_model_provider


def make_provider(handler) -> OpenAICompatibleModelProvider:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatibleModelProvider(
        base_url="https://llm.example/v1/",
        api_key="test-key",
        chat_model="chat-model",
        embedding_model="embedding-model",
        client=client,
    )


def test_mock_provider_runs_without_keys_and_returns_repeatable_embeddings() -> None:
    provider = MockModelProvider()

    response = provider.generate_json(
        system_prompt="system",
        user_prompt=json.dumps(
            {
                "policy_outcome": "asset_unavailable",
                "reason_code": "asset_not_enabled",
            },
        ),
    )
    first = provider.embed(["录制访问权限"])
    second = provider.embed(["录制访问权限"])

    assert response["diagnosis"] == "asset_unavailable"
    assert "未生成所需转写内容" in response["reply_draft"]
    assert "missing_fields" not in response
    assert first == second
    assert len(first[0]) == 64
    assert pytest.approx(sum(value * value for value in first[0]), rel=1e-6) == 1.0


def test_openai_compatible_chat_request_parses_json_object() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "chat-model"
        assert body["response_format"] == {"type": "json_object"}
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"diagnosis":"allowed"}'}}]},
        )

    provider = make_provider(handler)
    assert provider.generate_json(system_prompt="system", user_prompt="user") == {
        "diagnosis": "allowed"
    }
    provider.close()


def test_embedding_response_is_sorted_by_index_and_validated() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/embeddings"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ]
            },
        )

    provider = make_provider(handler)
    assert provider.embed(["first", "second"]) == [[1.0, 0.0], [0.0, 1.0]]
    provider.close()


def test_invalid_json_response_is_reported_without_raw_provider_body() -> None:
    provider = make_provider(
        lambda _: httpx.Response(
            200, json={"choices": [{"message": {"content": "not-json"}}]}
        )
    )

    with pytest.raises(InvalidModelResponse, match="not valid JSON"):
        provider.generate_json(system_prompt="system", user_prompt="user")
    provider.close()


def test_provider_timeout_is_retryable() -> None:
    def timeout(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private transport details")

    provider = make_provider(timeout)
    with pytest.raises(ModelTimeoutError) as error:
        provider.generate_json(system_prompt="system", user_prompt="user")
    assert error.value.retryable is True
    assert "private transport details" not in str(error.value)
    provider.close()


def test_http_error_exposes_status_and_retryability_only() -> None:
    provider = make_provider(
        lambda _: httpx.Response(429, text="provider raw error with secret-like detail")
    )

    with pytest.raises(ModelProviderError) as error:
        provider.generate_json(system_prompt="system", user_prompt="user")
    assert error.value.status_code == 429
    assert error.value.retryable is True
    assert "secret-like" not in str(error.value)
    provider.close()


def test_model_settings_default_to_mock_and_validate_api_configuration() -> None:
    mock = build_model_provider(ModelSettings())
    assert isinstance(mock, MockModelProvider)

    with pytest.raises(ValueError, match="model names are required"):
        build_model_provider(ModelSettings(provider="openai_compatible"))


def test_local_embedding_fallback_allows_chat_only_providers_and_keeps_hash_vectors() -> None:
    provider = build_model_provider(ModelSettings(
        provider="openai_compatible",
        base_url="https://api.deepseek.com",
        api_key="test-key",
        chat_model="deepseek-chat",
        embedding_provider="local",
    ))
    assert isinstance(provider, OpenAICompatibleModelProvider)
    vectors = provider.embed(["云录制分享"])
    assert len(vectors) == 1 and len(vectors[0]) == 64
    assert provider.embed(["云录制分享"]) == vectors
    usage = provider.usage_info()
    assert usage["embedding"] == "local-hash-64"
    assert usage["embed_calls"] == 2
    provider.close()


def test_chat_only_base_url_uses_root_chat_completions_and_tracks_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/chat/completions"
        assert request.headers["authorization"] == "Bearer deepseek-key"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"answered":true,"answer":"ok [1]","used_chunk_ids":[1]}'}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleModelProvider(
        base_url="https://api.deepseek.com", api_key="deepseek-key", chat_model="deepseek-chat",
        local_embeddings=True, client=client,
    )
    result = provider.generate_json(system_prompt="system", user_prompt="user")
    assert result["answered"] is True
    usage = provider.usage_info()
    assert usage["chat_calls"] == 1 and usage["prompt_tokens"] == 12 and usage["completion_tokens"] == 5
    assert usage["chat_errors"] == 0 and usage["chat_latency_ms"] >= 0
    provider.close()


import hashlib
import json
import math
import re
import time
from collections.abc import Sequence
from copy import deepcopy
from typing import Any

import httpx

from app.observability.metrics import inc


class ModelProviderError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class ModelTimeoutError(ModelProviderError):
    pass


class InvalidModelResponse(ModelProviderError):
    pass


class MockModelProvider:
    """Deterministic no-key provider for local UI and workflow tests."""

    def __init__(self, responses: Sequence[dict[str, Any]] = (), *, dimensions: int = 64):
        self._responses = [deepcopy(response) for response in responses]
        self._dimensions = dimensions
        self.calls: list[dict[str, str]] = []
        self.stats = {"chat_calls": 0, "chat_errors": 0, "embed_calls": 0,
                      "prompt_tokens": 0, "completion_tokens": 0, "chat_latency_ms": 0.0}

    def usage_info(self) -> dict[str, Any]:
        return {
            "provider": type(self).__name__,
            "chat_model": "mock",
            "embedding": f"mock-hash-{self._dimensions}",
            **self.stats,
        }

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        self.calls.append({"system_prompt": system_prompt, "user_prompt": user_prompt})
        self.stats["chat_calls"] += 1
        if self._responses:
            return self._responses.pop(0)
        try:
            payload = json.loads(user_prompt)
        except json.JSONDecodeError:
            payload = {}
        outcome = payload.get("policy_outcome", "context_required")
        reason = payload.get("reason_code", "unknown")
        replies = {
            "allowed": "已核实当前成员在录制允许范围内，可以重新打开录制或转写内容。",
            "approval_required": "已核实该录制允许同企业成员申请访问。申请已提交给有权限的录制创建者或指定主持人审批，批准后会更新访问名单。",
            "owner_action_required": "当前分享设置不支持此申请人的自助申请。请联系录制创建者调整分享范围，客服不会直接绕过权限。",
            "outside_tenant": "申请人不属于该企业，当前企业分享策略不允许自动授予访问。请由录制创建者核对并处理。",
            "asset_processing": "录制仍在生成处理中，建议稍后重试。若长时间没有完成，请转交人工排查。",
            "asset_failed": "录制生成失败，当前无法通过调整分享权限恢复。建议转交人工检查录制状态。",
            "account_restricted": "申请人或企业账户状态限制了访问。请先由企业管理员核实账户状态，再重新尝试。",
            "resource_not_found": "没有找到与当前工单匹配的会议或录制资源。请核对会议号和资源所属企业后再处理。",
            "context_required": "当前证据不足以判断访问结果，建议补充工单信息或转交人工核查。",
        }
        if outcome == "asset_unavailable" and reason == "asset_not_enabled":
            reply = "已核实该会议未生成所需转写内容。权限调整无法补出未生成的逐字稿；请确认会议转写设置，必要时转交人工核查。"
        elif outcome == "asset_unavailable":
            reply = "录制或转写资源当前不可用。请核实资源状态和企业设置，无法恢复时转交人工处理。"
        else:
            reply = replies.get(outcome, replies["context_required"])
        return {"diagnosis": outcome, "reply_draft": reply}

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.stats["embed_calls"] += 1
        return [_hash_embedding(text, self._dimensions) for text in texts]


class OpenAICompatibleModelProvider:
    """Chat + embedding client for OpenAI-compatible APIs.

    Some providers (for example DeepSeek) only expose chat completions and not
    embeddings. Setting ``local_embeddings=True`` keeps chat calls on the
    remote API while embeddings use the same deterministic hash vectors as the
    Mock provider, so the index stays comparable across runs.
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        chat_model: str,
        embedding_model: str = "",
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
        local_embeddings: bool = False,
        local_embedding_dimensions: int = 64,
        max_retries: int = 0,
        retry_backoff_seconds: float = 0.2,
    ):
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        if not base_url.strip() or not api_key.strip():
            raise ValueError("base URL and API key are required")
        if not local_embeddings and not embedding_model.strip():
            raise ValueError("embedding model name is required unless local embeddings are enabled")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._chat_model = chat_model
        self._embedding_model = embedding_model
        self._local_embeddings = local_embeddings
        self._local_embedding_dimensions = local_embedding_dimensions
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._max_retries = max_retries
        self._retry_backoff_seconds = max(0.0, retry_backoff_seconds)
        self.stats: dict[str, Any] = {
            "chat_calls": 0, "chat_errors": 0, "embed_calls": 0, "retries": 0,
            "prompt_tokens": 0, "completion_tokens": 0, "chat_latency_ms": 0.0,
        }

    def usage_info(self) -> dict[str, Any]:
        return {
            "provider": type(self).__name__,
            "chat_model": self._chat_model,
            "embedding": (
                f"local-hash-{self._local_embedding_dimensions}" if self._local_embeddings
                else self._embedding_model
            ),
            "base_url": self._base_url,
            **self.stats,
        }

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        payload = {
            "model": self._chat_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
        }
        self.stats["chat_calls"] += 1
        started = time.perf_counter()
        try:
            response = self._post("chat/completions", payload)
            data = response.json()
            usage = data.get("usage") or {}
            self.stats["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
            self.stats["completion_tokens"] += int(usage.get("completion_tokens") or 0)
        except Exception:
            self.stats["chat_errors"] += 1
            raise
        finally:
            self.stats["chat_latency_ms"] = round(
                float(self.stats["chat_latency_ms"]) + (time.perf_counter() - started) * 1000, 2
            )
        try:
            content = data["choices"][0]["message"]["content"]
            result = content if isinstance(content, dict) else json.loads(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
            raise InvalidModelResponse("chat response was not valid JSON content") from error
        if not isinstance(result, dict):
            raise InvalidModelResponse("chat response JSON must be an object")
        return result

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        self.stats["embed_calls"] += 1
        if self._local_embeddings:
            return [_hash_embedding(text, self._local_embedding_dimensions) for text in texts]
        response = self._post(
            "embeddings", {"model": self._embedding_model, "input": list(texts)}
        )
        try:
            items = response.json()["data"]
            vectors = [item["embedding"] for item in sorted(items, key=lambda item: item["index"])]
            if len(vectors) != len(texts):
                raise InvalidModelResponse("embedding response count did not match input")
            normalized = [[float(value) for value in vector] for vector in vectors]
            if any(not vector or any(not math.isfinite(value) for value in vector) for vector in normalized):
                raise InvalidModelResponse("embedding response contained invalid values")
        except (KeyError, IndexError, TypeError, ValueError) as error:
            if isinstance(error, InvalidModelResponse):
                raise
            raise InvalidModelResponse("embedding response was malformed") from error
        dimensions = {len(vector) for vector in normalized}
        if len(dimensions) != 1:
            raise InvalidModelResponse("embedding vectors had inconsistent dimensions")
        return normalized

    def close(self) -> None:
        self._client.close()

    def _post(self, path: str, payload: dict[str, Any]) -> httpx.Response:
        attempts = self._max_retries + 1
        for attempt in range(attempts):
            try:
                return self._request_once(path, payload)
            except ModelProviderError as error:
                if not error.retryable or attempt == attempts - 1:
                    raise
                self.stats["retries"] += 1
                inc("model_provider_retries_total", labels={"error": type(error).__name__})
                delay = self._retry_backoff_seconds * (2 ** attempt)
                if delay > 0:
                    time.sleep(delay)
        raise AssertionError("unreachable")

    def _request_once(self, path: str, payload: dict[str, Any]) -> httpx.Response:
        try:
            response = self._client.post(
                f"{self._base_url}/{path}",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
            )
        except httpx.TimeoutException as error:
            raise ModelTimeoutError("model provider request timed out", retryable=True) from error
        except httpx.HTTPError as error:
            raise ModelProviderError("model provider transport failed", retryable=True) from error
        if response.is_error:
            raise ModelProviderError(
                "model provider returned an HTTP error",
                status_code=response.status_code,
                retryable=response.status_code == 429 or response.status_code >= 500,
            )
        return response


def _hash_embedding(text: str, dimensions: int) -> list[float]:
    if dimensions < 2:
        raise ValueError("embedding dimensions must be at least 2")
    vector = [0.0] * dimensions
    tokens = re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]", text.lower())
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return vector


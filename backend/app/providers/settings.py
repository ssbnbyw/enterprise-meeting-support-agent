import os
from dataclasses import dataclass
from typing import Literal

from app.providers.model_gateway import MockModelProvider, OpenAICompatibleModelProvider


@dataclass(frozen=True)
class ModelSettings:
    provider: Literal["mock", "openai_compatible"] = "mock"
    base_url: str = ""
    api_key: str = ""
    chat_model: str = ""
    embedding_model: str = ""
    timeout_seconds: float = 30.0

    @classmethod
    def from_environment(cls) -> "ModelSettings":
        provider = os.getenv("MODEL_PROVIDER", "mock")
        if provider not in {"mock", "openai_compatible"}:
            raise ValueError("MODEL_PROVIDER must be mock or openai_compatible")
        timeout_value = float(os.getenv("MODEL_TIMEOUT_SECONDS", "30"))
        if timeout_value <= 0:
            raise ValueError("MODEL_TIMEOUT_SECONDS must be positive")
        return cls(
            provider=provider,
            base_url=os.getenv("MODEL_BASE_URL", ""),
            api_key=os.getenv("MODEL_API_KEY", ""),
            chat_model=os.getenv("MODEL_CHAT_MODEL", ""),
            embedding_model=os.getenv("MODEL_EMBEDDING_MODEL", ""),
            timeout_seconds=timeout_value,
        )


def build_model_provider(settings: ModelSettings):
    if settings.provider == "mock":
        return MockModelProvider()
    if not settings.chat_model or not settings.embedding_model:
        raise ValueError("chat and embedding model names are required for API mode")
    return OpenAICompatibleModelProvider(
        base_url=settings.base_url,
        api_key=settings.api_key,
        chat_model=settings.chat_model,
        embedding_model=settings.embedding_model,
        timeout_seconds=settings.timeout_seconds,
    )


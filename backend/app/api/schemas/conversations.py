from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=12000)

    @field_validator("content")
    @classmethod
    def reject_blank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message content must not be blank")
        return value


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    role: Literal["user", "assistant"]
    content: str
    citations: list[dict]
    meta: dict = Field(default_factory=dict)
    created_at: datetime

    @field_validator("meta", mode="before")
    @classmethod
    def default_meta(cls, value: dict | None) -> dict:
        return value or {}


class ConversationRead(BaseModel):
    id: str
    tenant_id: str
    status: str
    messages: list[MessageRead]


class DraftRead(BaseModel):
    draft: dict
    confirmation_token: str


class DraftUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=12000)
    category: str = Field(min_length=1, max_length=64)
    priority: Literal["normal", "high", "urgent"]
    meeting_no: str = Field(default="", max_length=32)


class ConfirmCreate(BaseModel):
    confirmation_token: str = Field(min_length=20, max_length=64)

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


TicketStatus = Literal[
    "open",
    "in_progress",
    "waiting_for_applicant",
    "waiting_approval",
    "resolved",
    "escalated",
]


class TicketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tenant_id: str
    applicant_member_id: str | None
    meeting_id: str | None
    recording_asset_id: str | None
    conversation_id: str | None = None
    title: str
    description: str
    category: str = "其他"
    status: str
    priority: str
    created_at: datetime


class TicketDetailsUpdate(BaseModel):
    applicant_member_id: str | None = None
    meeting_id: str | None = None
    recording_asset_id: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=12000)


class TicketStatusUpdate(BaseModel):
    status: TicketStatus
    actor: str = Field(default="support-agent", min_length=1, max_length=120)
    reason: str = Field(default="支持处理状态更新", min_length=1, max_length=1000)


class TicketInternalUpdate(BaseModel):
    internal_note: str | None = Field(default=None, max_length=12000)
    reply_draft: str | None = Field(default=None, max_length=12000)


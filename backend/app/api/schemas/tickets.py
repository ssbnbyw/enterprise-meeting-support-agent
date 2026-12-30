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
    meeting_no: str | None = None
    meeting_subject: str | None = None
    recording_asset_id: str | None
    conversation_id: str | None = None
    title: str
    description: str
    category: str = "其他"
    status: str
    priority: str
    tracking_token: str | None = None
    assignee: str | None = None
    sla_due_at: datetime | None = None
    sla_breached: bool = False
    resolved_at: datetime | None = None
    first_response_at: datetime | None = None
    csat_rating: int | None = None
    csat_comment: str | None = None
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


class TicketReplyCreate(BaseModel):
    body: str = Field(min_length=1, max_length=12000)
    actor: str = Field(default="support-agent", min_length=1, max_length=120)
    new_status: TicketStatus | None = None


class TicketReplyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    ticket_id: str
    author_role: str
    author_name: str
    body: str
    created_at: datetime



class TicketAssignInput(BaseModel):
    assignee: str = Field(min_length=1, max_length=120)
    actor: str = Field(default="support", min_length=1, max_length=120)


class PublicReplyCreate(BaseModel):
    body: str = Field(min_length=1, max_length=12000)


class TicketCsatCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)

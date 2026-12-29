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
    title: str
    description: str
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


from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AccessRequestCreate(BaseModel):
    recording_asset_id: str = Field(min_length=1, max_length=120)


class ApprovalDecisionInput(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=2000)


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tenant_id: str
    ticket_id: str
    agent_run_id: str | None
    recording_asset_id: str
    requested_by_member_id: str
    decided_by_member_id: str | None
    status: str
    operation: str
    payload: dict
    decision_note: str | None
    version: int
    created_at: datetime
    decided_at: datetime | None


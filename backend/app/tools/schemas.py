from datetime import datetime

from pydantic import BaseModel


class MeetingSummary(BaseModel):
    meeting_id: str
    meeting_no: str
    subject: str
    status: str
    created_by_member_id: str
    started_at: datetime
    ended_at: datetime | None


class MemberScope(BaseModel):
    member_id: str
    belongs_to_tenant: bool
    is_active: bool
    role: str | None = None


class RecordingContext(BaseModel):
    asset_id: str
    meeting_id: str
    meeting_no: str
    asset_type: str
    asset_status: str
    share_mode: str
    creator_member_id: str
    allowed_member_ids: list[str]


class TenantRecordingSettings(BaseModel):
    tenant_id: str
    account_status: str
    storage_percent: int
    cloud_recording_enabled: bool
    transcription_enabled: bool
    recording_settings_locked: bool
    designated_host_manage_enabled: bool
    enterprise_admin_can_manage_recordings: bool


class MeetingParticipantSummary(BaseModel):
    member_id: str
    participant_role: str
    attendance_status: str


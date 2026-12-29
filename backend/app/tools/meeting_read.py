from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Meeting, MeetingParticipant, Member, RecordingAsset, Tenant
from app.tools.schemas import (
    MeetingParticipantSummary,
    MeetingSummary,
    MemberScope,
    RecordingContext,
    TenantRecordingSettings,
)


def find_meeting_by_number(
    session: Session, *, tenant_id: str, meeting_no: str
) -> MeetingSummary | None:
    meeting = session.scalar(
        select(Meeting).where(
            Meeting.tenant_id == tenant_id,
            Meeting.meeting_no == meeting_no,
        )
    )
    if meeting is None:
        return None
    return MeetingSummary(
        meeting_id=meeting.id,
        meeting_no=meeting.meeting_no,
        subject=meeting.subject,
        status=meeting.status,
        created_by_member_id=meeting.created_by_member_id,
        started_at=meeting.started_at,
        ended_at=meeting.ended_at,
    )


def get_member_scope(
    session: Session, *, tenant_id: str, member_id: str
) -> MemberScope | None:
    member = session.get(Member, member_id)
    if member is None:
        return None
    if member.tenant_id != tenant_id:
        return MemberScope(member_id=member_id, belongs_to_tenant=False, is_active=False)
    return MemberScope(
        member_id=member.id,
        belongs_to_tenant=True,
        is_active=member.is_active,
        role=member.role,
    )


def get_recording_context(
    session: Session, *, tenant_id: str, asset_id: str
) -> RecordingContext | None:
    result = session.execute(
        select(RecordingAsset, Meeting)
        .join(Meeting, RecordingAsset.meeting_id == Meeting.id)
        .where(
            RecordingAsset.id == asset_id,
            RecordingAsset.tenant_id == tenant_id,
            Meeting.tenant_id == tenant_id,
        )
    ).one_or_none()
    if result is None:
        return None
    asset, meeting = result
    return RecordingContext(
        asset_id=asset.id,
        meeting_id=meeting.id,
        meeting_no=meeting.meeting_no,
        asset_type=asset.asset_type,
        asset_status=asset.status,
        share_mode=asset.share_mode,
        creator_member_id=asset.created_by_member_id,
        allowed_member_ids=list(asset.allowed_member_ids),
    )


def get_tenant_recording_settings(
    session: Session, *, tenant_id: str
) -> TenantRecordingSettings | None:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        return None
    settings = tenant.settings
    return TenantRecordingSettings(
        tenant_id=tenant.id,
        account_status=tenant.account_status,
        storage_percent=tenant.storage_percent,
        cloud_recording_enabled=bool(settings.get("cloud_recording_enabled", False)),
        transcription_enabled=bool(settings.get("transcription_enabled", False)),
        recording_settings_locked=bool(settings.get("recording_settings_locked", False)),
        designated_host_manage_enabled=bool(
            settings.get("designated_host_manage_enabled", False)
        ),
        enterprise_admin_can_manage_recordings=bool(
            settings.get("enterprise_admin_can_manage_recordings", False)
        ),
    )


def list_meeting_participants(
    session: Session, *, tenant_id: str, meeting_id: str
) -> list[MeetingParticipantSummary]:
    rows = session.execute(
        select(MeetingParticipant)
        .join(Meeting, MeetingParticipant.meeting_id == Meeting.id)
        .join(Member, MeetingParticipant.member_id == Member.id)
        .where(
            Meeting.id == meeting_id,
            Meeting.tenant_id == tenant_id,
            Member.tenant_id == tenant_id,
        )
        .order_by(MeetingParticipant.member_id)
    ).scalars()
    return [
        MeetingParticipantSummary(
            member_id=row.member_id,
            participant_role=row.participant_role,
            attendance_status=row.attendance_status,
        )
        for row in rows
    ]


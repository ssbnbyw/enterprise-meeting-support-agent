from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AppUser, Meeting, MeetingParticipant, Member, RecordingAsset, Tenant, Ticket
from app.services.auth import ROLE_ADMIN, ROLE_APPLICANT, ROLE_KNOWLEDGE_ADMIN, ROLE_SUPPORT, new_demo_user


DEMO_TENANT_ID = "tenant-northstar"


def seed_demo_data(session: Session) -> dict[str, int]:
    """Insert a fixed, synthetic meeting-support dataset once per database."""
    if session.get(Tenant, DEMO_TENANT_ID) is not None:
        _ensure_demo_users(session)
        return _counts(session)

    now = datetime.now(timezone.utc)
    alpha = Tenant(
        id=DEMO_TENANT_ID,
        name="Northstar Collaboration",
        plan="enterprise",
        account_status="active",
        storage_percent=62,
        settings={
            "cloud_recording_enabled": True,
            "transcription_enabled": True,
            "recording_settings_locked": False,
            "designated_host_manage_enabled": True,
        },
    )
    beta = Tenant(
        id="tenant-lakeside",
        name="Lakeside Research",
        plan="business",
        account_status="active",
        storage_percent=35,
        settings={"cloud_recording_enabled": True, "transcription_enabled": True},
    )
    members = [
        Member(id="member-creator", tenant_id=alpha.id, display_name="Mina Chen", email="mina@northstar.example", role="creator"),
        Member(id="member-host", tenant_id=alpha.id, display_name="Alex Wu", email="alex@northstar.example", role="designated_host"),
        Member(id="member-admin", tenant_id=alpha.id, display_name="Rui Lin", email="rui@northstar.example", role="enterprise_admin"),
        Member(id="member-applicant", tenant_id=alpha.id, display_name="Kai Zhang", email="kai@northstar.example", role="member"),
        Member(id="member-outsider", tenant_id=beta.id, display_name="Sam Lee", email="sam@lakeside.example", role="member"),
    ]
    meeting = Meeting(
        id="meeting-quarterly-review",
        tenant_id=alpha.id,
        meeting_no="846-210-375",
        subject="季度项目复盘",
        created_by_member_id="member-creator",
        status="ended",
        started_at=now - timedelta(days=2, hours=1),
        ended_at=now - timedelta(days=2),
    )
    assets = [
        RecordingAsset(
            id="asset-requestable-recording",
            tenant_id=alpha.id,
            meeting_id=meeting.id,
            created_by_member_id="member-creator",
            asset_type="cloud_recording",
            status="ready",
            share_mode="same_company_request",
            allowed_member_ids=[],
        ),
        RecordingAsset(
            id="asset-specific-recording",
            tenant_id=alpha.id,
            meeting_id=meeting.id,
            created_by_member_id="member-creator",
            asset_type="cloud_recording",
            status="ready",
            share_mode="specific_users",
            allowed_member_ids=["member-creator"],
        ),
        RecordingAsset(
            id="asset-processing-recording",
            tenant_id=alpha.id,
            meeting_id=meeting.id,
            created_by_member_id="member-creator",
            asset_type="cloud_recording",
            status="processing",
            share_mode="same_company_request",
            allowed_member_ids=[],
        ),
        RecordingAsset(
            id="asset-disabled-transcript",
            tenant_id=alpha.id,
            meeting_id=meeting.id,
            created_by_member_id="member-creator",
            asset_type="transcript",
            status="not_enabled",
            share_mode="same_company_request",
            allowed_member_ids=[],
        ),
    ]
    participants = [
        MeetingParticipant(meeting_id=meeting.id, member_id=member_id, participant_role=role)
        for member_id, role in [
            ("member-creator", "creator"),
            ("member-host", "host"),
            ("member-applicant", "attendee"),
        ]
    ]
    tickets = [
        Ticket(
            id="ticket-request-access",
            tenant_id=alpha.id,
            applicant_member_id="member-applicant",
            meeting_id=meeting.id,
            recording_asset_id="asset-requestable-recording",
            title="无法查看项目复盘录制",
            description="我参加了会议，但打开云录制时提示需要申请访问权限。",
        ),
        Ticket(
            id="ticket-external-applicant",
            tenant_id=alpha.id,
            applicant_member_id="member-outsider",
            meeting_id=meeting.id,
            recording_asset_id="asset-requestable-recording",
            title="外部成员请求录制访问",
            description="外部协作方反馈无法查看会议录制。",
        ),
        Ticket(
            id="ticket-specific-share",
            tenant_id=alpha.id,
            applicant_member_id="member-applicant",
            meeting_id=meeting.id,
            recording_asset_id="asset-specific-recording",
            title="被指定分享范围拦截",
            description="我能参加会议，但不在录制的指定分享名单中。",
        ),
        Ticket(
            id="ticket-recording-processing",
            tenant_id=alpha.id,
            applicant_member_id="member-applicant",
            meeting_id=meeting.id,
            recording_asset_id="asset-processing-recording",
            title="录制仍在处理中",
            description="会议刚结束，目前还看不到录制文件。",
        ),
        Ticket(
            id="ticket-transcript-disabled",
            tenant_id=alpha.id,
            applicant_member_id="member-applicant",
            meeting_id=meeting.id,
            recording_asset_id="asset-disabled-transcript",
            title="会议没有转写内容",
            description="我可以打开录制，但详情页没有逐字稿。",
            category="转写可用性",
            priority="high",
        ),
        Ticket(
            id="ticket-needs-info",
            tenant_id=alpha.id,
            applicant_member_id=None,
            meeting_id=None,
            recording_asset_id=None,
            title="无法访问会议内容",
            description="会议内容打不开，请帮忙看一下。",
        ),
    ]

    session.add_all([alpha, beta, *members, meeting, *assets, *participants, *tickets])
    session.flush()
    _ensure_demo_users(session)
    return _counts(session)


DEMO_USERS: tuple[dict, ...] = (
    {
        "user_id": "user-applicant",
        "tenant_id": DEMO_TENANT_ID,
        "email": "kai@northstar.example",
        "display_name": "Kai Zhang（申请人）",
        "role": ROLE_APPLICANT,
        "member_id": "member-applicant",
    },
    {
        "user_id": "user-support",
        "tenant_id": DEMO_TENANT_ID,
        "email": "support@northstar.example",
        "display_name": "Li Wei（支持处理员）",
        "role": ROLE_SUPPORT,
        "member_id": None,
    },
    {
        "user_id": "user-creator",
        "tenant_id": DEMO_TENANT_ID,
        "email": "creator@northstar.example",
        "display_name": "Mina Chen（录制创建者 / 支持）",
        "role": ROLE_SUPPORT,
        "member_id": "member-creator",
    },
    {
        "user_id": "user-kb-admin",
        "tenant_id": DEMO_TENANT_ID,
        "email": "kb@northstar.example",
        "display_name": "Qiao Yu（知识管理员）",
        "role": ROLE_KNOWLEDGE_ADMIN,
        "member_id": None,
    },
    {
        "user_id": "user-admin",
        "tenant_id": DEMO_TENANT_ID,
        "email": "admin@northstar.example",
        "display_name": "Rui Lin（管理员）",
        "role": ROLE_ADMIN,
        "member_id": "member-admin",
    },
    {
        "user_id": "user-lakeside-applicant",
        "tenant_id": "tenant-lakeside",
        "email": "sam@lakeside.example",
        "display_name": "Sam Lee（外部申请人）",
        "role": ROLE_APPLICANT,
        "member_id": "member-outsider",
    },
)


def _ensure_demo_users(session: Session) -> None:
    existing_emails = set(session.scalars(select(AppUser.email)).all())
    created: list[AppUser] = []
    for spec in DEMO_USERS:
        if spec["email"] in existing_emails:
            continue
        created.append(new_demo_user(**spec))
    if created:
        session.add_all(created)
        session.flush()


def _counts(session: Session) -> dict[str, int]:
    return {
        "tenants": session.scalar(select(func.count()).select_from(Tenant)) or 0,
        "members": session.scalar(select(func.count()).select_from(Member)) or 0,
        "meetings": session.scalar(select(func.count()).select_from(Meeting)) or 0,
        "recording_assets": session.scalar(select(func.count()).select_from(RecordingAsset)) or 0,
        "tickets": session.scalar(select(func.count()).select_from(Ticket)) or 0,
        "app_users": session.scalar(select(func.count()).select_from(AppUser)) or 0,
    }

from sqlalchemy.orm import Session

import app.models  # noqa: F401 - import models so SQLAlchemy registers all tables.
from app.db.base import Base
from app.db.session import make_engine
from app.services.demo_seed import seed_demo_data
from app.tools.meeting_read import (
    find_meeting_by_number,
    get_member_scope,
    get_recording_context,
    get_tenant_recording_settings,
    list_meeting_participants,
)


def make_test_session() -> Session:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_meeting_lookup_is_scoped_to_tenant() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        meeting = find_meeting_by_number(
            session, tenant_id="tenant-northstar", meeting_no="846-210-375"
        )
        hidden = find_meeting_by_number(
            session, tenant_id="tenant-lakeside", meeting_no="846-210-375"
        )

        assert meeting is not None
        assert meeting.subject == "季度项目复盘"
        assert hidden is None


def test_member_scope_returns_only_tenant_local_details() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        local = get_member_scope(
            session, tenant_id="tenant-northstar", member_id="member-applicant"
        )
        external = get_member_scope(
            session, tenant_id="tenant-northstar", member_id="member-outsider"
        )

        assert local is not None and local.belongs_to_tenant is True
        assert local.role == "member"
        assert external is not None and external.belongs_to_tenant is False
        assert external.role is None


def test_recording_context_does_not_disclose_cross_tenant_asset() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        context = get_recording_context(
            session,
            tenant_id="tenant-northstar",
            asset_id="asset-requestable-recording",
        )
        hidden = get_recording_context(
            session,
            tenant_id="tenant-lakeside",
            asset_id="asset-requestable-recording",
        )

        assert context is not None
        assert context.share_mode == "same_company_request"
        assert context.asset_status == "ready"
        assert hidden is None


def test_tenant_settings_expose_only_recording_relevant_fields() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        settings = get_tenant_recording_settings(session, tenant_id="tenant-northstar")

        assert settings is not None
        assert settings.cloud_recording_enabled is True
        assert settings.transcription_enabled is True
        assert settings.designated_host_manage_enabled is True
        assert not hasattr(settings, "settings")


def test_participant_list_is_tenant_scoped() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        participants = list_meeting_participants(
            session,
            tenant_id="tenant-northstar",
            meeting_id="meeting-quarterly-review",
        )
        hidden = list_meeting_participants(
            session,
            tenant_id="tenant-lakeside",
            meeting_id="meeting-quarterly-review",
        )

        assert len(participants) == 3
        assert hidden == []

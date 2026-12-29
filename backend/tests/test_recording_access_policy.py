from sqlalchemy.orm import Session

import app.models  # noqa: F401 - import models so SQLAlchemy registers all tables.
from app.db.base import Base
from app.db.session import make_engine
from app.models import Tenant
from app.policies.recording_access import AccessOutcome, evaluate_recording_access
from app.services.demo_seed import seed_demo_data


def make_test_session() -> Session:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_same_company_request_requires_approval_by_resource_eligible_roles() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        decision = evaluate_recording_access(
            session,
            tenant_id="tenant-northstar",
            applicant_member_id="member-applicant",
            recording_asset_id="asset-requestable-recording",
        )

        assert decision.outcome == AccessOutcome.APPROVAL_REQUIRED
        assert decision.can_create_request is True
        assert decision.eligible_approver_ids == ("member-creator", "member-host")


def test_external_applicant_cannot_use_same_company_request_path() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        decision = evaluate_recording_access(
            session,
            tenant_id="tenant-northstar",
            applicant_member_id="member-outsider",
            recording_asset_id="asset-requestable-recording",
        )

        assert decision.outcome == AccessOutcome.OUTSIDE_TENANT
        assert decision.can_create_request is False


def test_specific_share_needs_owner_action_unless_member_is_listed() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        denied = evaluate_recording_access(
            session,
            tenant_id="tenant-northstar",
            applicant_member_id="member-applicant",
            recording_asset_id="asset-specific-recording",
        )
        allowed = evaluate_recording_access(
            session,
            tenant_id="tenant-northstar",
            applicant_member_id="member-creator",
            recording_asset_id="asset-specific-recording",
        )

        assert denied.outcome == AccessOutcome.OWNER_ACTION_REQUIRED
        assert allowed.outcome == AccessOutcome.ALLOWED


def test_processing_and_disabled_assets_do_not_create_access_requests() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        processing = evaluate_recording_access(
            session,
            tenant_id="tenant-northstar",
            applicant_member_id="member-applicant",
            recording_asset_id="asset-processing-recording",
        )
        disabled = evaluate_recording_access(
            session,
            tenant_id="tenant-northstar",
            applicant_member_id="member-applicant",
            recording_asset_id="asset-disabled-transcript",
        )

        assert processing.outcome == AccessOutcome.ASSET_PROCESSING
        assert disabled.outcome == AccessOutcome.ASSET_UNAVAILABLE
        assert not processing.can_create_request
        assert not disabled.can_create_request


def test_designated_host_eligibility_depends_on_tenant_setting() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        tenant = session.get(Tenant, "tenant-northstar")
        assert tenant is not None
        tenant.settings = {**tenant.settings, "designated_host_manage_enabled": False}
        session.flush()

        decision = evaluate_recording_access(
            session,
            tenant_id=tenant.id,
            applicant_member_id="member-applicant",
            recording_asset_id="asset-requestable-recording",
        )

        assert decision.eligible_approver_ids == ("member-creator",)


def test_asset_is_not_disclosed_across_tenants() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        decision = evaluate_recording_access(
            session,
            tenant_id="tenant-lakeside",
            applicant_member_id="member-outsider",
            recording_asset_id="asset-requestable-recording",
        )

        assert decision.outcome == AccessOutcome.RESOURCE_NOT_FOUND

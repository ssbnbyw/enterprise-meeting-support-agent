import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - import models so SQLAlchemy registers all tables.
from app.api.approvals import decide_approval, request_recording_access
from app.api.schemas.approvals import AccessRequestCreate, ApprovalDecisionInput
from app.db.base import Base
from app.db.session import make_engine
from app.models import ApprovalRequest, AuditEvent, RecordingAsset, Ticket
from app.policies.recording_access import AccessOutcome, evaluate_recording_access
from app.services.demo_seed import seed_demo_data


def make_test_session() -> Session:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def create_request(session: Session, *, key: str = "request-key-0001"):
    return request_recording_access(
        "ticket-request-access",
        tenant_id="tenant-northstar",
        body=AccessRequestCreate(recording_asset_id="asset-requestable-recording"),
        idempotency_key=key,
        session=session,
    )


def test_create_access_request_is_policy_checked_and_idempotent() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        first = create_request(session)
        replay = create_request(session)
        ticket = session.get(Ticket, "ticket-request-access")
        requests = session.scalars(select(ApprovalRequest)).all()
        audits = session.scalars(
            select(AuditEvent).where(AuditEvent.action == "access_request_created")
        ).all()

        assert first.id == replay.id
        assert first.status == "pending"
        assert ticket is not None and ticket.status == "waiting_approval"
        assert len(requests) == 1
        assert len(audits) == 1


def test_idempotency_key_cannot_be_reused_for_a_different_request() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        create_request(session)

        with pytest.raises(HTTPException) as error:
            request_recording_access(
                "ticket-specific-share",
                tenant_id="tenant-northstar",
                body=AccessRequestCreate(recording_asset_id="asset-specific-recording"),
                idempotency_key="request-key-0001",
                session=session,
            )
        assert error.value.status_code == 409


def test_policy_that_does_not_allow_request_is_rejected() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        with pytest.raises(HTTPException) as error:
            request_recording_access(
                "ticket-specific-share",
                tenant_id="tenant-northstar",
                body=AccessRequestCreate(recording_asset_id="asset-specific-recording"),
                idempotency_key="request-key-0002",
                session=session,
            )
        assert error.value.status_code == 409


def test_only_currently_eligible_approver_can_execute_grant() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        request = create_request(session)

        with pytest.raises(HTTPException) as error:
            decide_approval(
                request.id,
                tenant_id="tenant-northstar",
                body=ApprovalDecisionInput(decision="approved"),
                actor_member_id="member-applicant",
                session=session,
            )
        assert error.value.status_code == 403
        asset = session.get(RecordingAsset, "asset-requestable-recording")
        assert asset is not None and "member-applicant" not in asset.allowed_member_ids

        completed = decide_approval(
            request.id,
            tenant_id="tenant-northstar",
            body=ApprovalDecisionInput(decision="approved", note="按资源权限批准"),
            actor_member_id="member-host",
            session=session,
        )
        assert completed.status == "executed"
        asset = session.get(RecordingAsset, "asset-requestable-recording")
        assert asset is not None and "member-applicant" in asset.allowed_member_ids
        check = evaluate_recording_access(
            session,
            tenant_id="tenant-northstar",
            applicant_member_id="member-applicant",
            recording_asset_id=asset.id,
        )
        assert check.outcome == AccessOutcome.ALLOWED


def test_rejection_does_not_change_recording_access() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        request = create_request(session, key="request-key-0003")

        rejected = decide_approval(
            request.id,
            tenant_id="tenant-northstar",
            body=ApprovalDecisionInput(decision="rejected", note="不符合当前访问范围"),
            actor_member_id="member-creator",
            session=session,
        )

        asset = session.get(RecordingAsset, "asset-requestable-recording")
        ticket = session.get(Ticket, "ticket-request-access")
        assert rejected.status == "rejected"
        assert asset is not None and "member-applicant" not in asset.allowed_member_ids
        assert ticket is not None and ticket.status == "in_progress"


def test_stale_policy_prevents_approval_and_grant() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        request = create_request(session, key="request-key-0004")
        asset = session.get(RecordingAsset, "asset-requestable-recording")
        assert asset is not None
        asset.share_mode = "specific_users"
        session.flush()

        with pytest.raises(HTTPException) as error:
            decide_approval(
                request.id,
                tenant_id="tenant-northstar",
                body=ApprovalDecisionInput(decision="approved"),
                actor_member_id="member-creator",
                session=session,
            )
        assert error.value.status_code == 409
        assert "member-applicant" not in asset.allowed_member_ids


def test_repeated_same_decision_is_idempotent() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        request = create_request(session, key="request-key-0005")
        decision = ApprovalDecisionInput(decision="approved")

        first = decide_approval(
            request.id,
            tenant_id="tenant-northstar",
            body=decision,
            actor_member_id="member-creator",
            session=session,
        )
        replay = decide_approval(
            request.id,
            tenant_id="tenant-northstar",
            body=decision,
            actor_member_id="member-creator",
            session=session,
        )
        grant_audits = session.scalars(
            select(AuditEvent).where(AuditEvent.action == "recording_access_granted")
        ).all()

        assert first.id == replay.id
        assert replay.status == "executed"
        assert len(grant_audits) == 1


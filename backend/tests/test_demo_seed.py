from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - import models so SQLAlchemy registers all tables.
from app.db.base import Base
from app.db.session import make_engine
from app.models import AgentRun, KnowledgeDocument, MeetingParticipant, Member, Tenant, Ticket
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES, SOURCE_VERSION
from app.retrieval.indexer import ingest_documents
from app.services.demo_seed import seed_demo_data
from app.workflow.runtime import build_runtime_dependencies


def make_test_session() -> Session:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_seed_is_repeatable_and_has_expected_counts() -> None:
    with make_test_session() as session:
        first = seed_demo_data(session)
        second = seed_demo_data(session)

        assert first == {
            "tenants": 2,
            "members": 5,
            "meetings": 1,
            "recording_assets": 4,
            "tickets": 6,
            "app_users": 6,
        }
        assert second == first


def test_seed_covers_key_business_edge_cases() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        incomplete = session.get(Ticket, "ticket-needs-info")
        external = session.get(Ticket, "ticket-external-applicant")
        assert incomplete is not None
        assert incomplete.applicant_member_id is None
        assert incomplete.recording_asset_id is None
        assert external is not None
        applicant = session.get(Member, external.applicant_member_id)
        assert applicant is not None
        assert applicant.tenant_id != external.tenant_id

        participants = session.scalars(select(MeetingParticipant)).all()
        assert len(participants) == 3


def test_agent_run_keeps_ticket_and_checkpoint_thread_link() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        run = AgentRun(ticket_id="ticket-request-access", thread_id="ticket-request-access")
        session.add(run)
        session.flush()

        assert run.ticket_id == "ticket-request-access"
        assert run.thread_id == "ticket-request-access"
        assert session.get(Tenant, "tenant-northstar") is not None


def test_demo_setup_indexes_versioned_public_rules() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        count = ingest_documents(
            session,
            PUBLIC_RULE_SUMMARIES,
            MockModelProvider(),
            source_version=SOURCE_VERSION,
        )

        documents = session.query(KnowledgeDocument).all()
        assert count >= len(PUBLIC_RULE_SUMMARIES)
        assert len(documents) == len(PUBLIC_RULE_SUMMARIES) == 64
        assert all(document.source_version for document in documents)
        assert sum(document.is_active for document in documents) == 62
        inactive = {document.id for document in documents if not document.is_active}
        assert inactive == {"recording-share-permission-legacy", "trial-storage-policy-2025"}


def test_missing_context_requests_only_the_next_useful_information() -> None:
    from app.db.session import make_session_factory

    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        seed_demo_data(session)
        session.commit()

    load_context = build_runtime_dependencies(session_factory, MockModelProvider()).load_context
    first_question = load_context(
        {"tenant_id": "tenant-northstar", "ticket_id": "ticket-needs-info"}
    )
    assert first_question["missing_fields"] == ["applicant_member_id", "meeting_no"]

    second_question = load_context(
        {
            "tenant_id": "tenant-northstar",
            "ticket_id": "ticket-needs-info",
            "applicant_member_id": "member-applicant",
            "meeting_no": "846-210-375",
        }
    )
    assert second_question["missing_fields"] == ["requested_asset_type"]
    engine.dispose()

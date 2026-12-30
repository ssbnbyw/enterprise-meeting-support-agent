import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - import models so SQLAlchemy registers all tables.
from app.api.schemas.tickets import TicketDetailsUpdate, TicketInternalUpdate, TicketStatusUpdate
from app.api.tickets import read_ticket, read_ticket_context, read_tickets, update_details, update_internal, update_status
from app.db.base import Base
from app.db.session import make_engine
from app.models import AgentRun, AuditEvent, Conversation, ConversationMessage, Ticket
from app.services.demo_seed import seed_demo_data


def make_test_session() -> Session:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_ticket_list_is_tenant_scoped_and_can_filter_status() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        tickets = read_tickets(session, tenant_id="tenant-northstar", status=None, limit=100)
        other_tenant = read_tickets(session, tenant_id="tenant-lakeside", status=None, limit=100)
        assert len(tickets) == 6
        assert other_tenant == []

        in_progress = update_status(
            "ticket-request-access",
            tenant_id="tenant-northstar",
            update=TicketStatusUpdate(status="in_progress"),
            session=session,
        )
        assert in_progress.status == "in_progress"
        filtered = read_tickets(
            session, tenant_id="tenant-northstar", status="in_progress", limit=100
        )
        assert [ticket.id for ticket in filtered] == ["ticket-request-access"]
        by_category = read_tickets(session, tenant_id="tenant-northstar", status=None,
                                   category="转写可用性", limit=100)
        assert [ticket.id for ticket in by_category] == ["ticket-transcript-disabled"]
        high_transcript = read_tickets(session, tenant_id="tenant-northstar", status=None,
                                       category="转写可用性", priority="high", limit=100)
        assert [ticket.id for ticket in high_transcript] == ["ticket-transcript-disabled"]


def test_ticket_details_can_be_completed_with_tenant_owned_references() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        ticket = update_details(
            "ticket-needs-info",
            tenant_id="tenant-northstar",
            update=TicketDetailsUpdate(
                applicant_member_id="member-applicant",
                meeting_id="meeting-quarterly-review",
                recording_asset_id="asset-requestable-recording",
            ),
            session=session,
        )

        assert ticket.applicant_member_id == "member-applicant"
        assert ticket.meeting_id == "meeting-quarterly-review"
        assert ticket.recording_asset_id == "asset-requestable-recording"


def test_ticket_lookup_hides_records_from_other_tenant() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        with pytest.raises(HTTPException) as error:
            read_ticket(
                "ticket-request-access", tenant_id="tenant-lakeside", session=session
            )
        assert error.value.status_code == 404


def test_ticket_rejects_cross_tenant_meeting_reference() -> None:
    with make_test_session() as session:
        seed_demo_data(session)

        with pytest.raises(HTTPException) as error:
            update_details(
                "ticket-needs-info",
                tenant_id="tenant-northstar",
                update=TicketDetailsUpdate(meeting_id="missing-meeting"),
                session=session,
            )
        assert error.value.status_code == 422


def test_resolved_ticket_is_terminal() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        ticket = session.scalar(select(Ticket).where(Ticket.id == "ticket-request-access"))
        assert ticket is not None
        ticket.status = "resolved"
        session.flush()

        with pytest.raises(HTTPException) as error:
            update_status(
                ticket.id,
                tenant_id=ticket.tenant_id,
                update=TicketStatusUpdate(status="in_progress"),
                session=session,
            )
        assert error.value.status_code == 409


def test_ticket_context_includes_conversation_evidence_draft_and_runs() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        conversation = Conversation(id="context-conversation", tenant_id="tenant-northstar",
                                    status="submitted", draft={"category_source": "Agent 建议"})
        session.add(conversation)
        session.flush()
        ticket = session.get(Ticket, "ticket-request-access")
        ticket.conversation_id = conversation.id
        session.add(ConversationMessage(conversation_id=conversation.id, role="user",
                                        content="无法打开录制", citations=[]))
        session.add(AgentRun(ticket_id=ticket.id, thread_id="context-run", status="ready_to_reply"))
        session.flush()
        context = read_ticket_context(ticket.id, "tenant-northstar", session)
        assert context["messages"][0].content == "无法打开录制"
        assert context["draft"]["category_source"] == "Agent 建议"
        assert context["runs"][0]["status"] == "ready_to_reply"


def test_internal_notes_reply_draft_and_status_audit_are_persisted() -> None:
    with make_test_session() as session:
        seed_demo_data(session)
        updated = update_internal("ticket-request-access", "tenant-northstar",
            TicketInternalUpdate(internal_note="检查分享名单", reply_draft="请重新打开录制"), session)
        assert updated.internal_note == "检查分享名单"
        assert updated.reply_draft == "请重新打开录制"
        update_status("ticket-request-access", "tenant-northstar",
            TicketStatusUpdate(status="in_progress", actor="member-support-1", reason="开始核查"), session)
        event = session.query(AuditEvent).filter_by(ticket_id="ticket-request-access").one()
        assert event.details == {"from": "open", "to": "in_progress", "actor": "member-support-1", "reason": "开始核查"}


def test_ticket_routes_are_registered_in_api_schema() -> None:
    from app.main import create_app

    schema = create_app("sqlite+pysqlite:///:memory:").openapi()

    assert "/tickets" in schema["paths"]
    assert "/tickets/{ticket_id}" in schema["paths"]
    assert "/tickets/{ticket_id}/details" in schema["paths"]
    assert "/tickets/{ticket_id}/status" in schema["paths"]


def test_ticket_list_and_schema_expose_meeting_number_and_subject() -> None:
    from app.api.schemas.tickets import TicketRead

    with make_test_session() as session:
        seed_demo_data(session)
        tickets = read_tickets(session, tenant_id="tenant-northstar", status=None, limit=100)
        with_meeting = next(ticket for ticket in tickets if ticket.id == "ticket-transcript-disabled")
        assert with_meeting.meeting_no == "846-210-375"
        payload = TicketRead.model_validate(with_meeting).model_dump()
        assert payload["meeting_no"] == "846-210-375"
        assert payload["meeting_subject"]

        orphan = next(ticket for ticket in tickets if ticket.id == "ticket-needs-info")
        assert TicketRead.model_validate(orphan).meeting_no is None

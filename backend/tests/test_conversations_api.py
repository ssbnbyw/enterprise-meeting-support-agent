from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.api.conversations import associate_related_ticket, cancel_draft, confirm_draft, create_conversation, create_draft, edit_draft, read_conversation, send_message, stream_message
from app.api.schemas.conversations import ConfirmCreate, MessageCreate
from app.db.base import Base
from app.db.session import make_engine
from app.services.demo_seed import seed_demo_data


def make_session(database_url: str = "sqlite+pysqlite:///:memory:") -> Session:
    engine = make_engine(database_url)
    Base.metadata.create_all(engine)
    return Session(engine, expire_on_commit=False)


def empty_provider_request() -> SimpleNamespace:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model_provider=None)))


def test_conversation_create_send_and_read_are_persisted() -> None:
    with make_session() as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        result = send_message(created["id"], MessageCreate(content="找不到会议转写"),
                              empty_provider_request(), session, tenant_id="tenant-northstar")
        assert [message.role for message in result["messages"]] == ["user", "assistant"]
        assert "会议号" in result["messages"][1].content
        session.commit()
        restored = read_conversation(created["id"], session, tenant_id="tenant-northstar")
        assert [message.content for message in restored["messages"]] == [
            "找不到会议转写", result["messages"][1].content
        ]


def test_conversation_lookup_is_tenant_scoped() -> None:
    with make_session() as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        with pytest.raises(HTTPException) as error:
            read_conversation(created["id"], session, tenant_id="tenant-lakeside")
        assert error.value.status_code == 404


def test_conversation_messages_reject_empty_and_oversized_input() -> None:
    with pytest.raises(ValidationError):
        MessageCreate(content=" ")
    with pytest.raises(ValidationError):
        MessageCreate(content="x" * 12001)


def test_conversation_survives_database_reopen(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'conversation.sqlite'}"
    with make_session(database_url) as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        send_message(created["id"], MessageCreate(content="录制打不开"),
                     empty_provider_request(), session, tenant_id="tenant-northstar")
        session.commit()
        conversation_id = created["id"]
    with make_session(database_url) as session:
        restored = read_conversation(conversation_id, session, tenant_id="tenant-northstar")
        assert len(restored["messages"]) == 2


def test_message_sse_emits_progress_message_and_completion() -> None:
    import anyio

    with make_session() as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        response = stream_message(created["id"], MessageCreate(content="转写在哪里"),
                                  empty_provider_request(), session, tenant_id="tenant-northstar")
        async def collect() -> list[str]:
            return [frame async for frame in response.body_iterator]
        frames = anyio.run(collect)
        assert [frame.splitlines()[0] for frame in frames] == [
            "event: status", "event: message", "event: completed"
        ]


def test_message_sse_returns_sanitized_error_for_missing_conversation() -> None:
    import anyio

    with make_session() as session:
        seed_demo_data(session)
        response = stream_message("missing", MessageCreate(content="help"),
                                  empty_provider_request(), session, tenant_id="tenant-northstar")
        async def collect() -> list[str]:
            return [frame async for frame in response.body_iterator]
        frames = anyio.run(collect)
        assert frames[-1].startswith("event: error\ndata: {")
        assert "conversation_http_404" in frames[-1] and "trace_id" in frames[-1]


def test_out_of_scope_question_is_explicitly_declined() -> None:
    with make_session() as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        result = send_message(created["id"], MessageCreate(content="帮我订一张机票"),
                              empty_provider_request(), session, tenant_id="tenant-northstar")
        answer = result["messages"][-1].content
        assert "支持范围" in answer
        assert "创建工单" in answer or "转人工" in answer


def test_draft_sources_are_explicit_and_cancel_creates_no_ticket() -> None:
    from sqlalchemy import select
    from app.models import Ticket

    with make_session() as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        send_message(created["id"], MessageCreate(content="846-210-375 的转写打不开"),
                     empty_provider_request(), session, tenant_id="tenant-northstar")
        result = create_draft(created["id"], session, tenant_id="tenant-northstar")
        assert result["draft"]["meeting_no_source"] == "用户原话"
        assert result["draft"]["category_source"] == "Agent 建议，待用户确认"
        cancel_draft(created["id"], session, tenant_id="tenant-northstar")
        assert session.scalar(select(Ticket).where(Ticket.conversation_id == created["id"])) is None


def test_ticket_confirmation_gate_and_replay_are_idempotent() -> None:
    from sqlalchemy import select, func
    from app.models import Ticket

    with make_session() as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        send_message(created["id"], MessageCreate(content="846-210-375 转写打不开"),
                     empty_provider_request(), session, tenant_id="tenant-northstar")
        draft = create_draft(created["id"], session, tenant_id="tenant-northstar")
        with pytest.raises(HTTPException) as error:
            confirm_draft(created["id"], ConfirmCreate(confirmation_token="x" * 24), session,
                          tenant_id="tenant-northstar", idempotency_key="confirm-test-1")
        assert error.value.status_code == 403
        assert session.scalar(select(func.count()).select_from(Ticket).where(
            Ticket.conversation_id == created["id"])) == 0
        result = confirm_draft(created["id"], ConfirmCreate(confirmation_token=draft["confirmation_token"]), session,
                               tenant_id="tenant-northstar", idempotency_key="confirm-test-1")
        replay = confirm_draft(created["id"], ConfirmCreate(confirmation_token=draft["confirmation_token"]), session,
                               tenant_id="tenant-northstar", idempotency_key="confirm-test-1")
        assert result["created"] is True
        assert replay["ticket"].id == result["ticket"].id
        assert session.scalar(select(func.count()).select_from(Ticket).where(
            Ticket.conversation_id == created["id"])) == 1


def test_invalid_meeting_number_keeps_draft_retryable() -> None:
    from app.api.schemas.conversations import DraftUpdate
    from app.models import Conversation

    with make_session() as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        send_message(created["id"], MessageCreate(content="转写打不开"), empty_provider_request(),
                     session, tenant_id="tenant-northstar")
        draft = create_draft(created["id"], session, tenant_id="tenant-northstar")
        edit_draft(created["id"], DraftUpdate(title="转写打不开", description="转写打不开",
                   category="转写可用性", priority="normal", meeting_no="12"), session,
                   tenant_id="tenant-northstar")
        with pytest.raises(HTTPException) as error:
            confirm_draft(created["id"], ConfirmCreate(confirmation_token=draft["confirmation_token"]),
                          session, tenant_id="tenant-northstar", idempotency_key="confirm-test-2")
        assert error.value.status_code == 422
        assert session.get(Conversation, created["id"]).status == "draft"


def test_related_ticket_lookup_is_tenant_scoped_and_associates_open_ticket() -> None:
    with make_session() as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        send_message(created["id"], MessageCreate(content="846-210-375 转写打不开"),
                     empty_provider_request(), session, tenant_id="tenant-northstar")
        draft = create_draft(created["id"], session, tenant_id="tenant-northstar")
        assert any(ticket["id"] == "ticket-transcript-disabled" for ticket in draft["draft"]["related_tickets"])
        result = associate_related_ticket(created["id"], "ticket-transcript-disabled", session,
                                          tenant_id="tenant-northstar")
        assert result["ticket"].id == "ticket-transcript-disabled"
        other = create_conversation(session, tenant_id="tenant-lakeside")
        with pytest.raises(HTTPException) as error:
            associate_related_ticket(other["id"], "ticket-transcript-disabled", session,
                                     tenant_id="tenant-lakeside")
        assert error.value.status_code == 404


def test_concurrent_confirmations_create_one_ticket(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy import select, func
    from app.models import Ticket

    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / 'confirm-race.sqlite'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_demo_data(session)
        created = create_conversation(session, tenant_id="tenant-northstar")
        send_message(created["id"], MessageCreate(content="转写打不开"), empty_provider_request(),
                     session, tenant_id="tenant-northstar")
        draft = create_draft(created["id"], session, tenant_id="tenant-northstar")
        session.commit()
    barrier = Barrier(2)
    def submit() -> str:
        with Session(engine, expire_on_commit=False) as session:
            barrier.wait()
            result = confirm_draft(created["id"], ConfirmCreate(confirmation_token=draft["confirmation_token"]),
                session, tenant_id="tenant-northstar", idempotency_key="same-confirmation")
            session.commit()
            return result["ticket"].id
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _: submit(), range(2)))
    with Session(engine) as session:
        assert ids[0] == ids[1]
        assert session.scalar(select(func.count()).select_from(Ticket).where(
            Ticket.conversation_id == created["id"])) == 1
    engine.dispose()

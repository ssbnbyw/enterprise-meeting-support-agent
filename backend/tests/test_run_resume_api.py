from pathlib import Path
from types import SimpleNamespace

import pytest

import app.models  # noqa: F401
from fastapi import HTTPException
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from sqlalchemy.orm import Session

from app.api.runs import persist_run_status, resume_diagnosis, run_event_stream
from app.api.schemas.runs import RunResumeInput
from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.models import AgentRun, ApprovalRequest, RecordingAsset
from app.models import Ticket
from app.providers.model_gateway import MockModelProvider
from app.services.demo_seed import seed_demo_data
from app.workflow.runtime import compile_runtime_graph


def test_missing_information_resume_continues_same_checkpoint_thread(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / 'resume-api.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        seed_demo_data(session)
        run = AgentRun(ticket_id="ticket-needs-info", thread_id="resume-api-thread")
        session.add(run)
        session.commit()
        run_id = run.id

    with SqliteSaver.from_conn_string(str(tmp_path / "resume-api-checkpoints.sqlite")) as checkpointer:
        graph = compile_runtime_graph(session_factory, MockModelProvider(), checkpointer)
        list(
            run_event_stream(
                graph,
                {
                    "ticket_id": "ticket-needs-info",
                    "tenant_id": "tenant-northstar",
                    "description": "会议录制无法打开。",
                },
                "resume-api-thread",
            )
        )
        request = SimpleNamespace(
            app=SimpleNamespace(
                state=SimpleNamespace(workflow_graph=graph, session_factory=session_factory)
            )
        )
        with Session(engine) as session:
            response = resume_diagnosis(
                run_id,
                RunResumeInput(
                    action="information",
                    answers={
                        "applicant_member_id": "member-applicant",
                        "meeting_no": "846-210-375",
                    },
                ),
                request,
                tenant_id="tenant-northstar",
                actor_member_id=None,
                session=session,
            )
            assert response.media_type == "text/event-stream"
            assert session.get(AgentRun, run_id).status == "running"

        resource_type_frames = list(
            run_event_stream(
                graph,
                Command(
                    resume={
                        "applicant_member_id": "member-applicant",
                        "meeting_no": "846-210-375",
                    }
                ),
                "resume-api-thread",
            )
        )

        resource_interrupt = next(
            frame for frame in resource_type_frames if frame.startswith("event: interrupt")
        )
        assert '"requested_asset_type"' in resource_interrupt
        asset_frames = list(
            run_event_stream(
                graph,
                Command(resume={"requested_asset_type": "cloud_recording"}),
                "resume-api-thread",
            )
        )
        asset_interrupt = next(frame for frame in asset_frames if frame.startswith("event: interrupt"))
        assert '"recording_asset_id"' in asset_interrupt
        frames = list(
            run_event_stream(
                graph,
                Command(resume={"recording_asset_id": "asset-requestable-recording"}),
                "resume-api-thread",
            )
        )

    assert any('"interrupted": true' in frame for frame in frames)
    assert any('"kind": "recording_access_approval"' in frame for frame in frames)
    assert any('"diagnosis": "approval_required"' in frame for frame in frames)
    engine.dispose()


def test_agent_run_updates_ticket_waiting_state_and_recovery(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / 'run-ticket-status.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        seed_demo_data(session)
        run = AgentRun(ticket_id="ticket-needs-info", thread_id="status-thread")
        session.add(run)
        session.commit()
        run_id = run.id

    persist_run_status(session_factory, run_id, "ticket-needs-info", "waiting_for_input")
    with Session(engine) as session:
        assert session.get(AgentRun, run_id).status == "waiting_for_input"
        assert session.get(Ticket, "ticket-needs-info").status == "waiting_for_applicant"

    persist_run_status(session_factory, run_id, "ticket-needs-info", "ready_to_reply")
    with Session(engine) as session:
        assert session.get(AgentRun, run_id).status == "ready_to_reply"
        assert session.get(Ticket, "ticket-needs-info").status == "in_progress"
    engine.dispose()


def test_resume_is_tenant_scoped(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / 'resume-scope.sqlite'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_demo_data(session)
        session.add(AgentRun(ticket_id="ticket-needs-info", thread_id="scope-thread"))
        session.commit()
        run_id = session.query(AgentRun).one().id
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(workflow_graph=object())))

        try:
            resume_diagnosis(
                run_id,
                RunResumeInput(action="information", answers={"meeting_no": "846-210-375"}),
                request,
                tenant_id="tenant-lakeside",
                actor_member_id=None,
                session=session,
            )
        except HTTPException as error:
            assert error.status_code == 404
        else:
            raise AssertionError("cross-tenant run must not be resumable")
    engine.dispose()


def test_approval_resume_executes_idempotent_access_change_and_audits(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / 'resume-approval.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        seed_demo_data(session)
        run = AgentRun(ticket_id="ticket-request-access", thread_id="resume-approval-thread")
        session.add(run)
        session.commit()
        run_id = run.id

    with SqliteSaver.from_conn_string(str(tmp_path / "resume-approval-checkpoints.sqlite")) as checkpointer:
        graph = compile_runtime_graph(session_factory, MockModelProvider(), checkpointer)
        paused_events = list(
            run_event_stream(
                graph,
                {
                    "ticket_id": "ticket-request-access",
                    "tenant_id": "tenant-northstar",
                    "applicant_member_id": "member-applicant",
                    "recording_asset_id": "asset-requestable-recording",
                    "description": "我参加了会议，但无法打开录制。",
                },
                "resume-approval-thread",
            )
        )
        assert any('"kind": "recording_access_approval"' in frame for frame in paused_events)
        request = SimpleNamespace(
            app=SimpleNamespace(
                state=SimpleNamespace(workflow_graph=graph, session_factory=session_factory)
            )
        )
        with Session(engine) as session:
            response = resume_diagnosis(
                run_id,
                RunResumeInput(action="approval", decision="approved", note="业务负责人确认"),
                request,
                tenant_id="tenant-northstar",
                actor_member_id="member-creator",
                session=session,
            )
            assert response.media_type == "text/event-stream"
            asset = session.get(RecordingAsset, "asset-requestable-recording")
            approval = session.query(ApprovalRequest).filter_by(agent_run_id=run_id).one()
            assert asset is not None and "member-applicant" in asset.allowed_member_ids
            assert approval.status == "executed"

        resumed_events = list(
            run_event_stream(
                graph,
                Command(resume={"actor_member_id": "member-creator", "decision": "approved"}),
                "resume-approval-thread",
            )
        )
        assert any('"interrupted": false' in frame for frame in resumed_events)
    engine.dispose()




def test_authenticated_support_without_member_can_submit_information(tmp_path: Path) -> None:
    from app.services.auth import ROLE_SUPPORT
    from app.services.identity import Identity, acting_as

    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / 'resume-info-auth.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        seed_demo_data(session)
        run = AgentRun(ticket_id="ticket-needs-info", thread_id="resume-info-auth-thread")
        session.add(run)
        session.commit()
        run_id = run.id

    with SqliteSaver.from_conn_string(str(tmp_path / "resume-info-auth-checkpoints.sqlite")) as checkpointer:
        graph = compile_runtime_graph(session_factory, MockModelProvider(), checkpointer)
        list(
            run_event_stream(
                graph,
                {
                    "ticket_id": "ticket-needs-info",
                    "tenant_id": "tenant-northstar",
                    "description": "会议内容打不开。",
                },
                "resume-info-auth-thread",
            )
        )
        request = SimpleNamespace(
            app=SimpleNamespace(
                state=SimpleNamespace(workflow_graph=graph, session_factory=session_factory)
            )
        )
        support_identity = Identity(
            user_id="user-support",
            tenant_id="tenant-northstar",
            role=ROLE_SUPPORT,
            member_id=None,
            display_name="Li Wei",
            authenticated=True,
        )
        with acting_as(support_identity), Session(engine) as session:
            # Support can enter a display name; backend resolves it to the canonical member id.
            response = resume_diagnosis(
                run_id,
                RunResumeInput(
                    action="information",
                    answers={"applicant_member_id": "Kai Zhang", "meeting_no": "846-210-375"},
                ),
                request,
                tenant_id="tenant-northstar",
                actor_member_id=None,
                session=session,
            )
            assert response.media_type == "text/event-stream"
            assert session.get(AgentRun, run_id).status == "running"
            assert session.get(Ticket, "ticket-needs-info").applicant_member_id == "member-applicant"
            with pytest.raises(HTTPException) as invalid:
                resume_diagnosis(
                    run_id,
                    RunResumeInput(
                        action="information",
                        answers={"applicant_member_id": "不存在的用户"},
                    ),
                    request,
                    tenant_id="tenant-northstar",
                    actor_member_id=None,
                    session=session,
                )
            assert invalid.value.status_code == 422
            assert "申请人不存在" in str(invalid.value.detail)
    engine.dispose()


def test_resolve_member_reference_accepts_id_name_email_and_app_user() -> None:
    from app.db.base import Base
    from app.db.session import make_engine as make_engine_local
    from app.services.members import resolve_member_reference

    engine = make_engine_local("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_demo_data(session)
        for value in ("member-applicant", " member-applicant ", "Kai Zhang", "kai@northstar.example", "user-applicant"):
            member = resolve_member_reference(session, value)
            assert member is not None and member.id == "member-applicant", value
        outsider = resolve_member_reference(session, "Sam Lee")
        assert outsider is not None and outsider.id == "member-outsider"
        assert resolve_member_reference(session, "不存在") is None
    engine.dispose()

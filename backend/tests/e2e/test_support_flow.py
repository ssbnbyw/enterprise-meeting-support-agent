import json
from pathlib import Path
from types import SimpleNamespace

import app.models  # noqa: F401
from fastapi import HTTPException
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from sqlalchemy.orm import Session

from app.api.runs import resume_diagnosis, run_event_stream
from app.api.schemas.runs import RunResumeInput
from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.models import AgentRun, ApprovalRequest, AuditEvent, RecordingAsset
from app.providers.model_gateway import MockModelProvider
from app.services.demo_seed import seed_demo_data
from app.workflow.runtime import compile_runtime_graph


def test_end_to_end_info_request_then_authorized_access_grant(tmp_path: Path) -> None:
    engine, session_factory = _database(tmp_path, "normal-flow.sqlite")
    with session_factory() as session:
        run = AgentRun(ticket_id="ticket-needs-info", thread_id="e2e-info-thread")
        session.add(run)
        session.commit()
        run_id = run.id

    with SqliteSaver.from_conn_string(str(tmp_path / "e2e-info-checkpoints.sqlite")) as checkpointer:
        graph = compile_runtime_graph(session_factory, MockModelProvider(), checkpointer)
        events = list(
            run_event_stream(
                graph,
                {
                    "ticket_id": "ticket-needs-info",
                    "tenant_id": "tenant-northstar",
                    "description": "会议录制打不开。",
                },
                "e2e-info-thread",
            )
        )
        missing = _event_payload(events, "interrupt")
        assert missing["kind"] == "request_information"

        request = _request(graph, session_factory)
        with Session(engine) as session:
            try:
                resume_diagnosis(
                    run_id,
                    RunResumeInput(action="information", answers={"tenant_id": "tenant-lakeside"}),
                    request,
                    tenant_id="tenant-northstar",
                    actor_member_id=None,
                    session=session,
                )
            except HTTPException as error:
                assert error.status_code == 422
            else:
                raise AssertionError("answers outside the requested fields must be rejected")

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

        resource_events = list(
            run_event_stream(
                graph,
                Command(
                    resume={
                        "applicant_member_id": "member-applicant",
                        "meeting_no": "846-210-375",
                    }
                ),
                "e2e-info-thread",
            )
        )
        resource_interrupt = _event_payload(resource_events, "interrupt")
        assert resource_interrupt["missing_fields"] == ["requested_asset_type"]

        with Session(engine) as session:
            resume_diagnosis(
                run_id,
                RunResumeInput(action="information", answers={"requested_asset_type": "cloud_recording"}),
                request,
                tenant_id="tenant-northstar",
                actor_member_id=None,
                session=session,
            )
        asset_events = list(
            run_event_stream(
                graph,
                Command(resume={"requested_asset_type": "cloud_recording"}),
                "e2e-info-thread",
            )
        )
        assert _event_payload(asset_events, "interrupt")["missing_fields"] == ["recording_asset_id"]

        with Session(engine) as session:
            resume_diagnosis(
                run_id,
                RunResumeInput(action="information", answers={"recording_asset_id": "asset-requestable-recording"}),
                request,
                tenant_id="tenant-northstar",
                actor_member_id=None,
                session=session,
            )
        approval_events = list(
            run_event_stream(
                graph,
                Command(resume={"recording_asset_id": "asset-requestable-recording"}),
                "e2e-info-thread",
            )
        )
        approval_interrupt = _event_payload(approval_events, "interrupt")
        assert approval_interrupt["kind"] == "recording_access_approval"

        with Session(engine) as session:
            approve_response = resume_diagnosis(
                run_id,
                RunResumeInput(action="approval", decision="approved", note="确认授权"),
                request,
                tenant_id="tenant-northstar",
                actor_member_id="member-creator",
                session=session,
            )
            assert approve_response.media_type == "text/event-stream"
            asset = session.get(RecordingAsset, "asset-requestable-recording")
            approval = session.query(ApprovalRequest).filter_by(agent_run_id=run_id).one()
            assert asset is not None and "member-applicant" in asset.allowed_member_ids
            assert approval.status == "executed"
            assert session.query(AuditEvent).filter_by(action="recording_access_granted").count() == 1

        final_events = list(
            run_event_stream(
                graph,
                Command(resume={"actor_member_id": "member-creator", "decision": "approved"}),
                "e2e-info-thread",
            )
        )
        completed = _event_payload(final_events, "completed")
        assert completed["interrupted"] is False
        assert completed["next_action"] == "reply_with_access_granted"
    engine.dispose()


def test_end_to_end_cross_tenant_resume_is_rejected(tmp_path: Path) -> None:
    engine, session_factory = _database(tmp_path, "tenant-boundary.sqlite")
    with session_factory() as session:
        run = AgentRun(ticket_id="ticket-needs-info", thread_id="e2e-tenant-thread")
        session.add(run)
        session.commit()
        run_id = run.id

    request = _request(graph=None, session_factory=session_factory)
    with Session(engine) as session:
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
            raise AssertionError("cross-tenant agent run must be hidden")
    engine.dispose()


def test_model_exception_returns_sanitized_error_event(tmp_path: Path) -> None:
    engine, session_factory = _database(tmp_path, "provider-error.sqlite")

    class BrokenProvider(MockModelProvider):
        def generate_json(self, **_: str) -> dict:
            raise RuntimeError("sensitive provider response: do not expose")

    with SqliteSaver.from_conn_string(str(tmp_path / "provider-error-checkpoints.sqlite")) as checkpointer:
        graph = compile_runtime_graph(session_factory, BrokenProvider(), checkpointer)
        persisted_status: list[str] = []
        events = list(
            run_event_stream(
                graph,
                {
                    "ticket_id": "ticket-request-access",
                    "tenant_id": "tenant-northstar",
                    "description": "无法查看录制。",
                },
                "e2e-provider-error-thread",
                persisted_status.append,
            )
        )

    error = _event_payload(events, "error")
    assert error["code"] == "workflow_execution_failed" and error.get("trace_id")
    assert all("sensitive provider response" not in event for event in events)
    assert persisted_status == ["failed"]
    engine.dispose()


def _database(tmp_path: Path, filename: str):
    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / filename}")
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        seed_demo_data(session)
        session.commit()
    return engine, session_factory


def _request(graph, session_factory):
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(workflow_graph=graph, session_factory=session_factory)
        )
    )


def _event_payload(events: list[str], event_name: str) -> dict:
    event = next(frame for frame in events if frame.startswith(f"event: {event_name}"))
    return json.loads(event.split("data: ", 1)[1])

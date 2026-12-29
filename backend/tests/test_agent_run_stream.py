import json
from pathlib import Path

import app.models  # noqa: F401
from app.api.runs import run_event_stream
from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.providers.model_gateway import MockModelProvider
from app.services.demo_seed import seed_demo_data
from app.workflow.runtime import compile_runtime_graph


def test_runtime_streams_real_synthetic_ticket_and_information_interrupt(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / 'runtime.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        seed_demo_data(session)
        session.commit()

    from langgraph.checkpoint.sqlite import SqliteSaver

    with SqliteSaver.from_conn_string(str(tmp_path / "checkpoints.sqlite")) as checkpointer:
        graph = compile_runtime_graph(session_factory, MockModelProvider(), checkpointer)
        persisted_status: list[str] = []
        events = list(
            run_event_stream(
                graph,
                {
                    "ticket_id": "ticket-needs-info",
                    "tenant_id": "tenant-northstar",
                    "description": "无法查看会议录制，请协助处理。",
                },
                "stream-needs-info",
                persisted_status.append,
            )
        )

    assert any(item.startswith("event: step") for item in events)
    interrupt_event = next(item for item in events if item.startswith("event: interrupt"))
    payload = json.loads(interrupt_event.split("data: ", 1)[1])
    assert payload["kind"] == "request_information"
    assert "applicant_member_id" in payload["missing_fields"]
    completed_event = next(item for item in events if item.startswith("event: completed"))
    assert json.loads(completed_event.split("data: ", 1)[1])["interrupted"] is True
    assert persisted_status == ["waiting_for_input"]
    engine.dispose()


def test_sse_encoder_produces_valid_json_and_event_frame() -> None:
    from app.api.runs import encode_sse

    frame = encode_sse("step", {"node": "load_context", "status": "running"})
    assert frame.startswith("event: step\ndata: ")
    assert frame.endswith("\n\n")
    assert json.loads(frame.split("data: ", 1)[1]) == {
        "node": "load_context",
        "status": "running",
    }

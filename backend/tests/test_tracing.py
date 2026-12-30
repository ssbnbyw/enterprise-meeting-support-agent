from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.model_gateway import MockModelProvider


def test_request_trace_id_is_returned_and_persisted_in_message_meta(tmp_path: Path) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'trace.sqlite'}"
    application = create_app(
        db_url,
        model_provider=MockModelProvider(),
        checkpoint_db_path=str(tmp_path / "trace-checkpoints.sqlite"),
    )
    try:
        from app.db.base import Base
        from app.services.demo_seed import seed_demo_data

        Base.metadata.create_all(application.state.engine)
        with application.state.session_factory() as session:
            seed_demo_data(session)
            session.commit()
        with TestClient(application) as client:
            generated = client.get("/health")
            assert generated.status_code == 200
            trace_id = generated.headers.get("X-Request-Id")
            assert trace_id and len(trace_id) >= 8

            conversation = client.post(
                "/conversations?tenant_id=tenant-northstar",
                headers={"X-Request-Id": "trace-custom-0001"},
            )
            assert conversation.status_code == 201
            assert conversation.headers["X-Request-Id"] == "trace-custom-0001"
            response = client.post(
                f"/conversations/{conversation.json()['id']}/messages?tenant_id=tenant-northstar",
                headers={"X-Request-Id": "trace-custom-0002"},
                json={"content": "会议服务今天是不是故障了"},
            )
            assert response.status_code == 200
            assert response.headers["X-Request-Id"] == "trace-custom-0002"
            assistant = [m for m in response.json()["messages"] if m["role"] == "assistant"][-1]
            assert assistant["meta"]["trace_id"] == "trace-custom-0002"
            assert assistant["meta"]["answered"] is False
    finally:
        application.state.engine.dispose()


def test_trace_is_persisted_with_spans_and_queryable_with_audit_link(tmp_path: Path) -> None:
    from app.db.base import Base
    from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
    from app.retrieval.indexer import ingest_documents
    from app.services.demo_seed import seed_demo_data

    db_url = f"sqlite+pysqlite:///{tmp_path / 'trace-persist.sqlite'}"
    provider = MockModelProvider()
    application = create_app(
        db_url,
        model_provider=provider,
        checkpoint_db_path=str(tmp_path / "trace-persist-checkpoints.sqlite"),
    )
    try:
        Base.metadata.create_all(application.state.engine)
        with application.state.session_factory() as session:
            seed_demo_data(session)
            ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
            session.commit()
        with TestClient(application) as client:
            conversation = client.post("/conversations?tenant_id=tenant-northstar").json()
            cid = conversation["id"]
            answer = client.post(
                f"/conversations/{cid}/messages?tenant_id=tenant-northstar",
                headers={"X-Request-Id": "trace-answer-0001"},
                json={"content": "云录制怎么分享给同事 846-210-375"},
            )
            assert answer.status_code == 200
            assistant = [m for m in answer.json()["messages"] if m["role"] == "assistant"][-1]
            assert assistant["meta"]["trace_id"] == "trace-answer-0001"

            listed = client.get("/traces?tenant_id=tenant-northstar&path=/conversations/")
            assert listed.status_code == 200
            rows = listed.json()
            target = next(item for item in rows if item["trace_id"] == "trace-answer-0001")
            only_spans = client.get("/traces?tenant_id=tenant-northstar&with_spans=true")
            assert only_spans.status_code == 200
            assert any(item["trace_id"] == "trace-answer-0001" for item in only_spans.json())
            assert all(item["span_count"] > 0 for item in only_spans.json())
            by_id = client.get("/traces?tenant_id=tenant-northstar&q=trace-answer-0001")
            assert [item["trace_id"] for item in by_id.json()] == ["trace-answer-0001"]
            assert target["status_code"] == 200
            assert target["tenant_id"] == "tenant-northstar"
            assert target["span_count"] >= 5
            detail = client.get("/traces/trace-answer-0001?tenant_id=tenant-northstar")
            assert detail.status_code == 200
            span_names = {span["span"] for span in detail.json()["spans"]}
            assert {"assistant.scope_guard", "assistant.retrieval", "retrieval.embedding",
                    "retrieval.scoring", "conversation.answer", "conversation.persist"}.issubset(span_names)

            draft = client.post(f"/conversations/{cid}/draft?tenant_id=tenant-northstar").json()
            confirm = client.post(
                f"/conversations/{cid}/confirm?tenant_id=tenant-northstar",
                headers={"Idempotency-Key": "eval-trace-confirm-1", "X-Request-Id": "trace-confirm-0001"},
                json={"confirmation_token": draft["confirmation_token"]},
            )
            assert confirm.status_code == 201
            ticket_id = confirm.json()["ticket"]["id"]
            confirm_trace = client.get("/traces/trace-confirm-0001?tenant_id=tenant-northstar").json()
            assert "ticket.create" in {span["span"] for span in confirm_trace["spans"]}
            status_change = client.patch(
                f"/tickets/{ticket_id}/status?tenant_id=tenant-northstar",
                headers={"X-Request-Id": "trace-status-0001"},
                json={"status": "in_progress"},
            )
            assert status_change.status_code == 200
            status_trace = client.get("/traces/trace-status-0001?tenant_id=tenant-northstar")
            assert status_trace.status_code == 200
            assert "ticket.status_change" in {item["span"] for item in status_trace.json()["spans"]}
            audit = client.get(f"/tickets/{ticket_id}/audit?tenant_id=tenant-northstar").json()
            assert any(item.get("trace_id") == "trace-confirm-0001" for item in audit)
            events = client.get("/audit-events?tenant_id=tenant-northstar").json()
            assert any(item.get("trace_id") == "trace-confirm-0001" for item in events)

            tracking_token = confirm.json()["ticket"]["tracking_token"]
            public = client.get(f"/public/tickets/{tracking_token}", headers={"X-Request-Id": "trace-public-0001"})
            assert public.status_code == 200
            public_trace = client.get("/traces/trace-public-0001?tenant_id=tenant-northstar")
            assert public_trace.status_code == 200
            assert public_trace.json()["path"] == "/public/tickets/{tracking_token}"
            assert tracking_token not in str(public_trace.json())

            missing = client.get("/traces/not-a-real-trace?tenant_id=tenant-northstar")
            assert missing.status_code == 404
            cross = client.get("/traces/trace-answer-0001?tenant_id=tenant-lakeside")
            assert cross.status_code == 404
    finally:
        application.state.engine.dispose()


def test_trace_endpoints_require_support_or_admin_in_authenticated_mode(tmp_path: Path) -> None:
    from app.db.base import Base
    from app.services.auth import AuthSettings
    from app.services.demo_seed import seed_demo_data

    application = create_app(
        f"sqlite+pysqlite:///{tmp_path / 'trace-auth.sqlite'}",
        model_provider=MockModelProvider(),
        checkpoint_db_path=str(tmp_path / "trace-auth-checkpoints.sqlite"),
        auth_settings=AuthSettings(secret="test-secret", required=True, token_ttl_hours=1),
    )
    try:
        Base.metadata.create_all(application.state.engine)
        with application.state.session_factory() as session:
            seed_demo_data(session)
            session.commit()
        with TestClient(application) as client:
            def token(email: str) -> str:
                response = client.post("/auth/login", json={"email": email, "password": "Demo@1234"})
                assert response.status_code == 200, response.text
                return response.json()["access_token"]

            applicant = token("kai@northstar.example")
            support = token("support@northstar.example")
            outsider = token("sam@lakeside.example")
            assert client.get("/traces?tenant_id=tenant-northstar").status_code == 401
            assert client.get("/traces?tenant_id=tenant-northstar", headers={"Authorization": f"Bearer {applicant}"}).status_code == 403
            ok = client.get("/traces?tenant_id=tenant-northstar", headers={"Authorization": f"Bearer {support}"})
            assert ok.status_code == 200
            mismatch = client.get("/traces?tenant_id=tenant-northstar", headers={"Authorization": f"Bearer {outsider}"})
            assert mismatch.status_code == 403
            cross = client.get("/traces?tenant_id=tenant-lakeside", headers={"Authorization": f"Bearer {support}"})
            assert cross.status_code == 403
    finally:
        application.state.engine.dispose()


def test_diagnosis_and_resume_streams_persist_workflow_spans(tmp_path: Path) -> None:
    from app.db.base import Base
    from app.services.demo_seed import seed_demo_data

    application = create_app(
        f"sqlite+pysqlite:///{tmp_path / 'workflow-trace.sqlite'}",
        model_provider=MockModelProvider(),
        checkpoint_db_path=str(tmp_path / "workflow-trace-checkpoints.sqlite"),
    )
    try:
        Base.metadata.create_all(application.state.engine)
        with application.state.session_factory() as session:
            seed_demo_data(session)
            session.commit()
        with TestClient(application) as client:
            started = client.post(
                "/tickets/ticket-needs-info/diagnose?tenant_id=tenant-northstar",
                headers={"X-Request-Id": "trace-diagnose-0001"},
            )
            assert started.status_code == 200
            assert "event: interrupt" in started.text
            detail = client.get("/traces/trace-diagnose-0001?tenant_id=tenant-northstar")
            assert detail.status_code == 200, detail.text
            spans = {item["span"] for item in detail.json()["spans"]}
            assert {"workflow.stream", "workflow.load_context", "workflow.interrupt"}.issubset(spans)
            stream_span = next(item for item in detail.json()["spans"] if item["span"] == "workflow.stream")
            assert stream_span["interrupted"] is True and stream_span["interrupt_kind"] == "request_information"
            assert "applicant_member_id" in stream_span["missing_fields"]
            assert detail.json()["path"] == "/tickets/ticket-needs-info/diagnose"
            assert detail.json()["route"] == "/tickets/{ticket_id}/diagnose"
            run_id = started.headers.get("X-Agent-Run-Id")

            resumed = client.post(
                f"/agent-runs/{run_id}/resume?tenant_id=tenant-northstar",
                headers={"X-Request-Id": "trace-resume-0001", "Content-Type": "application/json"},
                json={"action": "information", "answers": {
                    "applicant_member_id": "member-applicant", "meeting_no": "846-210-375",
                }},
            )
            assert resumed.status_code == 200
            resumed_detail = client.get("/traces/trace-resume-0001?tenant_id=tenant-northstar")
            assert resumed_detail.status_code == 200, resumed_detail.text
            resumed_spans = {item["span"] for item in resumed_detail.json()["spans"]}
            assert {"workflow.stream", "workflow.request_missing_info", "workflow.load_context",
                    "workflow.interrupt"}.issubset(resumed_spans)
            assert resumed_detail.json()["route"] == "/agent-runs/{run_id}/resume"
    finally:
        application.state.engine.dispose()

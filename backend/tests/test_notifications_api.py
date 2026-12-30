from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.base import Base
from app.main import create_app
from app.models import Notification
from app.providers.model_gateway import MockModelProvider
from app.services import notifications as notification_service
from app.services.demo_seed import seed_demo_data


def _app(tmp_path: Path, name: str, *, auth_required: bool = False):
    from app.services.auth import AuthSettings
    from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
    from app.retrieval.indexer import ingest_documents

    provider = MockModelProvider()
    application = create_app(
        f"sqlite+pysqlite:///{tmp_path / name}.sqlite",
        model_provider=provider,
        checkpoint_db_path=str(tmp_path / f"{name}-checkpoints.sqlite"),
        auth_settings=AuthSettings(secret="test-secret", required=auth_required, token_ttl_hours=1),
        rate_limit_per_minute=0,
        login_rate_limit_per_minute=0,
    )
    Base.metadata.create_all(application.state.engine)
    with application.state.session_factory() as session:
        seed_demo_data(session)
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
        session.commit()
    return application


def _create_ticket(client: TestClient, headers: dict | None = None) -> dict:
    headers = headers or {}
    conversation = client.post("/conversations?tenant_id=tenant-northstar", headers=headers).json()
    cid = conversation["id"]
    message = client.post(
        f"/conversations/{cid}/messages?tenant_id=tenant-northstar",
        headers=headers,
        json={"content": "846-210-375 转写打不开"},
    )
    assert message.status_code == 200
    draft = client.post(f"/conversations/{cid}/draft?tenant_id=tenant-northstar", headers=headers)
    assert draft.status_code == 200
    confirm = client.post(
        f"/conversations/{cid}/confirm?tenant_id=tenant-northstar",
        headers={**headers, "Idempotency-Key": "notify-ticket-0001"},
        json={"confirmation_token": draft.json()["confirmation_token"]},
    )
    assert confirm.status_code == 201
    return confirm.json()["ticket"]


def test_ticket_lifecycle_enqueues_and_dispatches_notifications(tmp_path: Path) -> None:
    application = _app(tmp_path, "notify-flow")
    try:
        with TestClient(application) as client:
            ticket = _create_ticket(client)
            ticket_id = ticket["id"]
            listed = client.get(f"/notifications?tenant_id=tenant-northstar&ticket_id={ticket_id}")
            assert listed.status_code == 200
            items = listed.json()
            assert len(items) == 1
            created = items[0]
            assert created["event"] == "ticket_created"
            assert created["status"] == "pending"
            # Demo-mode anonymous submission has no email; channel still records it.
            assert created["recipient"] is None
            assert created["trace_id"]
            assert created["channel"] == "console"

            dispatched = client.post("/notifications/dispatch?tenant_id=tenant-northstar")
            assert dispatched.status_code == 200
            assert dispatched.json()["dispatched"] == 1
            assert dispatched.json()["sent"] == 1

            with application.state.session_factory() as session:
                record = session.get(Notification, created["id"])
                assert record is not None and record.status == "sent" and record.attempts == 1
                assert record.sent_at is not None

            # applicant supplements via public capability page -> support notification
            token = ticket["tracking_token"]
            public_reply = client.post(
                f"/public/tickets/{token}/replies",
                json={"body": "补充：会议号 846-210-375，已重新登录。"},
            )
            assert public_reply.status_code == 201

            # support replies and resolves -> applicant notification
            support_reply = client.post(
                f"/tickets/{ticket_id}/replies?tenant_id=tenant-northstar",
                json={"body": "已为你核查并处理完成。", "actor": "Li Wei", "new_status": "resolved"},
            )
            assert support_reply.status_code == 200
            # CSAT submitted -> support notification
            csat = client.post(f"/public/tickets/{token}/csat", json={"rating": 5, "comment": "处理很快"})
            assert csat.status_code == 201

            events = [item["event"] for item in client.get(
                f"/notifications?tenant_id=tenant-northstar&ticket_id={ticket_id}"
            ).json()]
            assert "applicant_replied" in events
            assert "ticket_replied" in events
            assert "csat_submitted" in events
            # Cross-tenant isolation: no notifications visible for another tenant.
            assert client.get(f"/notifications?tenant_id=tenant-lakeside&ticket_id={ticket_id}").json() == []
    finally:
        application.state.engine.dispose()


def test_webhook_failure_can_be_retried_and_tenant_scoped(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NOTIFY_CHANNEL", "webhook")
    application = _app(tmp_path, "notify-webhook")
    try:
        with TestClient(application) as client:
            ticket = _create_ticket(client)
            notification_id = client.get(
                f"/notifications?tenant_id=tenant-northstar&ticket_id={ticket['id']}"
            ).json()[0]["id"]

            def failing_sender(record):
                raise RuntimeError("gateway timeout")

            with application.state.session_factory() as session:
                result = notification_service.dispatch_pending_notifications(
                    session, tenant_id="tenant-northstar", sender=failing_sender
                )
                session.commit()
            assert result["failed"] == 1
            with TestClient(application) as client:
                failed = client.get(f"/notifications?tenant_id=tenant-northstar&status=failed").json()
                assert len(failed) == 1
                assert failed[0]["status"] == "failed" and "gateway timeout" in failed[0]["last_error"]

                # Wrong tenant cannot retry this notification.
                missing = client.post(
                    f"/notifications/{notification_id}/retry?tenant_id=tenant-lakeside"
                )
                assert missing.status_code == 404

                sent_records: list[str] = []
                monkeypatch.setattr(
                    notification_service, "_webhook_send",
                    lambda record: sent_records.append(record.id),
                )
                retried = client.post(f"/notifications/{notification_id}/retry?tenant_id=tenant-northstar")
                assert retried.status_code == 200
                payload = retried.json()
                assert payload["status"] == "sent" and payload["attempts"] == 2
                assert sent_records == [notification_id]
    finally:
        application.state.engine.dispose()


def test_notification_endpoints_rbac_with_authenticated_roles(tmp_path: Path) -> None:
    application = _app(tmp_path, "notify-auth", auth_required=True)
    try:
        with TestClient(application) as client:
            def headers(email: str) -> dict:
                response = client.post("/auth/login", json={"email": email, "password": "Demo@1234"})
                assert response.status_code == 200
                return {"Authorization": f"Bearer {response.json()['access_token']}"}

            applicant = headers("kai@northstar.example")
            support = headers("support@northstar.example")
            outsider = headers("sam@lakeside.example")
            assert client.get("/notifications?tenant_id=tenant-northstar").status_code == 401
            assert client.get("/notifications?tenant_id=tenant-northstar", headers=applicant).status_code == 403
            assert client.get("/notifications?tenant_id=tenant-northstar", headers=support).status_code == 200
            assert client.get("/notifications?tenant_id=tenant-lakeside", headers=support).status_code == 403
            assert client.get("/notifications?tenant_id=tenant-northstar", headers=outsider).status_code == 403
            assert client.post("/notifications/dispatch?tenant_id=tenant-northstar", headers=applicant).status_code == 403
            # Authenticated applicant gets email-resolved recipient.
            ticket = _create_ticket(client, headers=applicant)
            listed = client.get(
                f"/notifications?tenant_id=tenant-northstar&ticket_id={ticket['id']}", headers=support
            ).json()
            assert listed and listed[0]["recipient"] == "kai@northstar.example"
    finally:
        application.state.engine.dispose()

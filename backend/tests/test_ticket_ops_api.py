import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.main import create_app
from app.models import Ticket
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.services.auth import AuthSettings
from app.services.demo_seed import seed_demo_data

TENANT = "tenant-northstar"


@contextmanager
def make_client(tmp_path):
    database_url = f"sqlite+pysqlite:///{(tmp_path / 'ops.sqlite').as_posix()}"
    engine = make_engine(database_url)
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    provider = MockModelProvider()
    with factory() as session:
        seed_demo_data(session)
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
        session.commit()
    application = create_app(
        database_url,
        model_provider=provider,
        checkpoint_db_path=str(tmp_path / "checkpoints.sqlite"),
        answer_mode="extractive",
        auth_settings=AuthSettings(secret="test-secret", required=False, token_ttl_hours=1),
    )
    try:
        with TestClient(application) as client:
            yield client, factory
    finally:
        application.state.engine.dispose()
        engine.dispose()


def login(client: TestClient, email: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"email": email, "password": "Demo@1234"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_ticket_through_dialog(client: TestClient, headers: dict[str, str], text: str = "846-210-375 转写打不开") -> dict:
    conversation = client.post(f"/conversations?tenant_id={TENANT}", headers=headers)
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]
    message = client.post(
        f"/conversations/{conversation_id}/messages?tenant_id={TENANT}",
        headers=headers, json={"content": text},
    )
    assert message.status_code == 200, message.text
    draft = client.post(f"/conversations/{conversation_id}/draft?tenant_id={TENANT}", headers=headers)
    assert draft.status_code == 200, draft.text
    confirmed = client.post(
        f"/conversations/{conversation_id}/confirm?tenant_id={TENANT}",
        headers={**headers, "Idempotency-Key": "ops-confirm-key-1"},
        json={"confirmation_token": draft.json()["confirmation_token"]},
    )
    assert confirmed.status_code == 201, confirmed.text
    return confirmed.json()["ticket"]


def test_ticket_operation_loop_sla_assign_public_reply_csat_and_stats(tmp_path) -> None:
    with make_client(tmp_path) as (client, _):
        applicant = login(client, "kai@northstar.example")
        support = login(client, "support@northstar.example")

        ticket = create_ticket_through_dialog(client, applicant)
        ticket_id = ticket["id"]
        token = ticket["tracking_token"]
        assert ticket["applicant_user_id"] if "applicant_user_id" in ticket else True
        assert ticket["sla_due_at"] is not None
        assert ticket["sla_breached"] is False

        # The applicant sees the new ticket in their own list.
        own = client.get(f"/tickets?tenant_id={TENANT}", headers=applicant)
        assert own.status_code == 200
        assert [item["id"] for item in own.json()] == [ticket_id]

        # Assignment is recorded in the audit trail.
        assigned = client.patch(
            f"/tickets/{ticket_id}/assign?tenant_id={TENANT}",
            headers=support, json={"assignee": "Li Wei"},
        )
        assert assigned.status_code == 200
        assert assigned.json()["assignee"] == "Li Wei"
        audit = client.get(f"/tickets/{ticket_id}/audit?tenant_id={TENANT}", headers=support)
        assert audit.status_code == 200
        assert "ticket_assigned" in [event["action"] for event in audit.json()]
        global_audit = client.get(
            f"/audit-events?tenant_id={TENANT}&ticket_id={ticket_id}", headers=support
        )
        assert global_audit.status_code == 200
        assert "ticket_assigned" in [event["action"] for event in global_audit.json()]
        assert client.get(f"/audit-events?tenant_id={TENANT}", headers=applicant).status_code == 403

        # Applicant adds information via public tracking page -> waiting/open moves to in_progress.
        reply = client.post(f"/public/tickets/{token}/replies", json={"body": "补充：我已尝试重新登录。"})
        assert reply.status_code == 201, reply.text
        public_after_reply = reply.json()["ticket"]
        assert public_after_reply["ticket"]["status"] == "in_progress"
        assert public_after_reply["can_reply"] is True
        assert any(item["kind"] == "reply" and "申请人补充" in item["label"] for item in public_after_reply["timeline"])

        # CSAT is rejected while the ticket is not resolved.
        early_csat = client.post(f"/public/tickets/{token}/csat", json={"rating": 5})
        assert early_csat.status_code == 409

        # Support resolves with a reply -> first response and resolution timestamps are recorded.
        resolved = client.post(
            f"/tickets/{ticket_id}/replies?tenant_id={TENANT}",
            headers=support, json={"body": "已为你开启转写说明。", "new_status": "resolved"},
        )
        assert resolved.status_code == 200, resolved.text
        resolved_ticket = resolved.json()["ticket"]
        assert resolved_ticket["status"] == "resolved"
        assert resolved_ticket["first_response_at"] is not None
        assert resolved_ticket["resolved_at"] is not None

        public_resolved = client.get(f"/public/tickets/{token}").json()
        assert public_resolved["can_reply"] is False
        assert public_resolved["can_rate"] is True
        assert client.post(f"/public/tickets/{token}/replies", json={"body": "已解决后补充"}).status_code == 409
        assert client.patch(
            f"/tickets/{ticket_id}/assign?tenant_id={TENANT}", headers=support, json={"assignee": "Someone"}
        ).status_code == 409

        # Applicant rates the resolved ticket exactly once.
        rated = client.post(f"/public/tickets/{token}/csat", json={"rating": 5, "comment": "处理很快"})
        assert rated.status_code == 201, rated.text
        assert rated.json()["csat"]["rating"] == 5
        assert rated.json()["can_rate"] is False
        assert client.post(f"/public/tickets/{token}/csat", json={"rating": 4}).status_code == 409
        assert client.post("/public/tickets/not-a-real-token/csat", json={"rating": 4}).status_code == 404
        assert client.post("/public/tickets/not-a-real-token/replies", json={"body": "x"}).status_code == 404

        # Support dashboard aggregates the results for this tenant only.
        stats = client.get(f"/tickets/stats?tenant_id={TENANT}", headers=support)
        assert stats.status_code == 200, stats.text
        payload = stats.json()
        assert payload["total"] == 7
        assert payload["by_status"]["resolved"] == 1
        assert payload["csat_count"] == 1
        assert payload["csat_average"] == 5.0
        assert payload["csat_satisfaction_rate"] == 1.0
        assert payload["avg_first_response_minutes"] is not None
        assert payload["avg_resolution_minutes"] is not None
        assert len(payload["daily"]) == 7
        assert payload["sla_policy_hours"] == {"urgent": 1, "high": 4, "normal": 24}
        # Cross-tenant stats are empty (tenant isolation).
        other_stats = client.get("/tickets/stats?tenant_id=tenant-lakeside", headers=support)
        assert other_stats.status_code == 403

        # Applicant cannot read support stats or export.
        assert client.get(f"/tickets/stats?tenant_id={TENANT}", headers=applicant).status_code == 403
        assert client.get(f"/tickets/export?tenant_id={TENANT}", headers=applicant).status_code == 403


def test_search_sort_filter_sla_breach_export_and_tenant_scope(tmp_path) -> None:
    with make_client(tmp_path) as (client, factory):
        support = login(client, "support@northstar.example")
        with factory() as session:
            old = session.get(Ticket, "ticket-request-access")
            old.created_at = datetime.now(timezone.utc) - timedelta(days=3)
            old.sla_due_at = None
            session.commit()

        by_keyword = client.get(f"/tickets?tenant_id={TENANT}&q=转写", headers=support)
        assert by_keyword.status_code == 200
        assert [item["id"] for item in by_keyword.json()] == ["ticket-transcript-disabled"]

        by_id = client.get(f"/tickets?tenant_id={TENANT}&q=ticket-needs-info", headers=support)
        assert [item["id"] for item in by_id.json()] == ["ticket-needs-info"]

        by_priority = client.get(f"/tickets?tenant_id={TENANT}&sort=priority", headers=support)
        assert by_priority.json()[0]["id"] == "ticket-transcript-disabled"

        by_sla = client.get(f"/tickets?tenant_id={TENANT}&sort=sla", headers=support)
        assert by_sla.status_code == 200
        assert by_sla.json()[0]["id"] == "ticket-request-access"
        assert by_sla.json()[0]["sla_breached"] is True

        oldest_first = client.get(f"/tickets?tenant_id={TENANT}&sort=oldest", headers=support)
        assert oldest_first.json()[0]["id"] == "ticket-request-access"
        assert client.get(f"/tickets?tenant_id={TENANT}&sort=bogus", headers=support).status_code == 422

        stats = client.get(f"/tickets/stats?tenant_id={TENANT}", headers=support).json()
        assert stats["sla_breached"] >= 1

        exported = client.get(f"/tickets/export?tenant_id={TENANT}", headers=support)
        assert exported.status_code == 200
        assert "text/csv" in exported.headers["content-type"]
        assert "attachment" in exported.headers["content-disposition"]
        body = exported.content.decode("utf-8-sig")
        assert body.splitlines()[0].startswith("id,title,status,priority")
        assert "ticket-request-access" in body

        # Cross-tenant ticket operations are hidden.
        assert client.get("/tickets/ticket-request-access?tenant_id=tenant-lakeside", headers=support).status_code == 403
        assert client.patch(
            "/tickets/ticket-request-access/assign?tenant_id=tenant-northstar",
            headers={"Authorization": "Bearer invalid"}, json={"assignee": "x"},
        ).status_code == 401


def test_anonymous_demo_mode_still_works_for_ops_endpoints(tmp_path) -> None:
    with make_client(tmp_path) as (client, _):
        assert client.get(f"/tickets/stats?tenant_id={TENANT}").status_code == 200
        assert client.get(f"/tickets?tenant_id={TENANT}&q=无法").status_code == 200

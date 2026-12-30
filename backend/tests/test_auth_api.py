import time
from contextlib import contextmanager

from fastapi.testclient import TestClient

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.main import create_app
from app.models import AppUser, Ticket
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.services.auth import AuthSettings, create_access_token, hash_password
from app.services.demo_seed import seed_demo_data


@contextmanager
def make_client(tmp_path, *, required: bool = False):
    monkeypatch_env = {"CHECKPOINT_DB_PATH": str(tmp_path / "checkpoints.sqlite")}
    import os
    previous = {key: os.environ.get(key) for key in monkeypatch_env}
    os.environ.update(monkeypatch_env)
    database_url = f"sqlite+pysqlite:///{(tmp_path / 'auth.sqlite').as_posix()}"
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
        auth_settings=AuthSettings(secret="test-secret", required=required, token_ttl_hours=1),
    )
    try:
        with TestClient(application) as client:
            yield client, factory
    finally:
        application.state.engine.dispose()
        engine.dispose()
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def login(client: TestClient, email: str, password: str = "Demo@1234") -> str:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_login_and_me_and_bad_credentials(tmp_path) -> None:
    with make_client(tmp_path) as (client, _):
        ok = client.post("/auth/login", json={"email": "kai@northstar.example", "password": "Demo@1234"})
        assert ok.status_code == 200
        body = ok.json()
        assert body["token_type"] == "bearer"
        assert body["user"]["role"] == "applicant"
        assert body["user"]["tenant_id"] == "tenant-northstar"
        me = client.get("/auth/me", headers=auth(body["access_token"]))
        assert me.status_code == 200
        assert me.json()["email"] == "kai@northstar.example"

        assert client.post("/auth/login", json={"email": "kai@northstar.example", "password": "wrong"}).status_code == 401
        assert client.post("/auth/login", json={"email": "nobody@northstar.example", "password": "Demo@1234"}).status_code == 401
        assert client.post("/auth/login", json={"email": "not-an-email", "password": "x"}).status_code == 422
        assert client.get("/auth/me").status_code == 401


def test_invalid_and_expired_tokens_are_rejected(tmp_path) -> None:
    with make_client(tmp_path) as (client, factory):
        assert client.get("/tickets?tenant_id=tenant-northstar", headers=auth("garbage.token.value")).status_code == 401
        with factory() as session:
            user = session.get(AppUser, "user-applicant")
            expired_token, _ = create_access_token(user, secret="test-secret", ttl_hours=1, now=time.time() - 7200)
            wrong_secret_token, _ = create_access_token(user, secret="other-secret", ttl_hours=1)
        assert client.get("/auth/me", headers=auth(expired_token)).status_code == 401
        assert client.get("/auth/me", headers=auth(wrong_secret_token)).status_code == 401
        assert client.get("/auth/me", headers={"Authorization": "Basic abc"}).status_code == 401


def test_required_mode_blocks_anonymous_but_keeps_public_and_health(tmp_path) -> None:
    with make_client(tmp_path, required=True) as (client, _):
        assert client.get("/health").status_code == 200
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/knowledge/wiki/status").status_code == 401
        assert client.get("/tickets?tenant_id=tenant-northstar").status_code == 401
        assert client.post("/conversations?tenant_id=tenant-northstar").status_code == 401
        token = login(client, "support@northstar.example")
        tickets = client.get("/tickets?tenant_id=tenant-northstar", headers=auth(token))
        assert tickets.status_code == 200
        assert len(tickets.json()) == 6


def test_tenant_mismatch_is_rejected_for_authenticated_user(tmp_path) -> None:
    with make_client(tmp_path) as (client, _):
        token = login(client, "kai@northstar.example")
        mismatch = client.get("/tickets?tenant_id=tenant-lakeside", headers=auth(token))
        assert mismatch.status_code == 403
        assert mismatch.json()["detail"] == "tenant_mismatch"
        own = client.get("/tickets?tenant_id=tenant-northstar", headers=auth(token))
        assert own.status_code == 200


def test_role_permissions_for_support_knowledge_and_applicant(tmp_path) -> None:
    with make_client(tmp_path) as (client, _):
        applicant = login(client, "kai@northstar.example")
        support = login(client, "support@northstar.example")
        kb_admin = login(client, "kb@northstar.example")

        # Applicant cannot call support-side endpoints or read knowledge admin endpoints.
        assert client.post(
            "/tickets/ticket-request-access/replies?tenant_id=tenant-northstar",
            headers=auth(applicant), json={"body": "越权"},
        ).status_code == 403
        assert client.get("/tickets/ticket-request-access/context?tenant_id=tenant-northstar",
                          headers=auth(applicant)).status_code == 403
        assert client.get("/knowledge-gaps?tenant_id=tenant-northstar", headers=auth(applicant)).status_code == 403
        assert client.get("/knowledge/documents", headers=auth(applicant)).status_code == 403
        assert client.get("/evaluations/dataset", headers=auth(applicant)).status_code == 403

        # Support can handle tickets and gaps, but cannot manage knowledge or run evaluations.
        assert client.get("/tickets?tenant_id=tenant-northstar", headers=auth(support)).status_code == 200
        assert client.get("/knowledge-gaps?tenant_id=tenant-northstar", headers=auth(support)).status_code == 200
        assert client.post(
            "/knowledge/documents/import", headers=auth(support),
            json={"format": "markdown", "id": "doc-x", "title": "t", "source_url": "https://x.example", "source_version": "v1", "content": "# 标题\n正文"},
        ).status_code == 403
        assert client.post("/evaluations/run?tenant_id=tenant-northstar", headers=auth(support)).status_code == 403

        # Knowledge admin can read/import knowledge and list eval runs, but not reply to tickets.
        assert client.get("/knowledge/documents", headers=auth(kb_admin)).status_code == 200
        assert client.get("/evaluations/runs", headers=auth(kb_admin)).status_code == 200
        assert client.get("/knowledge/wiki/status", headers=auth(kb_admin)).status_code == 200
        assert client.post(
            "/tickets/ticket-request-access/replies?tenant_id=tenant-northstar",
            headers=auth(kb_admin), json={"body": "越权"},
        ).status_code == 403


def test_applicant_only_sees_own_tickets_and_conversations(tmp_path) -> None:
    with make_client(tmp_path) as (client, factory):
        with factory() as session:
            other = AppUser(
                id="user-applicant-2", tenant_id="tenant-northstar", email="other@northstar.example",
                display_name="Other Applicant", role="applicant",
                password_hash=hash_password("Demo@1234"), member_id=None, is_active=True,
            )
            session.add(other)
            session.add(Ticket(
                id="ticket-own-applicant", tenant_id="tenant-northstar",
                applicant_member_id="member-applicant", applicant_user_id="user-applicant",
                title="申请人自己的工单", description="自己的问题",
            ))
            session.commit()

        applicant = login(client, "kai@northstar.example")
        other_applicant = login(client, "other@northstar.example")

        own_list = client.get("/tickets?tenant_id=tenant-northstar", headers=auth(applicant))
        assert own_list.status_code == 200
        assert [item["id"] for item in own_list.json()] == ["ticket-own-applicant"]
        assert client.get("/tickets/ticket-own-applicant?tenant_id=tenant-northstar",
                          headers=auth(applicant)).status_code == 200
        assert client.get("/tickets/ticket-request-access?tenant_id=tenant-northstar",
                          headers=auth(applicant)).status_code == 404

        other_list = client.get("/tickets?tenant_id=tenant-northstar", headers=auth(other_applicant))
        assert other_list.json() == []
        assert client.get("/tickets/ticket-own-applicant?tenant_id=tenant-northstar",
                          headers=auth(other_applicant)).status_code == 404

        created = client.post("/conversations?tenant_id=tenant-northstar", headers=auth(applicant))
        assert created.status_code == 201
        conversation_id = created.json()["id"]
        assert client.get(
            f"/conversations/{conversation_id}?tenant_id=tenant-northstar", headers=auth(applicant)
        ).status_code == 200
        assert client.get(
            f"/conversations/{conversation_id}?tenant_id=tenant-northstar", headers=auth(other_applicant)
        ).status_code == 404
        # Support can still read any tenant conversation for context.
        support = login(client, "support@northstar.example")
        assert client.get(
            f"/conversations/{conversation_id}?tenant_id=tenant-northstar", headers=auth(support)
        ).status_code == 200


def test_approval_actor_comes_from_token_when_authenticated(tmp_path) -> None:
    with make_client(tmp_path) as (client, _):
        support = login(client, "support@northstar.example")
        applicant = login(client, "kai@northstar.example")
        created = client.post(
            "/tickets/ticket-request-access/access-requests?tenant_id=tenant-northstar",
            headers={**auth(support), "Idempotency-Key": "auth-approval-1"},
            json={"recording_asset_id": "asset-requestable-recording"},
        )
        assert created.status_code == 201, created.text
        approval_id = created.json()["id"]

        # Applicant token has no bound member and cannot approve; forged header is ignored.
        forbidden = client.patch(
            f"/approvals/{approval_id}/decision?tenant_id=tenant-northstar",
            headers={**auth(applicant), "X-Demo-Actor-Id": "member-creator"},
            json={"decision": "approved"},
        )
        assert forbidden.status_code == 403
        # Support token is authenticated but has no member binding -> 403, not eligible via header.
        assert client.patch(
            f"/approvals/{approval_id}/decision?tenant_id=tenant-northstar",
            headers={**auth(support), "X-Demo-Actor-Id": "member-creator"},
            json={"decision": "approved"},
        ).status_code == 403
        # Applicant cannot create access requests at all.
        assert client.post(
            "/tickets/ticket-request-access/access-requests?tenant_id=tenant-northstar",
            headers={**auth(applicant), "Idempotency-Key": "auth-approval-2"},
            json={"recording_asset_id": "asset-requestable-recording"},
        ).status_code == 403


def test_demo_mode_without_token_stays_backwards_compatible(tmp_path) -> None:
    with make_client(tmp_path) as (client, _):
        tickets = client.get("/tickets?tenant_id=tenant-northstar")
        assert tickets.status_code == 200
        assert len(tickets.json()) == 6

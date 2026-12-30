from pathlib import Path

from fastapi.testclient import TestClient

from app.db.base import Base
from app.main import create_app
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.services.auth import AuthSettings
from app.services.demo_seed import seed_demo_data


def _make_app(tmp_path: Path, name: str, *, auth_required: bool = False):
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


def test_conversation_history_lists_summaries_and_enforces_ownership(tmp_path: Path) -> None:
    application = _make_app(tmp_path, "history", auth_required=True)
    try:
        with TestClient(application) as client:
            def login(email: str) -> dict:
                response = client.post("/auth/login", json={"email": email, "password": "Demo@1234"})
                assert response.status_code == 200
                return {"Authorization": f"Bearer {response.json()['access_token']}"}

            applicant = login("kai@northstar.example")
            support = login("support@northstar.example")
            outsider = login("sam@lakeside.example")

            first = client.post("/conversations?tenant_id=tenant-northstar", headers=applicant).json()
            client.post(
                f"/conversations/{first['id']}/messages?tenant_id=tenant-northstar",
                headers=applicant, json={"content": "846-210-375 转写打不开"},
            )
            support_conv = client.post("/conversations?tenant_id=tenant-northstar", headers=support).json()
            client.post(
                f"/conversations/{support_conv['id']}/messages?tenant_id=tenant-northstar",
                headers=support, json={"content": "云录制怎么分享给同事"},
            )

            mine = client.get("/conversations?tenant_id=tenant-northstar", headers=applicant)
            assert mine.status_code == 200
            rows = mine.json()
            assert [row["id"] for row in rows] == [first["id"]]
            assert rows[0]["title"] == "846-210-375 转写打不开"
            assert rows[0]["message_count"] == 2
            assert rows[0]["preview"]

            all_rows = client.get("/conversations?tenant_id=tenant-northstar", headers=support).json()
            assert {row["id"] for row in all_rows} == {first["id"], support_conv["id"]}

            denied = client.get("/conversations?tenant_id=tenant-northstar", headers=outsider)
            assert denied.status_code == 403
            assert client.get("/conversations?tenant_id=tenant-northstar").status_code == 401
    finally:
        application.state.engine.dispose()


def test_knowledge_search_debug_and_chunks_with_role_guard(tmp_path: Path) -> None:
    application = _make_app(tmp_path, "ksearch", auth_required=True)
    try:
        with TestClient(application) as client:
            def login(email: str) -> dict:
                response = client.post("/auth/login", json={"email": email, "password": "Demo@1234"})
                assert response.status_code == 200
                return {"Authorization": f"Bearer {response.json()['access_token']}"}

            kb_admin = login("kb@northstar.example")
            applicant = login("kai@northstar.example")
            request_body = {"query": "同企业成员如何申请访问会议录制权限", "limit": 3}
            assert client.post("/knowledge/search", json=request_body, headers=applicant).status_code == 403
            response = client.post("/knowledge/search", json=request_body, headers=kb_admin)
            assert response.status_code == 200
            payload = response.json()
            assert payload["count"] == 3
            top = payload["results"][0]
            assert top["document_id"] == "same-company-access-request"
            assert top["section"] and top["source_version"]
            assert set(["score", "lexical_score", "semantic_score", "coverage", "meta_coverage"]).issubset(top)
            assert "preview" in top

            search_new_topic = client.post(
                "/knowledge/search", json={"query": "会议密码与加密方式", "limit": 3}, headers=kb_admin
            ).json()
            assert search_new_topic["results"][0]["document_id"] == "meeting-password-and-encryption"

            chunks = client.get("/knowledge/documents/recording-sharing-options/chunks", headers=kb_admin)
            assert chunks.status_code == 200
            items = chunks.json()
            assert len(items) >= 2
            assert all(item["document_id"] == "recording-sharing-options" for item in items)
            assert any(item["section"] for item in items)
            assert client.get("/knowledge/documents/missing-doc/chunks", headers=kb_admin).status_code == 404
    finally:
        application.state.engine.dispose()

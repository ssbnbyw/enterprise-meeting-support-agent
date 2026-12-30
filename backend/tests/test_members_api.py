from pathlib import Path

from fastapi.testclient import TestClient

from app.db.base import Base
from app.main import create_app
from app.providers.model_gateway import MockModelProvider
from app.services.auth import AuthSettings
from app.services.demo_seed import seed_demo_data


def test_members_endpoint_lists_tenant_members_for_support_only(tmp_path: Path) -> None:
    application = create_app(
        f"sqlite+pysqlite:///{tmp_path / 'members.sqlite'}",
        model_provider=MockModelProvider(),
        checkpoint_db_path=str(tmp_path / "members-checkpoints.sqlite"),
        auth_settings=AuthSettings(secret="test-secret", required=True, token_ttl_hours=1),
        rate_limit_per_minute=0,
        login_rate_limit_per_minute=0,
    )
    try:
        Base.metadata.create_all(application.state.engine)
        with application.state.session_factory() as session:
            seed_demo_data(session)
            session.commit()
        with TestClient(application) as client:
            def login(email: str) -> dict:
                response = client.post("/auth/login", json={"email": email, "password": "Demo@1234"})
                assert response.status_code == 200
                return {"Authorization": f"Bearer {response.json()['access_token']}"}

            support = login("support@northstar.example")
            applicant = login("kai@northstar.example")
            listed = client.get("/members?tenant_id=tenant-northstar", headers=support)
            assert listed.status_code == 200
            members = listed.json()
            assert {item["id"] for item in members} == {
                "member-creator", "member-host", "member-admin", "member-applicant",
            }
            assert all("password" not in str(item).lower() for item in members)
            assert client.get("/members?tenant_id=tenant-northstar", headers=applicant).status_code == 403
            assert client.get("/members?tenant_id=tenant-northstar").status_code == 401
    finally:
        application.state.engine.dispose()

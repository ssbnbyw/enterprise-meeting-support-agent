from fastapi.testclient import TestClient
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.main import create_app
from app.models import Ticket
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.services.demo_seed import seed_demo_data


def test_user_chat_confirm_cancel_and_support_handoff(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CHECKPOINT_DB_PATH", str(tmp_path / "checkpoints.sqlite"))
    engine = make_engine(f"sqlite+pysqlite:///{tmp_path / 'self-service.sqlite'}")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    provider = MockModelProvider()
    with factory() as session:
        seed_demo_data(session)
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
        session.commit()
    application = create_app(f"sqlite+pysqlite:///{tmp_path / 'self-service.sqlite'}")
    application.state.model_provider = provider
    application.state.session_factory = factory
    with TestClient(application) as client:
        created = client.post("/conversations?tenant_id=tenant-northstar").json()
        conversation_id = created["id"]
        stream = client.post(f"/conversations/{conversation_id}/messages/stream?tenant_id=tenant-northstar",
            json={"content": "846-210-375 转写打不开"})
        assert stream.status_code == 200 and "event: completed" in stream.text
        draft = client.post(f"/conversations/{conversation_id}/draft?tenant_id=tenant-northstar").json()
        confirmed = client.post(f"/conversations/{conversation_id}/confirm?tenant_id=tenant-northstar",
            headers={"Idempotency-Key": "self-service-confirm-1"},
            json={"confirmation_token": draft["confirmation_token"]})
        assert confirmed.status_code == 201
        ticket_id = confirmed.json()["ticket"]["id"]
        repeated = client.post(f"/conversations/{conversation_id}/confirm?tenant_id=tenant-northstar",
            headers={"Idempotency-Key": "self-service-confirm-1"},
            json={"confirmation_token": draft["confirmation_token"]})
        assert repeated.json()["ticket"]["id"] == ticket_id
        context = client.get(f"/tickets/{ticket_id}/context?tenant_id=tenant-northstar")
        assert context.status_code == 200 and context.json()["messages"]

        cancelled = client.post("/conversations?tenant_id=tenant-northstar").json()
        client.post(f"/conversations/{cancelled['id']}/messages/stream?tenant_id=tenant-northstar",
                    json={"content": "录制打不开"})
        client.post(f"/conversations/{cancelled['id']}/draft?tenant_id=tenant-northstar")
        assert client.delete(f"/conversations/{cancelled['id']}/draft?tenant_id=tenant-northstar").status_code == 204
        with factory() as session:
            assert session.scalar(select(func.count()).select_from(Ticket).where(
                Ticket.conversation_id == cancelled["id"])) == 0
        assert client.post(f"/conversations/{cancelled['id']}/messages/stream?tenant_id=tenant-northstar",
                           json={"content": "x" * 12001}).status_code == 422
        assert client.get(f"/tickets/{ticket_id}/context?tenant_id=tenant-lakeside").status_code == 404
    engine.dispose()

from fastapi.testclient import TestClient

from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.main import create_app
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.services.demo_seed import seed_demo_data


def test_streamed_answer_is_returned_and_closed_loop_tracking_and_reply_work(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CHECKPOINT_DB_PATH", str(tmp_path / "checkpoints.sqlite"))
    database_url = f"sqlite+pysqlite:///{(tmp_path / 'loop.sqlite').as_posix()}"
    engine = make_engine(database_url)
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    provider = MockModelProvider()
    with factory() as session:
        seed_demo_data(session)
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
        session.commit()
    application = create_app(database_url, model_provider=provider,
                             checkpoint_db_path=str(tmp_path / "checkpoints.sqlite"))
    try:
        with TestClient(application) as client:
            conversation = client.post("/conversations?tenant_id=tenant-northstar").json()
            conversation_id = conversation["id"]
            stream = client.post(
                f"/conversations/{conversation_id}/messages/stream?tenant_id=tenant-northstar",
                json={"content": "846-210-375 转写打不开"},
            )
            assert stream.status_code == 200
            assert "event: message" in stream.text
            assert '"role": "assistant"' in stream.text or '"role":"assistant"' in stream.text
            assert '"section"' in stream.text

            draft = client.post(f"/conversations/{conversation_id}/draft?tenant_id=tenant-northstar").json()
            assert draft["draft"]["meeting_no"] == "846-210-375"
            assert draft["draft"]["category"] == "转写可用性"
            confirmed = client.post(
                f"/conversations/{conversation_id}/confirm?tenant_id=tenant-northstar",
                headers={"Idempotency-Key": "loop-confirm-1"},
                json={"confirmation_token": draft["confirmation_token"]},
            )
            assert confirmed.status_code == 201
            ticket = confirmed.json()["ticket"]
            ticket_id = ticket["id"]
            token = ticket["tracking_token"]
            assert token and len(token) >= 20

            public = client.get(f"/public/tickets/{token}")
            assert public.status_code == 200
            payload = public.json()
            assert payload["ticket"]["status"] == "open"
            assert payload["ticket"]["id"] == ticket_id
            assert "tenant_id" not in payload["ticket"]
            assert "internal_note" not in payload["ticket"]
            assert payload["timeline"][0]["kind"] == "created"
            assert client.get("/public/tickets/definitely-not-a-token").status_code == 404

            first_reply = client.post(
                f"/tickets/{ticket_id}/replies?tenant_id=tenant-northstar",
                json={"body": "已收到，正在核查转写记录。", "actor": "support-li", "new_status": "in_progress"},
            )
            assert first_reply.status_code == 200
            second_reply = client.post(
                f"/tickets/{ticket_id}/replies?tenant_id=tenant-northstar",
                json={"body": "该会议未开启转写，已说明后续开启方式。", "actor": "support-li", "new_status": "resolved"},
            )
            assert second_reply.status_code == 200
            assert second_reply.json()["ticket"]["status"] == "resolved"

            after = client.get(f"/public/tickets/{token}").json()
            assert after["ticket"]["status"] == "resolved"
            assert after["ticket"]["status_label"] == "已解决"
            assert [item["body"] for item in after["replies"]] == [
                "已收到，正在核查转写记录。", "该会议未开启转写，已说明后续开启方式。",
            ]
            kinds = [item["kind"] for item in after["timeline"]]
            assert kinds.count("status") == 2 and kinds.count("reply") == 2

            assert client.post(
                f"/tickets/{ticket_id}/replies?tenant_id=tenant-lakeside",
                json={"body": "越权回复"},
            ).status_code == 404
            assert client.get(f"/tickets/{ticket_id}/context?tenant_id=tenant-lakeside").status_code == 404
    finally:
        application.state.engine.dispose()
        engine.dispose()

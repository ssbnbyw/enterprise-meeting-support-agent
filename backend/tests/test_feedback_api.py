import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.api.feedback import FeedbackInput, add_feedback, list_gaps
from app.api.conversations import create_conversation
from app.db.base import Base
from app.db.session import make_engine
from app.services.demo_seed import seed_demo_data


def test_unresolved_feedback_is_tenant_scoped_deduplicated_and_listed() -> None:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_demo_data(session)
        conversation = create_conversation(session, tenant_id="tenant-northstar")
        add_feedback(conversation["id"], FeedbackInput(helpful=False, note="检索没有解决"),
                     session, tenant_id="tenant-northstar")
        assert list_gaps(session, tenant_id="tenant-northstar")[0]["note"] == "检索没有解决"
        assert list_gaps(session, tenant_id="tenant-lakeside") == []
        with pytest.raises(HTTPException) as duplicate:
            add_feedback(conversation["id"], FeedbackInput(helpful=False), session,
                         tenant_id="tenant-northstar")
        assert duplicate.value.status_code == 409
        with pytest.raises(HTTPException) as scope:
            add_feedback(conversation["id"], FeedbackInput(helpful=False), session,
                         tenant_id="tenant-lakeside")
        assert scope.value.status_code == 404
    engine.dispose()

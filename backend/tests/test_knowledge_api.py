from sqlalchemy.orm import Session
from types import SimpleNamespace
import pytest
from fastapi import HTTPException

import app.models  # noqa: F401
from app.api.knowledge import DocumentImport, import_document, list_documents, set_document_active
from app.db.base import Base
from app.db.session import make_engine
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents


def test_knowledge_document_list_reports_source_version_and_chunk_count() -> None:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, MockModelProvider())
        items = list_documents(session)
        assert len(items) == len(PUBLIC_RULE_SUMMARIES) == 64
        assert all(item["source_url"] and item["source_version"] for item in items)
        assert all(item["chunk_count"] > 0 for item in items)
        assert sum(1 for item in items if item["is_active"]) == 62
        assert list_documents(session, active=False)
        assert {item["id"] for item in list_documents(session, active=False)} == {
            "recording-share-permission-legacy", "trial-storage-policy-2025"
        }
    engine.dispose()


def test_json_and_markdown_knowledge_import_and_invalid_markdown() -> None:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model_provider=MockModelProvider())))
    with Session(engine) as session:
        base = {"source_url": "local://policy", "source_version": "v1"}
        imported_json = import_document(DocumentImport(format="json", id="doc-json", title="JSON policy",
            content="Rule body.", **base), request, session)
        repeated_json = import_document(DocumentImport(format="json", id="doc-json", title="JSON policy",
            content="Rule body.", **base), request, session)
        imported_md = import_document(DocumentImport(format="markdown", id="doc-md", title="ignored",
            content="# Markdown policy\n\nBody text.", **base), request, session)
        assert imported_json["chunk_count"] == 1
        assert repeated_json["chunk_count"] == 1
        assert imported_md["title"] == "Markdown policy"
        with pytest.raises(HTTPException) as error:
            import_document(DocumentImport(format="markdown", id="broken", title="broken",
                content="no heading", **base), request, session)
        assert error.value.status_code == 422
        assert set_document_active("doc-json", False, session)["is_active"] is False
        assert [item["id"] for item in list_documents(session, active=True)] == ["doc-md"]
    engine.dispose()

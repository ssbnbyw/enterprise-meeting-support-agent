from collections.abc import Sequence

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - import models so SQLAlchemy registers all tables.
from app.db.base import Base
from app.db.session import make_engine
from app.models import KnowledgeChunk, KnowledgeDocument
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.retrieval.search import retrieve


class RuleEmbedding:
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            normalized = text.lower()
            if "转写" in normalized or "逐字稿" in normalized:
                vectors.append([0.0, 1.0, 0.0])
            elif "主持人" in normalized or "创建者" in normalized:
                vectors.append([0.0, 0.0, 1.0])
            else:
                vectors.append([1.0, 0.0, 0.0])
        return vectors


def make_test_session() -> Session:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_public_rule_corpus_is_ingested_idempotently_with_citations() -> None:
    with make_test_session() as session:
        provider = RuleEmbedding()
        first_count = ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
        second_count = ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)

        stored_chunks = session.scalar(select(func.count()).select_from(KnowledgeChunk))
        stored_documents = session.scalar(select(func.count()).select_from(KnowledgeDocument))
        assert first_count == second_count == stored_chunks
        assert stored_documents == len(PUBLIC_RULE_SUMMARIES)

        results = retrieve(
            session,
            query="同企业成员如何申请访问会议录制权限",
            embedding_provider=provider,
            limit=3,
        )
        assert results
        assert results[0].citation.document_id == "same-company-access-request"
        assert results[0].citation.source_url.startswith("https://meeting.tencent.com/")
        assert results[0].citation.source_version == "2026.12"
        assert results[0].citation.section


def test_retrieval_returns_transcript_rule_for_transcript_question() -> None:
    with make_test_session() as session:
        provider = RuleEmbedding()
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)

        results = retrieve(
            session,
            query="为什么会议没有逐字稿转写内容",
            embedding_provider=provider,
            limit=2,
        )

        assert results[0].citation.document_id == "transcript-availability"
        assert "转写" in results[0].text


def test_changed_document_replaces_old_chunks() -> None:
    from app.retrieval.corpus import RuleDocument

    with make_test_session() as session:
        provider = RuleEmbedding()
        original = RuleDocument(
            id="mutable-rule",
            title="旧规则",
            source_url="https://example.invalid/rule",
            body="旧版本说明。",
        )
        updated = RuleDocument(
            id="mutable-rule",
            title="新规则",
            source_url="https://example.invalid/rule",
            body="新版本说明。\n\n新的第二段。",
        )
        ingest_documents(session, [original], provider, source_version="v1")
        count = ingest_documents(session, [updated], provider, source_version="v2")

        document = session.get(KnowledgeDocument, "mutable-rule")
        chunks = session.scalars(
            select(KnowledgeChunk).where(KnowledgeChunk.document_id == "mutable-rule")
        ).all()
        assert document is not None and document.title == "新规则"
        assert document.source_version == "v2"
        assert count == len(chunks) == 2
        assert chunks[0].text == "新版本说明。"


def test_embedding_provider_count_mismatch_fails_before_success() -> None:
    class BrokenEmbedding:
        def embed(self, texts: Sequence[str]) -> list[list[float]]:
            return []

    with make_test_session() as session:
        with pytest.raises(ValueError, match="unexpected vector count"):
            ingest_documents(session, PUBLIC_RULE_SUMMARIES[:1], BrokenEmbedding())

import hashlib
import re
from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, KnowledgeDocument
from app.retrieval.corpus import RuleDocument, SOURCE_VERSION
from app.retrieval.embeddings import EmbeddingProvider


def split_document(body: str) -> list[str]:
    return [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]


def ingest_documents(
    session: Session,
    documents: Sequence[RuleDocument],
    embedding_provider: EmbeddingProvider,
    *,
    source_version: str = SOURCE_VERSION,
) -> int:
    indexed_chunks = 0
    for document in documents:
        content_hash = hashlib.sha256(
            f"{document.title}\n{document.body}\n{document.source_url}\n{source_version}".encode()
        ).hexdigest()
        existing = session.get(KnowledgeDocument, document.id)
        if existing is not None and existing.content_hash == content_hash:
            indexed_chunks += session.scalar(
                select(func.count())
                .select_from(KnowledgeChunk)
                .where(KnowledgeChunk.document_id == document.id)
            ) or 0
            continue

        if existing is None:
            existing = KnowledgeDocument(
                id=document.id,
                title=document.title,
                source_url=document.source_url,
                source_version=source_version,
                body=document.body,
                content_hash=content_hash,
                is_active=True,
            )
            session.add(existing)
        else:
            existing.title = document.title
            existing.source_url = document.source_url
            existing.source_version = source_version
            existing.body = document.body
            existing.content_hash = content_hash
            existing.is_active = True
            session.execute(
                delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
            )

        chunks = split_document(document.body)
        vectors = embedding_provider.embed(chunks)
        if len(vectors) != len(chunks):
            raise ValueError("embedding provider returned an unexpected vector count")
        for chunk_index, (chunk_text, vector) in enumerate(zip(chunks, vectors, strict=True)):
            session.add(
                KnowledgeChunk(
                    document_id=document.id,
                    chunk_index=chunk_index,
                    text=chunk_text,
                    embedding=[float(value) for value in vector],
                    chunk_metadata={"source_url": document.source_url, "source_version": source_version},
                )
            )
            indexed_chunks += 1
    session.flush()
    return indexed_chunks


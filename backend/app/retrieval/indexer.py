import hashlib
import re
from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, KnowledgeDocument
from app.retrieval.corpus import RuleDocument, SOURCE_VERSION
from app.retrieval.embeddings import EmbeddingProvider

_HEADING = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)


def split_sections(body: str) -> list[tuple[str, str]]:
    """Split a document into (heading, text) chunks.

    Documents containing ``##`` headings are chunked by section so citations can
    point at a specific section. Plain imports without headings fall back to
    blank-line paragraph splitting.
    """
    matches = list(_HEADING.finditer(body))
    if not matches:
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
        return [("正文", paragraph) for paragraph in paragraphs]
    sections: list[tuple[str, str]] = []
    preamble = body[: matches[0].start()].strip()
    if preamble:
        sections.append(("概述", preamble))
    for index, match in enumerate(matches):
        heading = match.group(1).strip()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        text = body[start:end].strip()
        if text:
            sections.append((heading, text))
    return sections


def split_document(body: str) -> list[str]:
    return [text for _, text in split_sections(body)]


def ingest_documents(
    session: Session,
    documents: Sequence[RuleDocument],
    embedding_provider: EmbeddingProvider,
    *,
    source_version: str = SOURCE_VERSION,
) -> int:
    indexed_chunks = 0
    for document in documents:
        document_version = document.source_version or source_version
        fingerprint = "\n".join(
            [
                document.title,
                document.body,
                document.source_url,
                document_version,
                document.doc_type,
                document.status,
                document.effective_from or "",
                document.effective_to or "",
                ",".join(document.tags),
                ",".join(document.aliases),
                ",".join(document.related),
            ]
        )
        content_hash = hashlib.sha256(fingerprint.encode()).hexdigest()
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
                source_version=document_version,
                body=document.body,
                content_hash=content_hash,
                is_active=document.status == "active",
            )
            session.add(existing)
        else:
            existing.title = document.title
            existing.source_url = document.source_url
            existing.source_version = document_version
            existing.body = document.body
            existing.content_hash = content_hash
            existing.is_active = document.status == "active"
            session.execute(
                delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
            )

        sections = split_sections(document.body)
        chunks = [text for _, text in sections]
        vectors = embedding_provider.embed(chunks)
        if len(vectors) != len(chunks):
            raise ValueError("embedding provider returned an unexpected vector count")
        for chunk_index, ((heading, chunk_text), vector) in enumerate(
            zip(sections, vectors, strict=True)
        ):
            session.add(
                KnowledgeChunk(
                    document_id=document.id,
                    chunk_index=chunk_index,
                    text=chunk_text,
                    embedding=[float(value) for value in vector],
                    chunk_metadata={
                        "source_url": document.source_url,
                        "source_version": document_version,
                        "section": heading,
                        "doc_type": document.doc_type,
                        "status": document.status,
                        "effective_from": document.effective_from,
                        "effective_to": document.effective_to,
                        "tags": list(document.tags),
                        "aliases": list(document.aliases),
                        "related": list(document.related),
                    },
                )
            )
            indexed_chunks += 1
    session.flush()
    return indexed_chunks

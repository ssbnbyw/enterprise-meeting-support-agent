from datetime import date

from typing import Annotated

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.models import KnowledgeChunk, KnowledgeDocument
from app.retrieval.corpus import RuleDocument
from app.retrieval.indexer import ingest_documents
from app.retrieval.search import retrieve
from app.retrieval.wiki import wiki_status
from app.services.auth import ROLE_ADMIN, ROLE_KNOWLEDGE_ADMIN, ROLE_SUPPORT
from app.services.identity import require_knowledge_admin, require_roles

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
SessionDependency = Annotated[Session, Depends(get_session)]


class DocumentImport(BaseModel):
    format: Literal["json", "markdown"]
    id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=240)
    source_url: str = Field(min_length=1, max_length=1000)
    source_version: str = Field(min_length=1, max_length=32)
    content: str = Field(min_length=1, max_length=100000)


@router.get("/wiki/status")
def get_wiki_status() -> dict:
    """LLM-Wiki style status: page counts, raw sources, links and lint findings."""
    require_roles(ROLE_KNOWLEDGE_ADMIN, ROLE_SUPPORT, ROLE_ADMIN)
    return wiki_status()


@router.get("/documents")
def list_documents(session: SessionDependency,
                   active: bool | None = None) -> list[dict]:
    require_roles(ROLE_KNOWLEDGE_ADMIN, ROLE_SUPPORT, ROLE_ADMIN)
    statement = select(KnowledgeDocument, func.count(KnowledgeChunk.id)).outerjoin(
        KnowledgeChunk, KnowledgeChunk.document_id == KnowledgeDocument.id
    ).group_by(KnowledgeDocument.id).order_by(KnowledgeDocument.title)
    if active is not None:
        statement = statement.where(KnowledgeDocument.is_active.is_(active))
    return [{"id": document.id, "title": document.title, "source_url": document.source_url,
             "source_version": document.source_version, "is_active": document.is_active,
             "chunk_count": count, "updated_at": document.created_at}
            for document, count in session.execute(statement)]


@router.post("/documents/import", status_code=201)
def import_document(payload: DocumentImport, request: Request,
                    session: SessionDependency) -> dict:
    require_knowledge_admin()
    content = payload.content
    if payload.format == "markdown":
        heading = re.search(r"^#\s+(.+)$", content, flags=re.MULTILINE)
        if not heading or not content.strip():
            raise HTTPException(status_code=422, detail="Markdown 须包含一级标题")
        title = heading.group(1).strip()
    else:
        title = payload.title
    provider = getattr(request.app.state, "model_provider", None)
    if provider is None:
        raise HTTPException(status_code=503, detail="embedding provider unavailable")
    count = ingest_documents(session, [RuleDocument(payload.id, title, payload.source_url, content)],
                             provider, source_version=payload.source_version)
    return {"id": payload.id, "title": title, "source_version": payload.source_version,
            "chunk_count": count}


class KnowledgeSearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, ge=1, le=20)
    as_of: date | None = None


@router.post("/search")
def search_knowledge(payload: KnowledgeSearchInput, request: Request,
                     session: SessionDependency) -> dict:
    """Retrieval debug endpoint: show chunk scores, metadata and effective filtering."""
    require_roles(ROLE_KNOWLEDGE_ADMIN, ROLE_SUPPORT, ROLE_ADMIN)
    provider = getattr(request.app.state, "model_provider", None)
    if provider is None:
        raise HTTPException(status_code=503, detail="embedding provider unavailable")
    results = retrieve(
        session, query=payload.query, embedding_provider=provider,
        limit=payload.limit, as_of=payload.as_of,
    )
    return {
        "query": payload.query,
        "as_of": (payload.as_of or date.today()).isoformat(),
        "count": len(results),
        "results": [
            {
                "document_id": item.citation.document_id,
                "title": item.citation.title,
                "section": item.citation.section,
                "source_url": item.citation.source_url,
                "source_version": item.citation.source_version,
                "chunk_index": item.citation.chunk_index,
                "doc_type": item.citation.doc_type,
                "score": item.score,
                "lexical_score": item.lexical_score,
                "semantic_score": item.semantic_score,
                "coverage": item.coverage,
                "meta_coverage": item.meta_coverage,
                "preview": item.text[:300],
            }
            for item in results
        ],
    }


@router.get("/documents/{document_id}/chunks")
def list_document_chunks(document_id: str, session: SessionDependency) -> list[dict]:
    require_roles(ROLE_KNOWLEDGE_ADMIN, ROLE_SUPPORT, ROLE_ADMIN)
    document = session.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="knowledge document not found")
    chunks = session.scalars(
        select(KnowledgeChunk).where(KnowledgeChunk.document_id == document_id)
        .order_by(KnowledgeChunk.chunk_index)
    ).all()
    return [
        {
            "document_id": document.id,
            "chunk_index": chunk.chunk_index,
            "section": (chunk.chunk_metadata or {}).get("section", ""),
            "text": chunk.text,
            "metadata": chunk.chunk_metadata or {},
        }
        for chunk in chunks
    ]


@router.patch("/documents/{document_id}/active")
def set_document_active(document_id: str, active: bool, session: SessionDependency) -> dict:
    require_knowledge_admin()
    document = session.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="knowledge document not found")
    document.is_active = active
    session.flush()
    return {"id": document.id, "is_active": document.is_active}

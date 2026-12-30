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

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
SessionDependency = Annotated[Session, Depends(get_session)]


class DocumentImport(BaseModel):
    format: Literal["json", "markdown"]
    id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=240)
    source_url: str = Field(min_length=1, max_length=1000)
    source_version: str = Field(min_length=1, max_length=32)
    content: str = Field(min_length=1, max_length=100000)


@router.get("/documents")
def list_documents(session: SessionDependency,
                   active: bool | None = None) -> list[dict]:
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


@router.patch("/documents/{document_id}/active")
def set_document_active(document_id: str, active: bool, session: SessionDependency) -> dict:
    document = session.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="knowledge document not found")
    document.is_active = active
    session.flush()
    return {"id": document.id, "is_active": document.is_active}

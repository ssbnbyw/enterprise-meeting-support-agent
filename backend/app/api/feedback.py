from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.models import Conversation, ConversationMessage, KnowledgeFeedback
from app.services.auth import ROLE_ADMIN, ROLE_APPLICANT, ROLE_KNOWLEDGE_ADMIN, ROLE_SUPPORT
from app.services.identity import get_current_identity, require_roles

router = APIRouter(prefix="/knowledge-gaps", tags=["knowledge-feedback"])
SessionDependency = Annotated[Session, Depends(get_session)]


class FeedbackInput(BaseModel):
    helpful: bool
    note: str | None = Field(default=None, max_length=2000)


class GapUpdate(BaseModel):
    addressed: bool = True
    addressed_note: str | None = Field(default=None, max_length=2000)


def _serialize_gap(feedback: KnowledgeFeedback, conversation: Conversation, session: Session) -> dict:
    messages = session.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
    ).all()
    return {
        "id": feedback.id,
        "conversation_id": feedback.conversation_id,
        "note": feedback.note,
        "addressed": feedback.addressed,
        "addressed_note": feedback.addressed_note,
        "addressed_at": feedback.addressed_at,
        "created_at": feedback.created_at,
        "messages": [message.content for message in messages],
    }


@router.post("/{conversation_id}", status_code=201)
def add_feedback(conversation_id: str, payload: FeedbackInput, session: SessionDependency,
                 tenant_id: Annotated[str, Query(min_length=1)]) -> dict:
    conversation = session.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.tenant_id == tenant_id))
    if conversation is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    identity = get_current_identity()
    if identity.authenticated and identity.role == ROLE_APPLICANT and conversation.created_by_user_id != identity.user_id:
        raise HTTPException(status_code=404, detail="conversation not found")
    if session.scalar(select(KnowledgeFeedback).where(KnowledgeFeedback.conversation_id == conversation_id)):
        raise HTTPException(status_code=409, detail="feedback already recorded")
    record = KnowledgeFeedback(tenant_id=tenant_id, conversation_id=conversation_id,
                               helpful=payload.helpful, note=payload.note)
    session.add(record)
    session.flush()
    return {"id": record.id, "conversation_id": record.conversation_id, "helpful": record.helpful}


@router.get("")
def list_gaps(session: SessionDependency, tenant_id: Annotated[str, Query(min_length=1)]) -> list[dict]:
    require_roles(ROLE_SUPPORT, ROLE_KNOWLEDGE_ADMIN, ROLE_ADMIN)
    rows = session.execute(select(KnowledgeFeedback, Conversation).join(
        Conversation, Conversation.id == KnowledgeFeedback.conversation_id
    ).where(KnowledgeFeedback.tenant_id == tenant_id, KnowledgeFeedback.helpful.is_(False))
        .order_by(KnowledgeFeedback.created_at.desc())).all()
    return [_serialize_gap(feedback, conversation, session) for feedback, conversation in rows]


@router.patch("/{feedback_id}")
def update_gap(feedback_id: str, payload: GapUpdate, session: SessionDependency,
               tenant_id: Annotated[str, Query(min_length=1)]) -> dict:
    """Mark a knowledge gap as addressed (e.g. after updating a wiki page)."""
    require_roles(ROLE_SUPPORT, ROLE_KNOWLEDGE_ADMIN, ROLE_ADMIN)
    record = session.scalar(
        select(KnowledgeFeedback).where(
            KnowledgeFeedback.id == feedback_id,
            KnowledgeFeedback.tenant_id == tenant_id,
            KnowledgeFeedback.helpful.is_(False),
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="knowledge gap not found")
    record.addressed = payload.addressed
    record.addressed_note = payload.addressed_note
    record.addressed_at = datetime.now(timezone.utc) if payload.addressed else None
    session.flush()
    conversation = session.get(Conversation, record.conversation_id)
    return _serialize_gap(record, conversation, session)

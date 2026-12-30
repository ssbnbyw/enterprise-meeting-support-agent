from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.models import Conversation, ConversationMessage, KnowledgeFeedback

router = APIRouter(prefix="/knowledge-gaps", tags=["knowledge-feedback"])
SessionDependency = Annotated[Session, Depends(get_session)]


class FeedbackInput(BaseModel):
    helpful: bool
    note: str | None = Field(default=None, max_length=2000)


@router.post("/{conversation_id}", status_code=201)
def add_feedback(conversation_id: str, payload: FeedbackInput, session: SessionDependency,
                 tenant_id: Annotated[str, Query(min_length=1)]) -> dict:
    conversation = session.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.tenant_id == tenant_id))
    if conversation is None:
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
    rows = session.execute(select(KnowledgeFeedback, Conversation).join(
        Conversation, Conversation.id == KnowledgeFeedback.conversation_id
    ).where(KnowledgeFeedback.tenant_id == tenant_id, KnowledgeFeedback.helpful.is_(False))
        .order_by(KnowledgeFeedback.created_at.desc())).all()
    return [{"conversation_id": feedback.conversation_id, "note": feedback.note,
             "created_at": feedback.created_at, "messages": [message.content for message in
             session.scalars(select(ConversationMessage).where(
                 ConversationMessage.conversation_id == conversation.id).order_by(ConversationMessage.created_at))]}
            for feedback, conversation in rows]

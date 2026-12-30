from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.tenant import new_id


class KnowledgeFeedback(Base):
    __tablename__ = "knowledge_feedback"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), unique=True, index=True)
    helpful: Mapped[bool] = mapped_column(nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    addressed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    addressed_note: Mapped[str | None] = mapped_column(Text)
    addressed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.tenant import new_id


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    applicant_member_id: Mapped[str | None] = mapped_column(ForeignKey("members.id"))
    meeting_id: Mapped[str | None] = mapped_column(ForeignKey("meetings.id"))
    recording_asset_id: Mapped[str | None] = mapped_column(ForeignKey("recording_assets.id"))
    conversation_id: Mapped[str | None] = mapped_column(String(36), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="其他", nullable=False)
    internal_note: Mapped[str | None] = mapped_column(Text)
    reply_draft: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    priority: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )


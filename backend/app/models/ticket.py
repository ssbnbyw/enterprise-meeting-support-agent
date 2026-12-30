import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.meeting import Meeting
from app.models.tenant import new_id

SLA_HOURS_BY_PRIORITY: dict[str, int] = {"urgent": 1, "high": 4, "normal": 24}


def compute_sla_due(priority: str, created_at: datetime) -> datetime:
    created = created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=timezone.utc)
    return created + timedelta(hours=SLA_HOURS_BY_PRIORITY.get(priority, 24))


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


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
    tracking_token: Mapped[str | None] = mapped_column(
        String(64), unique=True, index=True, default=lambda: secrets.token_urlsafe(18)
    )
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    priority: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    applicant_user_id: Mapped[str | None] = mapped_column(ForeignKey("app_users.id"))
    assignee: Mapped[str | None] = mapped_column(String(120))
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    csat_rating: Mapped[int | None] = mapped_column(Integer)
    csat_comment: Mapped[str | None] = mapped_column(Text)
    csat_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    meeting: Mapped[Meeting | None] = relationship("Meeting", lazy="joined")

    @property
    def meeting_no(self) -> str | None:
        return self.meeting.meeting_no if self.meeting is not None else None

    @property
    def meeting_subject(self) -> str | None:
        return self.meeting.subject if self.meeting is not None else None

    @property
    def effective_sla_due(self) -> datetime:
        if self.sla_due_at is not None:
            return _as_utc(self.sla_due_at)
        return compute_sla_due(self.priority, self.created_at)

    @property
    def sla_breached(self) -> bool:
        due = self.effective_sla_due
        if self.status == "resolved":
            return bool(self.resolved_at is not None and _as_utc(self.resolved_at) > due)
        return datetime.now(timezone.utc) > due


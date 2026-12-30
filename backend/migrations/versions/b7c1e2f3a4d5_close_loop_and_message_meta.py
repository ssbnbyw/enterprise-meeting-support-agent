"""close the loop: ticket tracking, replies, feedback handling, message metadata

Revision ID: b7c1e2f3a4d5
Revises: 54de1f834a9b
"""
from typing import Sequence, Union
import secrets

from alembic import op
import sqlalchemy as sa

revision: str = "b7c1e2f3a4d5"
down_revision: Union[str, None] = "54de1f834a9b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("conversation_messages", sa.Column("metadata", sa.JSON(), nullable=True))
    op.add_column("tickets", sa.Column("tracking_token", sa.String(length=64), nullable=True))
    op.create_index("ix_tickets_tracking_token", "tickets", ["tracking_token"], unique=True)

    bind = op.get_bind()
    ticket_ids = [row[0] for row in bind.execute(sa.text("SELECT id FROM tickets")).fetchall()]
    for ticket_id in ticket_ids:
        bind.execute(
            sa.text("UPDATE tickets SET tracking_token = :token WHERE id = :ticket_id"),
            {"token": secrets.token_urlsafe(18), "ticket_id": ticket_id},
        )

    op.create_table(
        "ticket_replies",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("ticket_id", sa.String(length=36), sa.ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_role", sa.String(length=16), nullable=False, server_default="support"),
        sa.Column("author_name", sa.String(length=120), nullable=False, server_default="support-agent"),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ticket_replies_ticket_id", "ticket_replies", ["ticket_id"])

    op.add_column(
        "knowledge_feedback",
        sa.Column("addressed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("knowledge_feedback", sa.Column("addressed_note", sa.Text(), nullable=True))
    op.add_column("knowledge_feedback", sa.Column("addressed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("knowledge_feedback", "addressed_at")
    op.drop_column("knowledge_feedback", "addressed_note")
    op.drop_column("knowledge_feedback", "addressed")
    op.drop_index("ix_ticket_replies_ticket_id", table_name="ticket_replies")
    op.drop_table("ticket_replies")
    op.drop_index("ix_tickets_tracking_token", table_name="tickets")
    op.drop_column("tickets", "tracking_token")
    op.drop_column("conversation_messages", "metadata")

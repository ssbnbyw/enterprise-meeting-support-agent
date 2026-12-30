"""v4 persisted traces, notification outbox and audit trace_id

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trace_records",
        sa.Column("trace_id", sa.String(length=64), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), nullable=True),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("path", sa.String(length=300), nullable=False),
        sa.Column("route", sa.String(length=300), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("spans", sa.JSON(), nullable=False),
        sa.Column("errors", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_trace_records_tenant_id", "trace_records", ["tenant_id"])
    op.create_index("ix_trace_records_user_id", "trace_records", ["user_id"])
    op.create_index("ix_trace_records_path", "trace_records", ["path"])
    op.create_index("ix_trace_records_status_code", "trace_records", ["status_code"])
    op.create_index("ix_trace_records_created_at", "trace_records", ["created_at"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("ticket_id", sa.String(length=36), sa.ForeignKey("tickets.id"), nullable=True),
        sa.Column("event", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False, server_default="console"),
        sa.Column("recipient", sa.String(length=254), nullable=True),
        sa.Column("subject", sa.String(length=240), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_notifications_tenant_id", "notifications", ["tenant_id"])
    op.create_index("ix_notifications_ticket_id", "notifications", ["ticket_id"])
    op.create_index("ix_notifications_status", "notifications", ["status"])
    op.create_index("ix_notifications_trace_id", "notifications", ["trace_id"])
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"])

    with op.batch_alter_table("audit_events") as batch:
        batch.add_column(sa.Column("trace_id", sa.String(length=64), nullable=True))
    op.create_index("ix_audit_events_trace_id", "audit_events", ["trace_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_events_trace_id", table_name="audit_events")
    with op.batch_alter_table("audit_events") as batch:
        batch.drop_column("trace_id")
    for index_name in ("ix_notifications_created_at", "ix_notifications_trace_id", "ix_notifications_status",
                       "ix_notifications_ticket_id", "ix_notifications_tenant_id"):
        op.drop_index(index_name, table_name="notifications")
    op.drop_table("notifications")
    for index_name in ("ix_trace_records_created_at", "ix_trace_records_status_code",
                       "ix_trace_records_path", "ix_trace_records_user_id", "ix_trace_records_tenant_id"):
        op.drop_index(index_name, table_name="trace_records")
    op.drop_table("trace_records")

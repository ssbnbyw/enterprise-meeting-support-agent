"""auth users and ticket operations fields

Revision ID: d4e5f6a7b8c9
Revises: b7c1e2f3a4d5
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "b7c1e2f3a4d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "app_users",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False, server_default="applicant"),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("member_id", sa.String(length=36), sa.ForeignKey("members.id"), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_app_users_tenant_id", "app_users", ["tenant_id"])
    op.create_index("ix_app_users_email", "app_users", ["email"], unique=True)

    with op.batch_alter_table("conversations") as batch:
        batch.add_column(sa.Column("created_by_user_id", sa.String(length=36), nullable=True))
    op.create_index("ix_conversations_created_by_user_id", "conversations", ["created_by_user_id"])

    with op.batch_alter_table("tickets") as batch:
        batch.add_column(sa.Column("applicant_user_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("assignee", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("first_response_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("csat_rating", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("csat_comment", sa.Text(), nullable=True))
        batch.add_column(sa.Column("csat_submitted_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_foreign_key(
            "fk_tickets_applicant_user_id_app_users", "app_users", ["applicant_user_id"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("tickets") as batch:
        batch.drop_constraint("fk_tickets_applicant_user_id_app_users", type_="foreignkey")
        for column in (
            "csat_submitted_at", "csat_comment", "csat_rating", "first_response_at",
            "resolved_at", "sla_due_at", "assignee", "applicant_user_id",
        ):
            batch.drop_column(column)
    op.drop_index("ix_conversations_created_by_user_id", table_name="conversations")
    with op.batch_alter_table("conversations") as batch:
        batch.drop_column("created_by_user_id")
    op.drop_index("ix_app_users_email", table_name="app_users")
    op.drop_index("ix_app_users_tenant_id", table_name="app_users")
    op.drop_table("app_users")

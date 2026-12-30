"""persist evaluation labels and revisions

Revision ID: 54de1f834a9b
Revises: 2a64ef913b07
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "54de1f834a9b"
down_revision: Union[str, None] = "2a64ef913b07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table("evaluation_labels", sa.Column("case_id", sa.String(120), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False), sa.Column("payload", sa.JSON(), nullable=False))
    op.create_table("evaluation_label_revisions", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(120), nullable=False), sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("previous_payload", sa.JSON(), nullable=True), sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_evaluation_label_revisions_case_id", "evaluation_label_revisions", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_evaluation_label_revisions_case_id", table_name="evaluation_label_revisions")
    op.drop_table("evaluation_label_revisions")
    op.drop_table("evaluation_labels")

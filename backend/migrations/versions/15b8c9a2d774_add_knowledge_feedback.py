"""add knowledge feedback

Revision ID: 15b8c9a2d774
Revises: 8c7f1e6a4b20
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "15b8c9a2d774"
down_revision: Union[str, None] = "8c7f1e6a4b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table("knowledge_feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id"), nullable=False),
        sa.Column("helpful", sa.Boolean(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("conversation_id"))
    op.create_index("ix_knowledge_feedback_tenant_id", "knowledge_feedback", ["tenant_id"])
    op.create_index("ix_knowledge_feedback_conversation_id", "knowledge_feedback", ["conversation_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_knowledge_feedback_conversation_id", table_name="knowledge_feedback")
    op.drop_index("ix_knowledge_feedback_tenant_id", table_name="knowledge_feedback")
    op.drop_table("knowledge_feedback")

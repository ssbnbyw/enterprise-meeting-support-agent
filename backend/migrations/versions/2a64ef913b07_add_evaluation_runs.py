"""persist evaluation runs

Revision ID: 2a64ef913b07
Revises: 15b8c9a2d774
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "2a64ef913b07"
down_revision: Union[str, None] = "15b8c9a2d774"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table("evaluation_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("dataset_version", sa.String(64), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))


def downgrade() -> None:
    op.drop_table("evaluation_runs")

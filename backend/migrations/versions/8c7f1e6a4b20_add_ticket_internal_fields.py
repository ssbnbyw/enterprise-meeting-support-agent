"""add internal ticket fields

Revision ID: 8c7f1e6a4b20
Revises: ff25e811c2ab
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "8c7f1e6a4b20"
down_revision: Union[str, None] = "ff25e811c2ab"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("internal_note", sa.Text(), nullable=True))
    op.add_column("tickets", sa.Column("reply_draft", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("tickets", "reply_draft")
    op.drop_column("tickets", "internal_note")

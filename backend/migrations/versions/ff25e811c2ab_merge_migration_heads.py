"""merge knowledge and approval migration branches

Revision ID: ff25e811c2ab
Revises: 7b5ed055fa0e, d29a3f718c40
Create Date: 2026-12-30
"""
from typing import Sequence, Union

revision: str = "ff25e811c2ab"
down_revision: Union[str, Sequence[str], None] = ("7b5ed055fa0e", "d29a3f718c40")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

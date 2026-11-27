
"""add investigation started_at

Revision ID: 62a0c89bf901
Revises: 19bbb948ed9c
Create Date: 2026-11-20 19:00:00.848410
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "62a0c89bf901"
down_revision: Union[str, Sequence[str], None] = "19bbb948ed9c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "investigations",
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("investigations", "started_at")

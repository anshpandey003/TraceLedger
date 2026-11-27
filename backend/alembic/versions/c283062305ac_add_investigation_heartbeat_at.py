
"""add investigation heartbeat_at

Revision ID: c283062305ac
Revises: 62a0c89bf901
Create Date: 2026-11-20 19:18:14.998882

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c283062305ac"
down_revision: Union[str, Sequence[str], None] = "62a0c89bf901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "investigations",
        sa.Column(
            "heartbeat_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("investigations", "heartbeat_at")

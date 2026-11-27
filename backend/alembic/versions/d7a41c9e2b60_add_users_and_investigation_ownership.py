
"""create users and add investigation ownership

Revision ID: d7a41c9e2b60
Revises: c283062305ac
Create Date: 2026-11-24
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7a41c9e2b60"
down_revision: Union[str, Sequence[str], None] = "c283062305ac"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_users_email",
        "users",
        ["email"],
        unique=True,
    )

    op.add_column(
        "investigations",
        sa.Column("user_id", sa.UUID(), nullable=True),
    )

    op.create_foreign_key(
        "fk_investigations_user_id_users",
        "investigations",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.create_index(
        "ix_investigations_user_id",
        "investigations",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_investigations_user_id",
        table_name="investigations",
    )

    op.drop_constraint(
        "fk_investigations_user_id_users",
        "investigations",
        type_="foreignkey",
    )

    op.drop_column("investigations", "user_id")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")

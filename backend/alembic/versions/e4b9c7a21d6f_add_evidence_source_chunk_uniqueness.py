
"""Add uniqueness constraint for admitted evidence source chunks."""

from alembic import op


# Revision identifiers, used by Alembic.
revision = "e4b9c7a21d6f"
down_revision = "bf73deb13bc0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_evidence_claim_source_chunk",
        "evidence",
        ["claim_id", "source_chunk_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_evidence_claim_source_chunk",
        "evidence",
        type_="unique",
    )

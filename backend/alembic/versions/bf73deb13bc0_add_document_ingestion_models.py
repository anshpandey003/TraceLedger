
"""add document ingestion models

Revision ID: bf73deb13bc0
Revises: d7a41c9e2b60
Create Date: 2026-11-24 16:32:04.806343

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import VECTOR


# revision identifiers, used by Alembic.
revision: str = 'bf73deb13bc0'
down_revision: Union[str, Sequence[str], None] = 'd7a41c9e2b60'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    op.create_table(
        'documents',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_documents_user_id'),
        'documents',
        ['user_id'],
        unique=False,
    )

    op.create_table(
        'document_versions',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('document_id', sa.UUID(), nullable=False),
        sa.Column('version_number', sa.Integer(), nullable=False),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('content_type', sa.String(length=255), nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('storage_key', sa.String(length=1024), nullable=False),
        sa.Column('processing_status', sa.String(length=20), nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ['document_id'],
            ['documents.id'],
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'document_id',
            'version_number',
            name='uq_document_version_number',
        ),
        sa.UniqueConstraint('storage_key'),
    )
    op.create_index(
        op.f('ix_document_versions_document_id'),
        'document_versions',
        ['document_id'],
        unique=False,
    )

    op.create_table(
        'document_chunks',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('document_version_id', sa.UUID(), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('embedding', VECTOR(dim=768), nullable=True),
        sa.Column('page_number', sa.Integer(), nullable=True),
        sa.Column('char_start', sa.Integer(), nullable=True),
        sa.Column('char_end', sa.Integer(), nullable=True),
        sa.Column('token_count', sa.Integer(), nullable=True),
        sa.Column(
            'metadata',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['document_version_id'],
            ['document_versions.id'],
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'document_version_id',
            'chunk_index',
            name='uq_document_chunk_index',
        ),
    )
    op.create_index(
        op.f('ix_document_chunks_document_version_id'),
        'document_chunks',
        ['document_version_id'],
        unique=False,
    )

    op.create_table(
        'investigation_documents',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('investigation_id', sa.UUID(), nullable=False),
        sa.Column('document_version_id', sa.UUID(), nullable=False),
        sa.Column('selected_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['document_version_id'],
            ['document_versions.id'],
            ondelete='RESTRICT',
        ),
        sa.ForeignKeyConstraint(
            ['investigation_id'],
            ['investigations.id'],
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'investigation_id',
            'document_version_id',
            name='uq_investigation_document_version',
        ),
    )
    op.create_index(
        op.f('ix_investigation_documents_document_version_id'),
        'investigation_documents',
        ['document_version_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_investigation_documents_investigation_id'),
        'investigation_documents',
        ['investigation_id'],
        unique=False,
    )

    op.add_column(
        'evidence',
        sa.Column('source_chunk_id', sa.UUID(), nullable=True),
    )
    op.create_index(
        op.f('ix_evidence_source_chunk_id'),
        'evidence',
        ['source_chunk_id'],
        unique=False,
    )
    op.create_foreign_key(
        'fk_evidence_source_chunk_id_document_chunks',
        'evidence',
        'document_chunks',
        ['source_chunk_id'],
        ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    """Downgrade schema."""

    op.drop_constraint(
        'fk_evidence_source_chunk_id_document_chunks',
        'evidence',
        type_='foreignkey',
    )
    op.drop_index(
        op.f('ix_evidence_source_chunk_id'),
        table_name='evidence',
    )
    op.drop_column('evidence', 'source_chunk_id')

    op.drop_index(
        op.f('ix_investigation_documents_investigation_id'),
        table_name='investigation_documents',
    )
    op.drop_index(
        op.f('ix_investigation_documents_document_version_id'),
        table_name='investigation_documents',
    )
    op.drop_table('investigation_documents')

    op.drop_index(
        op.f('ix_document_chunks_document_version_id'),
        table_name='document_chunks',
    )
    op.drop_table('document_chunks')

    op.drop_index(
        op.f('ix_document_versions_document_id'),
        table_name='document_versions',
    )
    op.drop_table('document_versions')

    op.drop_index(
        op.f('ix_documents_user_id'),
        table_name='documents',
    )
    op.drop_table('documents')

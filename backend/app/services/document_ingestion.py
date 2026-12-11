
from __future__ import annotations

import hashlib
import logging
import math
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.enums import DocumentProcessingStatus
from backend.app.core.time import utc_now
from backend.app.models.document import Document
from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.document_version import DocumentVersion
from backend.app.models.user import User
from backend.app.services.document_chunker import DocumentChunker
from backend.app.services.document_extractor import DocumentExtractor
from backend.app.services.document_storage_protocol import DocumentStorageProtocol
from backend.app.services.document_storage_factory import create_document_storage
from backend.app.services.embedding_service import EmbeddingService


logger = logging.getLogger(__name__)


class DocumentIngestionError(Exception):
    """Raised when document ingestion cannot be completed."""


class DocumentIngestionService:
    """Orchestrates document storage, extraction, chunking and embedding."""

    def __init__(
        self,
        *,
        storage: DocumentStorageProtocol | None = None,
        extractor: DocumentExtractor | None = None,
        chunker: DocumentChunker | None = None,
        embedding_service: EmbeddingService | None = None,
    ) -> None:
        self.storage = (
            storage if storage is not None else create_document_storage()
        )
        self.extractor = extractor or DocumentExtractor()
        self.chunker = chunker or DocumentChunker()
        self.embedding_service = (
            embedding_service or EmbeddingService()
        )

    def ingest(
        self,
        db: Session,
        *,
        user_id: UUID,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> DocumentVersion:
        """Create a document and its first version."""

        self._validate_upload(
            filename=filename,
            content=content,
        )

        storage_key = self.storage.save(content)

        document = Document(
            user_id=user_id,
            name=filename,
        )

        version = DocumentVersion(
            document=document,
            version_number=1,
            original_filename=filename,
            content_type=content_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_key=storage_key,
            processing_status=DocumentProcessingStatus.PENDING.value,
        )

        db.add(document)
        db.add(version)

        try:
            db.commit()
            db.refresh(version)
        except Exception:
            db.rollback()
            self._delete_stored_file(storage_key)
            raise

        return self._process_version(
            db,
            version=version,
            document_name=filename,
        )

    def ingest_or_resolve(
        self,
        db: Session,
        *,
        user_id: UUID,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> tuple[Document, str, int]:
        """Resolve an upload as a new document, new version, or duplicate."""

        self._validate_upload(filename=filename, content=content)
        content_hash = hashlib.sha256(content).hexdigest()

        # Serialize upload decisions per user. This prevents concurrent
        # uploads from creating duplicate documents or versions.
        user_exists = db.scalar(
            select(User.id)
            .where(User.id == user_id)
            .with_for_update()
        )

        if user_exists is None:
            raise DocumentIngestionError("User not found.")

        # Content identity takes precedence over filename identity.
        duplicate = db.execute(
            select(DocumentVersion, Document)
            .join(
                Document,
                Document.id == DocumentVersion.document_id,
            )
            .where(
                Document.user_id == user_id,
                Document.name == filename,
                DocumentVersion.sha256 == content_hash,
            )
            .order_by(
                DocumentVersion.created_at.desc(),
                DocumentVersion.id.desc(),
            )
        ).first()

        if duplicate is not None:
            duplicate_version, duplicate_document = duplicate
            return (
                duplicate_document,
                "duplicate",
                duplicate_version.version_number,
            )

        # Same filename with changed content means a new version.
        existing_document = db.execute(
            select(Document)
            .where(
                Document.user_id == user_id,
                Document.name == filename,
            )
            .order_by(
                Document.updated_at.desc(),
                Document.id.desc(),
            )
            .with_for_update()
        ).scalar_one_or_none()

        if existing_document is not None:
            version = self.add_version(
                db,
                user_id=user_id,
                document_id=existing_document.id,
                filename=filename,
                content_type=content_type,
                content=content,
            )

            document = db.get(Document, existing_document.id)
            if document is None:
                raise DocumentIngestionError(
                    "Document version was created but its document "
                    "could not be retrieved."
                )

            return document, "version_created", version.version_number

        # No matching content or filename: create a new logical document.
        version = self.ingest(
            db,
            user_id=user_id,
            filename=filename,
            content_type=content_type,
            content=content,
        )

        document = db.get(Document, version.document_id)
        if document is None:
            raise DocumentIngestionError(
                "Document was ingested but could not be retrieved."
            )

        return document, "document_created", version.version_number

    def add_version(
        self,
        db: Session,
        *,
        user_id: UUID,
        document_id: UUID,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> DocumentVersion:
        """Create and process the next version of an existing document."""

        self._validate_upload(
            filename=filename,
            content=content,
        )

        storage_key = self.storage.save(content)

        try:
            # Lock the parent document to serialize version allocation.
            document = db.execute(
                select(Document)
                .where(
                    Document.id == document_id,
                    Document.user_id == user_id,
                )
                .with_for_update()
            ).scalar_one_or_none()

            if document is None:
                raise DocumentIngestionError(
                    "Document not found."
                )

            latest_version = db.scalar(
                select(func.max(DocumentVersion.version_number))
                .where(
                    DocumentVersion.document_id == document.id
                )
            )

            next_version_number = (latest_version or 0) + 1

            version = DocumentVersion(
                document_id=document.id,
                version_number=next_version_number,
                original_filename=filename,
                content_type=content_type,
                size_bytes=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                storage_key=storage_key,
                processing_status=(
                    DocumentProcessingStatus.PENDING.value
                ),
            )

            db.add(version)
            db.commit()
            db.refresh(version)

            document_name = document.name

        except Exception:
            db.rollback()
            self._delete_stored_file(storage_key)
            raise

        return self._process_version(
            db,
            version=version,
            document_name=document_name,
        )

    def retry_version(
        self,
        db: Session,
        *,
        user_id: UUID,
        version_id: UUID,
    ) -> DocumentVersion:
        """Retry processing an existing failed document version."""

        version = db.execute(
            select(DocumentVersion)
            .join(
                Document,
                Document.id == DocumentVersion.document_id,
            )
            .where(
                DocumentVersion.id == version_id,
                Document.user_id == user_id,
            )
            .with_for_update(of=DocumentVersion)
        ).scalar_one_or_none()

        if version is None:
            raise DocumentIngestionError(
                "Document version not found."
            )

        if version.processing_status != (
            DocumentProcessingStatus.FAILED.value
        ):
            raise DocumentIngestionError(
                "Only failed document versions can be retried."
            )

        # Failed processing should not leave persisted chunks.
        existing_chunk = db.scalar(
            select(DocumentChunk.id)
            .where(
                DocumentChunk.document_version_id == version.id
            )
            .limit(1)
        )

        if existing_chunk is not None:
            raise DocumentIngestionError(
                "Cannot retry: existing chunks were found."
            )

        document_name = version.document.name

        version.processing_status = (
            DocumentProcessingStatus.PROCESSING.value
        )
        version.error_message = None
        version.processed_at = None

        try:
            db.commit()
        except Exception:
            db.rollback()
            raise

        return self._process_version(
            db,
            version=version,
            document_name=document_name,
            already_processing=True,
        )

    @staticmethod
    def _validate_upload(
        *,
        filename: str,
        content: bytes,
    ) -> None:
        """Validate upload inputs before storage or database operations."""

        if not content:
            raise DocumentIngestionError(
                "Cannot ingest an empty document."
            )

        if not filename or len(filename) > 255:
            raise DocumentIngestionError(
                "Filename must contain between 1 and 255 characters."
            )

    def _process_version(
        self,
        db: Session,
        *,
        version: DocumentVersion,
        document_name: str,
        already_processing: bool = False,
    ) -> DocumentVersion:
        """Extract, chunk, embed and persist one document version."""

        version_id = version.id

        try:
            if not already_processing:
                version.processing_status = (
                    DocumentProcessingStatus.PROCESSING.value
                )
                version.error_message = None
                version.processed_at = None
                db.commit()

            original_content = self.storage.read(version.storage_key)

            extracted = self.extractor.extract(
                original_content,
                content_type=version.content_type,
                filename=version.original_filename,
            )

            chunks = self.chunker.chunk(extracted)

            if not chunks:
                raise DocumentIngestionError(
                    "No extractable text was found in the document."
                )

            # Generate and validate all embeddings before creating
            # any database chunk records.
            embedded_chunks: list[tuple[object, list[float]]] = []

            for chunk in chunks:
                embedding = self.embedding_service.embed_document(
                    document_name,
                    chunk.content,
                )

                if len(embedding) != EmbeddingService.DIMENSIONS:
                    raise DocumentIngestionError(
                        "Embedding has an unexpected number of dimensions."
                    )

                if not all(math.isfinite(value) for value in embedding):
                    raise DocumentIngestionError(
                        "Embedding contains invalid numeric values."
                    )

                embedded_chunks.append((chunk, embedding))

            # Persist all chunks and completion status atomically.
            for chunk, embedding in embedded_chunks:
                db.add(
                    DocumentChunk(
                        document_version_id=version_id,
                        chunk_index=chunk.chunk_index,
                        content=chunk.content,
                        embedding=embedding,
                        page_number=chunk.page_number,
                        char_start=chunk.char_start,
                        char_end=chunk.char_end,
                        token_count=None,
                    )
                )

            version.processing_status = (
                DocumentProcessingStatus.COMPLETED.value
            )
            version.processed_at = utc_now()
            version.error_message = None

            db.commit()
            db.refresh(version)

            return version

        except Exception as exc:
            db.rollback()

            logger.exception(
                "Document ingestion failed for version %s",
                version_id,
            )

            # Reload after rollback before updating failure status.
            failed_version = db.get(DocumentVersion, version_id)

            if failed_version is None:
                raise DocumentIngestionError(
                    "Document version disappeared during processing."
                ) from exc

            failed_version.processing_status = (
                DocumentProcessingStatus.FAILED.value
            )
            failed_version.error_message = (
                f"{type(exc).__name__}: {str(exc)}"
            )[:4000]

            try:
                db.commit()
            except Exception:
                db.rollback()
                raise

            return failed_version

    def _delete_stored_file(self, storage_key: str) -> None:
        """Best-effort cleanup when initial database persistence fails."""

        try:
            self.storage.delete(storage_key)
        except Exception:
            logger.exception(
                "Failed to clean up stored document %s",
                storage_key,
            )

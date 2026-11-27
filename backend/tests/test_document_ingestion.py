
import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select

from backend.app.core.enums import DocumentProcessingStatus
from backend.app.db.session import SessionLocal
from backend.app.models.document import Document
from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.document_version import DocumentVersion
from backend.app.models.user import User
from backend.app.services.document_chunker import DocumentChunker
from backend.app.services.document_ingestion import (
    DocumentIngestionError,
    DocumentIngestionService,
)
from backend.app.services.document_storage import DocumentStorage


class FakeEmbeddingService:
    """Deterministic embedding provider for integration tests."""

    DIMENSIONS = 768

    def embed_document(self, document_name: str, text: str) -> list[float]:
        return [1.0] + [0.0] * (self.DIMENSIONS - 1)


class FailingEmbeddingService:
    """Simulates an embedding provider failure."""

    DIMENSIONS = 768

    def embed_document(self, document_name: str, text: str) -> list[float]:
        raise RuntimeError("Simulated embedding failure")


class InvalidDimensionEmbeddingService:
    """Returns an embedding with an invalid dimension."""

    DIMENSIONS = 768

    def embed_document(self, document_name: str, text: str) -> list[float]:
        return [1.0, 0.0]

class NonFiniteEmbeddingService:
    """Returns embeddings containing NaN or Infinity."""

    DIMENSIONS = 768

    def __init__(self, invalid_value: float):
        self.invalid_value = invalid_value

    def embed_document(self, document_name: str, text: str) -> list[float]:
        return [self.invalid_value] + [0.0] * (self.DIMENSIONS - 1)


class FailsOnSecondEmbeddingService:
    """Simulates failure after successfully embedding the first chunk."""

    DIMENSIONS = 768

    def __init__(self):
        self.calls = 0

    def embed_document(self, document_name: str, text: str) -> list[float]:
        self.calls += 1

        if self.calls == 2:
            raise RuntimeError("Simulated second-chunk embedding failure")

        return [1.0] + [0.0] * (self.DIMENSIONS - 1)

@pytest.fixture
def db():
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def test_user(db):
    user = User(
        email=f"{uuid4()}@traceledger-test.com",
        hashed_password="test-hash",
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    yield user

    db.delete(user)
    db.commit()


@pytest.fixture
def storage(tmp_path):
    return DocumentStorage(tmp_path / "documents")


@pytest.fixture
def ingestion_service(storage):
    return DocumentIngestionService(
        storage=storage,
        chunker=DocumentChunker(
            chunk_size=100,
            chunk_overlap=20,
        ),
        embedding_service=FakeEmbeddingService(),
    )


def test_successful_txt_ingestion(
    db,
    test_user,
    storage,
    ingestion_service,
):
    content = (
        "TraceLedger verifies claims using reliable evidence. "
        "Every claim must be supported by traceable sources. "
    ).encode("utf-8") * 10

    version = ingestion_service.ingest(
        db,
        user_id=test_user.id,
        filename="traceledger-notes.txt",
        content_type="text/plain",
        content=content,
    )

    db.expire_all()

    persisted_version = db.get(DocumentVersion, version.id)

    assert persisted_version is not None
    assert persisted_version.processing_status == (
        DocumentProcessingStatus.COMPLETED.value
    )

    assert persisted_version.error_message is None
    assert persisted_version.processed_at is not None

    document = db.get(Document, persisted_version.document_id)

    assert document is not None
    assert document.user_id == test_user.id
    assert document.name == "traceledger-notes.txt"

    assert persisted_version.version_number == 1
    assert persisted_version.original_filename == "traceledger-notes.txt"
    assert persisted_version.content_type == "text/plain"

    assert persisted_version.size_bytes == len(content)
    assert persisted_version.sha256 == hashlib.sha256(content).hexdigest()

    assert storage.exists(persisted_version.storage_key)
    assert storage.read(persisted_version.storage_key) == content

    chunks = db.scalars(
        select(DocumentChunk)
        .where(
            DocumentChunk.document_version_id == persisted_version.id
        )
        .order_by(DocumentChunk.chunk_index)
    ).all()

    assert len(chunks) > 1

    assert [chunk.chunk_index for chunk in chunks] == list(
        range(len(chunks))
    )

    for chunk in chunks:
        assert chunk.content.strip()
        assert chunk.page_number == 1
        assert chunk.char_start >= 0
        assert chunk.char_end > chunk.char_start
        assert len(chunk.embedding) == 768
        assert chunk.embedding[0] == 1.0
        assert chunk.token_count is None


def test_embedding_failure_marks_version_failed_without_chunks(
    db,
    test_user,
    storage,
):
    service = DocumentIngestionService(
        storage=storage,
        embedding_service=FailingEmbeddingService(),
    )

    content = b"Document content for embedding failure testing."

    version = service.ingest(
        db,
        user_id=test_user.id,
        filename="embedding-failure.txt",
        content_type="text/plain",
        content=content,
    )

    db.expire_all()

    persisted_version = db.get(DocumentVersion, version.id)

    assert persisted_version.processing_status == (
        DocumentProcessingStatus.FAILED.value
    )

    assert "Simulated embedding failure" in (
        persisted_version.error_message
    )

    chunks = db.scalars(
        select(DocumentChunk).where(
            DocumentChunk.document_version_id == version.id
        )
    ).all()

    assert chunks == []

    # The original document remains stored after processing failure.
    assert storage.exists(persisted_version.storage_key)


def test_invalid_embedding_dimensions_mark_version_failed(
    db,
    test_user,
    storage,
):
    service = DocumentIngestionService(
        storage=storage,
        embedding_service=InvalidDimensionEmbeddingService(),
    )

    version = service.ingest(
        db,
        user_id=test_user.id,
        filename="invalid-embedding.txt",
        content_type="text/plain",
        content=b"Testing invalid embedding dimensions.",
    )

    db.expire_all()

    persisted_version = db.get(DocumentVersion, version.id)

    assert persisted_version.processing_status == (
        DocumentProcessingStatus.FAILED.value
    )

    assert "unexpected number of dimensions" in (
        persisted_version.error_message
    )

    chunks = db.scalars(
        select(DocumentChunk).where(
            DocumentChunk.document_version_id == version.id
        )
    ).all()

    assert chunks == []


def test_empty_extracted_document_marks_version_failed(
    db,
    test_user,
    storage,
):
    service = DocumentIngestionService(
        storage=storage,
        embedding_service=FakeEmbeddingService(),
    )

    # A valid PDF containing only blank pages.
    from io import BytesIO

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)

    buffer = BytesIO()
    writer.write(buffer)

    version = service.ingest(
        db,
        user_id=test_user.id,
        filename="blank.pdf",
        content_type="application/pdf",
        content=buffer.getvalue(),
    )

    db.expire_all()

    persisted_version = db.get(DocumentVersion, version.id)

    assert persisted_version.processing_status == (
        DocumentProcessingStatus.FAILED.value
    )

    assert "No extractable text" in persisted_version.error_message

    chunks = db.scalars(
        select(DocumentChunk).where(
            DocumentChunk.document_version_id == version.id
        )
    ).all()

    assert chunks == []


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("empty.txt", b""),
        ("x" * 256, b"Some document content"),
        ("", b"Some document content"),
    ],
)
def test_invalid_upload_rejected_before_persistence(
    db,
    test_user,
    storage,
    ingestion_service,
    filename,
    content,
):
    documents_before = db.scalar(
        select(Document.id).where(Document.user_id == test_user.id)
    )

    with pytest.raises(DocumentIngestionError):
        ingestion_service.ingest(
            db,
            user_id=test_user.id,
            filename=filename,
            content_type="text/plain",
            content=content,
        )

    documents_after = db.scalar(
        select(Document.id).where(Document.user_id == test_user.id)
    )

    assert documents_after == documents_before

@pytest.mark.parametrize(
    "invalid_value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_non_finite_embeddings_mark_version_failed_without_chunks(
    db,
    test_user,
    storage,
    invalid_value,
):
    service = DocumentIngestionService(
        storage=storage,
        embedding_service=NonFiniteEmbeddingService(invalid_value),
    )

    version = service.ingest(
        db,
        user_id=test_user.id,
        filename="non-finite-embedding.txt",
        content_type="text/plain",
        content=b"Testing non-finite embedding values.",
    )

    db.expire_all()
    persisted_version = db.get(DocumentVersion, version.id)

    assert persisted_version.processing_status == (
        DocumentProcessingStatus.FAILED.value
    )

    assert "invalid numeric values" in persisted_version.error_message

    chunks = db.scalars(
        select(DocumentChunk).where(
            DocumentChunk.document_version_id == version.id
        )
    ).all()

    assert chunks == []

def test_second_chunk_embedding_failure_persists_no_chunks(
    db,
    test_user,
    storage,
):
    embedding_service = FailsOnSecondEmbeddingService()

    service = DocumentIngestionService(
        storage=storage,
        chunker=DocumentChunker(
            chunk_size=100,
            chunk_overlap=20,
        ),
        embedding_service=embedding_service,
    )

    content = (
        "TraceLedger processes evidence and generates document embeddings. "
        * 30
    ).encode("utf-8")

    version = service.ingest(
        db,
        user_id=test_user.id,
        filename="second-chunk-failure.txt",
        content_type="text/plain",
        content=content,
    )

    db.expire_all()
    persisted_version = db.get(DocumentVersion, version.id)

    assert embedding_service.calls == 2

    assert persisted_version.processing_status == (
        DocumentProcessingStatus.FAILED.value
    )

    assert "Simulated second-chunk embedding failure" in (
        persisted_version.error_message
    )

    chunks = db.scalars(
        select(DocumentChunk).where(
            DocumentChunk.document_version_id == version.id
        )
    ).all()

    assert chunks == []

    # Original document remains available for future retry/reprocessing.
    assert storage.exists(persisted_version.storage_key)

def test_initial_database_failure_deletes_stored_file(
    db,
    test_user,
    storage,
    monkeypatch,
):
    saved_keys = []

    original_save = storage.save

    def tracked_save(content: bytes) -> str:
        storage_key = original_save(content)
        saved_keys.append(storage_key)
        return storage_key

    monkeypatch.setattr(storage, "save", tracked_save)

    original_commit = db.commit
    commit_calls = 0

    def fail_first_commit():
        nonlocal commit_calls
        commit_calls += 1

        if commit_calls == 1:
            raise RuntimeError("Simulated initial database failure")

        original_commit()

    monkeypatch.setattr(db, "commit", fail_first_commit)

    service = DocumentIngestionService(
        storage=storage,
        embedding_service=FakeEmbeddingService(),
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated initial database failure",
    ):
        service.ingest(
            db,
            user_id=test_user.id,
            filename="database-failure.txt",
            content_type="text/plain",
            content=b"Testing database persistence failure.",
        )

    assert len(saved_keys) == 1

    # The uploaded file must have been deleted.
    assert not storage.exists(saved_keys[0])

    # The database transaction must have been rolled back.
    document_id = db.scalar(
        select(Document.id).where(
            Document.user_id == test_user.id,
            Document.name == "database-failure.txt",
        )
    )

    assert document_id is None
def test_final_chunk_commit_failure_rolls_back_all_chunks(
    db,
    test_user,
    storage,
    monkeypatch,
):
    original_commit = db.commit
    commit_calls = 0

    def fail_final_commit():
        nonlocal commit_calls
        commit_calls += 1

        # 1: Initial document/version persistence
        # 2: Set processing status
        # 3: Persist chunks + completed status
        if commit_calls == 3:
            raise RuntimeError("Simulated final chunk commit failure")

        original_commit()

    monkeypatch.setattr(db, "commit", fail_final_commit)

    service = DocumentIngestionService(
        storage=storage,
        chunker=DocumentChunker(
            chunk_size=100,
            chunk_overlap=20,
        ),
        embedding_service=FakeEmbeddingService(),
    )

    content = (
        "TraceLedger must persist document chunks atomically. "
        "A failed transaction must never leave partial chunk records. "
        * 20
    ).encode("utf-8")

    version = service.ingest(
        db,
        user_id=test_user.id,
        filename="atomicity-test.txt",
        content_type="text/plain",
        content=content,
    )

    db.expire_all()
    persisted_version = db.get(DocumentVersion, version.id)

    assert commit_calls == 4

    assert persisted_version.processing_status == (
        DocumentProcessingStatus.FAILED.value
    )

    assert "Simulated final chunk commit failure" in (
        persisted_version.error_message
    )

    chunks = db.scalars(
        select(DocumentChunk).where(
            DocumentChunk.document_version_id == version.id
        )
    ).all()

    assert chunks == []

    # Processing failure should preserve the original file.
    assert storage.exists(persisted_version.storage_key)

def test_add_version_creates_sequential_versions(
    db,
    test_user,
    storage,
    ingestion_service,
):
    first_content = b"Original document version. " * 20
    second_content = b"Updated document version. " * 20
    third_content = b"Another updated document version. " * 20

    version_1 = ingestion_service.ingest(
        db,
        user_id=test_user.id,
        filename="research.txt",
        content_type="text/plain",
        content=first_content,
    )
    version_2 = ingestion_service.add_version(
        db,
        user_id=test_user.id,
        document_id=version_1.document_id,
        filename="research-v2.txt",
        content_type="text/plain",
        content=second_content,
    )
    version_3 = ingestion_service.add_version(
        db,
        user_id=test_user.id,
        document_id=version_1.document_id,
        filename="research-v3.txt",
        content_type="text/plain",
        content=third_content,
    )

    db.expire_all()

    persisted_versions = db.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == version_1.document_id)
        .order_by(DocumentVersion.version_number)
    ).all()

    assert [version.version_number for version in persisted_versions] == [1, 2, 3]
    assert [version.processing_status for version in persisted_versions] == [
        DocumentProcessingStatus.COMPLETED.value,
        DocumentProcessingStatus.COMPLETED.value,
        DocumentProcessingStatus.COMPLETED.value,
    ]
    assert version_2.original_filename == "research-v2.txt"
    assert version_3.original_filename == "research-v3.txt"
    assert storage.read(version_1.storage_key) == first_content
    assert storage.read(version_2.storage_key) == second_content
    assert storage.read(version_3.storage_key) == third_content


def test_add_version_rejects_document_owned_by_another_user(
    db,
    test_user,
    storage,
    ingestion_service,
):
    other_user = User(
        email=f"{uuid4()}@traceledger-test.com",
        hashed_password="test-hash",
    )
    db.add(other_user)
    db.commit()
    db.refresh(other_user)

    first_version = ingestion_service.ingest(
        db,
        user_id=test_user.id,
        filename="private-document.txt",
        content_type="text/plain",
        content=b"Private document content. " * 10,
    )

    saved_keys = []
    original_save = storage.save

    def tracked_save(content: bytes) -> str:
        key = original_save(content)
        saved_keys.append(key)
        return key

    storage.save = tracked_save

    with pytest.raises(DocumentIngestionError, match="Document not found"):
        ingestion_service.add_version(
            db,
            user_id=other_user.id,
            document_id=first_version.document_id,
            filename="unauthorized.txt",
            content_type="text/plain",
            content=b"Unauthorized content.",
        )

    db.rollback()
    db.expire_all()

    versions = db.scalars(
        select(DocumentVersion).where(
            DocumentVersion.document_id == first_version.document_id
        )
    ).all()

    assert [version.version_number for version in versions] == [1]
    assert len(saved_keys) == 1
    assert not storage.exists(saved_keys[0])

    db.delete(other_user)
    db.commit()


def test_failed_new_version_does_not_affect_completed_previous_version(
    db,
    test_user,
    storage,
    ingestion_service,
):
    first_version = ingestion_service.ingest(
        db,
        user_id=test_user.id,
        filename="stable-document.txt",
        content_type="text/plain",
        content=b"Previously completed version content. " * 20,
    )

    original_chunk_ids = db.scalars(
        select(DocumentChunk.id).where(
            DocumentChunk.document_version_id == first_version.id
        )
    ).all()

    failing_service = DocumentIngestionService(
        storage=storage,
        embedding_service=FailingEmbeddingService(),
    )

    failed_version = failing_service.add_version(
        db,
        user_id=test_user.id,
        document_id=first_version.document_id,
        filename="broken-update.txt",
        content_type="text/plain",
        content=b"New version that will fail during embedding. " * 10,
    )

    db.expire_all()
    persisted_first = db.get(DocumentVersion, first_version.id)
    persisted_failed = db.get(DocumentVersion, failed_version.id)

    remaining_original_chunk_ids = db.scalars(
        select(DocumentChunk.id).where(
            DocumentChunk.document_version_id == first_version.id
        )
    ).all()
    failed_chunks = db.scalars(
        select(DocumentChunk.id).where(
            DocumentChunk.document_version_id == failed_version.id
        )
    ).all()

    assert persisted_first.processing_status == (
        DocumentProcessingStatus.COMPLETED.value
    )
    assert persisted_failed.processing_status == (
        DocumentProcessingStatus.FAILED.value
    )
    assert remaining_original_chunk_ids == original_chunk_ids
    assert failed_chunks == []
    assert storage.exists(persisted_first.storage_key)
    assert storage.exists(persisted_failed.storage_key)


def test_retry_failed_version_reuses_stored_file_and_completes(
    db,
    test_user,
    storage,
):
    failing_service = DocumentIngestionService(
        storage=storage,
        embedding_service=FailingEmbeddingService(),
    )
    content = b"Content retained for a later retry. " * 20

    failed_version = failing_service.ingest(
        db,
        user_id=test_user.id,
        filename="retry-me.txt",
        content_type="text/plain",
        content=content,
    )
    original_storage_key = failed_version.storage_key

    assert failed_version.processing_status == (
        DocumentProcessingStatus.FAILED.value
    )
    assert storage.read(original_storage_key) == content

    retry_service = DocumentIngestionService(
        storage=storage,
        chunker=DocumentChunker(chunk_size=100, chunk_overlap=20),
        embedding_service=FakeEmbeddingService(),
    )

    retried_version = retry_service.retry_version(
        db,
        user_id=test_user.id,
        version_id=failed_version.id,
    )

    db.expire_all()
    persisted_version = db.get(DocumentVersion, failed_version.id)
    chunks = db.scalars(
        select(DocumentChunk).where(
            DocumentChunk.document_version_id == failed_version.id
        )
    ).all()

    assert retried_version.id == failed_version.id
    assert persisted_version.processing_status == (
        DocumentProcessingStatus.COMPLETED.value
    )
    assert persisted_version.error_message is None
    assert persisted_version.processed_at is not None
    assert persisted_version.storage_key == original_storage_key
    assert storage.read(original_storage_key) == content
    assert len(chunks) > 0


def test_retry_rejects_completed_version(
    db,
    test_user,
    ingestion_service,
):
    version = ingestion_service.ingest(
        db,
        user_id=test_user.id,
        filename="already-completed.txt",
        content_type="text/plain",
        content=b"This version is already complete. " * 10,
    )

    with pytest.raises(
        DocumentIngestionError,
        match="Only failed document versions can be retried",
    ):
        ingestion_service.retry_version(
            db,
            user_id=test_user.id,
            version_id=version.id,
        )

    db.rollback()


def test_retry_rejects_version_already_processing(
    db,
    test_user,
    ingestion_service,
):
    version = ingestion_service.ingest(
        db,
        user_id=test_user.id,
        filename="processing-version.txt",
        content_type="text/plain",
        content=b"This version is complete before status mutation. " * 10,
    )

    persisted_version = db.get(DocumentVersion, version.id)
    persisted_version.processing_status = (
        DocumentProcessingStatus.PROCESSING.value
    )
    db.commit()

    with pytest.raises(
        DocumentIngestionError,
        match="Only failed document versions can be retried",
    ):
        ingestion_service.retry_version(
            db,
            user_id=test_user.id,
            version_id=version.id,
        )

    db.rollback()


def test_retry_rejects_failed_version_with_existing_chunks(
    db,
    test_user,
    storage,
):
    failing_service = DocumentIngestionService(
        storage=storage,
        embedding_service=FailingEmbeddingService(),
    )
    version = failing_service.ingest(
        db,
        user_id=test_user.id,
        filename="failed-with-chunk.txt",
        content_type="text/plain",
        content=b"This ingestion will fail before chunk persistence. " * 10,
    )

    db.add(
        DocumentChunk(
            document_version_id=version.id,
            chunk_index=0,
            content="Unexpected pre-existing chunk",
            embedding=[1.0] + [0.0] * 767,
            page_number=1,
            char_start=0,
            char_end=29,
            token_count=None,
        )
    )
    db.commit()

    retry_service = DocumentIngestionService(
        storage=storage,
        embedding_service=FakeEmbeddingService(),
    )

    with pytest.raises(
        DocumentIngestionError,
        match="existing chunks were found",
    ):
        retry_service.retry_version(
            db,
            user_id=test_user.id,
            version_id=version.id,
        )

    db.rollback()

def test_concurrent_add_version_allocates_unique_sequential_numbers(
    db,
    test_user,
    storage,
    ingestion_service,
):
    """Concurrent uploads to one document must receive distinct versions."""

    initial_version = ingestion_service.ingest(
        db,
        user_id=test_user.id,
        filename="concurrent-document.txt",
        content_type="text/plain",
        content=b"Initial document version. " * 20,
    )

    document_id = initial_version.document_id
    start_barrier = Barrier(2)

    uploads = [
        ("concurrent-update-a.txt", b"Concurrent update A. " * 20),
        ("concurrent-update-b.txt", b"Concurrent update B. " * 20),
    ]

    def add_version_concurrently(filename: str, content: bytes):
        # Each worker must use its own SQLAlchemy session. Sharing a Session
        # across threads is not supported by SQLAlchemy.
        worker_db = SessionLocal()

        try:
            start_barrier.wait(timeout=15)

            version = ingestion_service.add_version(
                worker_db,
                user_id=test_user.id,
                document_id=document_id,
                filename=filename,
                content_type="text/plain",
                content=content,
            )

            return version.id, version.version_number, version.processing_status
        finally:
            worker_db.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(add_version_concurrently, filename, content)
            for filename, content in uploads
        ]
        results = [future.result(timeout=60) for future in futures]

    db.expire_all()

    persisted_versions = db.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document_id)
        .order_by(DocumentVersion.version_number)
    ).all()

    assert [version.version_number for version in persisted_versions] == [1, 2, 3]
    assert len({version.version_number for version in persisted_versions}) == 3

    assert all(
        status == DocumentProcessingStatus.COMPLETED.value
        for _, _, status in results
    )
    assert sorted(version_number for _, version_number, _ in results) == [2, 3]

    # Confirm both concurrent uploads were persisted as distinct versions.
    concurrent_version_ids = {version_id for version_id, _, _ in results}
    persisted_concurrent_ids = {
        version.id for version in persisted_versions if version.version_number > 1
    }
    assert concurrent_version_ids == persisted_concurrent_ids

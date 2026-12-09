
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from backend.app.core.enums import DocumentProcessingStatus
from backend.app.db.session import SessionLocal
from backend.app.models.document import Document
from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.document_version import DocumentVersion
from backend.app.models.investigation import Investigation
from backend.app.models.investigation_document import InvestigationDocument
from backend.app.models.user import User
from backend.app.retrieval.postgres import PostgreSQLEvidenceRetriever


class FakeQueryEmbeddingService:
    """Deterministic query embedding for PostgreSQL retrieval tests."""

    def embed_query(self, query: str) -> list[float]:
        return [1.0] + [0.0] * 767


@pytest.fixture
def db():
    session = SessionLocal()

    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def retrieval_dataset(db: Session):
    """Create two investigations and documents with different ownership/status."""

    owner_a = User(
        email=f"{uuid4()}@retrieval-test.com",
        hashed_password="test-hash",
        is_active=True,
    )
    owner_b = User(
        email=f"{uuid4()}@retrieval-test.com",
        hashed_password="test-hash",
        is_active=True,
    )
    db.add_all([owner_a, owner_b])
    db.flush()

    investigation_a = Investigation(
        user_id=owner_a.id,
        title="Retrieval Investigation A",
    )
    investigation_b = Investigation(
        user_id=owner_a.id,
        title="Retrieval Investigation B",
    )
    db.add_all([investigation_a, investigation_b])
    db.flush()

    embedding = [1.0] + [0.0] * 767

    def add_document(
        *,
        owner: User,
        investigation: Investigation,
        filename: str,
        status: DocumentProcessingStatus,
        chunks: list[dict],
    ):
        document = Document(
            user_id=owner.id,
            name=filename,
        )
        db.add(document)
        db.flush()

        version = DocumentVersion(
            document_id=document.id,
            version_number=1,
            original_filename=filename,
            content_type="text/plain",
            size_bytes=1024,
            sha256=uuid4().hex + uuid4().hex,
            storage_key=f"retrieval-tests/{uuid4()}.txt",
            processing_status=status.value,
        )
        db.add(version)
        db.flush()

        link = InvestigationDocument(
            investigation_id=investigation.id,
            document_version_id=version.id,
        )
        db.add(link)

        created_chunks = []

        for index, chunk_data in enumerate(chunks):
            chunk = DocumentChunk(
                document_version_id=version.id,
                chunk_index=index,
                content=chunk_data["content"],
                embedding=(
                    embedding if chunk_data.get("embedding", True) else None
                ),
                page_number=chunk_data.get("page_number"),
                char_start=chunk_data.get("char_start"),
                char_end=chunk_data.get("char_end"),
                token_count=chunk_data.get("token_count"),
            )
            db.add(chunk)
            created_chunks.append(chunk)

        db.flush()

        return version, created_chunks

    version_a, chunks_a = add_document(
        owner=owner_a,
        investigation=investigation_a,
        filename="refund-policy-a.txt",
        status=DocumentProcessingStatus.COMPLETED,
        chunks=[
            {
                "content": (
                    "The refund policy allows eligible customers "
                    "to receive refunds within thirty days."
                ),
                "page_number": 3,
                "char_start": 100,
                "char_end": 210,
                "token_count": 18,
            },
            {
                "content": (
                    "Refunds requiring manager approval must be "
                    "reviewed before processing."
                ),
                "embedding": False,
                "page_number": 4,
                "char_start": 211,
                "char_end": 300,
                "token_count": 14,
            },
        ],
    )

    version_b, chunks_b = add_document(
        owner=owner_a,
        investigation=investigation_b,
        filename="refund-policy-b.txt",
        status=DocumentProcessingStatus.COMPLETED,
        chunks=[
            {
                "content": (
                    "The refund policy allows eligible customers "
                    "to receive refunds within ninety days."
                ),
                "page_number": 7,
            },
        ],
    )

    # Deliberately link another user's document to investigation A.
    # Retrieval must reject this inconsistent ownership relationship.
    foreign_version, foreign_chunks = add_document(
        owner=owner_b,
        investigation=investigation_a,
        filename="foreign-document.txt",
        status=DocumentProcessingStatus.COMPLETED,
        chunks=[
            {
                "content": (
                    "Confidential refund policy information "
                    "belongs to another user."
                ),
            },
        ],
    )

    pending_version, pending_chunks = add_document(
        owner=owner_a,
        investigation=investigation_a,
        filename="pending-document.txt",
        status=DocumentProcessingStatus.PENDING,
        chunks=[
            {
                "content": "Pending refund policy document.",
            },
        ],
    )

    processing_version, processing_chunks = add_document(
        owner=owner_a,
        investigation=investigation_a,
        filename="processing-document.txt",
        status=DocumentProcessingStatus.PROCESSING,
        chunks=[
            {
                "content": "Processing refund policy document.",
            },
        ],
    )

    failed_version, failed_chunks = add_document(
        owner=owner_a,
        investigation=investigation_a,
        filename="failed-document.txt",
        status=DocumentProcessingStatus.FAILED,
        chunks=[
            {
                "content": "Failed refund policy document.",
            },
        ],
    )

    return {
        "investigation_a": investigation_a,
        "investigation_b": investigation_b,
        "version_a": version_a,
        "version_b": version_b,
        "chunks_a": chunks_a,
        "chunks_b": chunks_b,
        "foreign_chunks": foreign_chunks,
        "pending_chunks": pending_chunks,
        "processing_chunks": processing_chunks,
        "failed_chunks": failed_chunks,
    }


@pytest.fixture
def retriever(db: Session):
    instance = PostgreSQLEvidenceRetriever(db)
    instance.embedding_service = FakeQueryEmbeddingService()
    return instance


def test_vector_retrieval_returns_investigation_chunks(
    retriever,
    retrieval_dataset,
):
    investigation_id = retrieval_dataset["investigation_a"].id

    results = retriever.retrieve_chunks_vector(
        investigation_id,
        "refund policy",
    )

    result_ids = {result.candidate_id for result in results}

    assert retrieval_dataset["chunks_a"][0].id in result_ids
    assert retrieval_dataset["chunks_b"][0].id not in result_ids
    assert retrieval_dataset["foreign_chunks"][0].id not in result_ids

    assert all(result.document_chunk is not None for result in results)
    assert all(result.evidence is None for result in results)
    assert all(result.source == "vector" for result in results)


def test_lexical_retrieval_returns_matching_chunks(
    retriever,
    retrieval_dataset,
):
    investigation_id = retrieval_dataset["investigation_a"].id

    results = retriever.retrieve_chunks_lexical(
        investigation_id,
        "refunds within thirty days",
    )

    result_ids = {result.candidate_id for result in results}

    assert retrieval_dataset["chunks_a"][0].id in result_ids
    assert all(result.source == "lexical" for result in results)


def test_lexical_retrieval_can_return_chunk_without_embedding(
    retriever,
    retrieval_dataset,
):
    investigation_id = retrieval_dataset["investigation_a"].id
    chunk_without_embedding = retrieval_dataset["chunks_a"][1]

    results = retriever.retrieve_chunks_lexical(
        investigation_id,
        "manager approval",
    )

    assert chunk_without_embedding.id in {
        result.candidate_id for result in results
    }


def test_hybrid_retrieval_fuses_vector_and_lexical_results(
    retriever,
    retrieval_dataset,
):
    investigation_id = retrieval_dataset["investigation_a"].id

    results = retriever.retrieve_chunks_hybrid(
        investigation_id,
        "refunds within thirty days",
    )

    assert results

    result = next(
        item
        for item in results
        if item.candidate_id == retrieval_dataset["chunks_a"][0].id
    )

    assert result.source == "hybrid"
    assert result.vector_score is not None
    assert result.lexical_score is not None
    assert result.rank == 1


def test_retrieval_isolated_between_investigations(
    retriever,
    retrieval_dataset,
):
    investigation_a_results = retriever.retrieve_chunks_hybrid(
        retrieval_dataset["investigation_a"].id,
        "refund policy",
    )
    investigation_b_results = retriever.retrieve_chunks_hybrid(
        retrieval_dataset["investigation_b"].id,
        "refund policy",
    )

    investigation_a_ids = {
        result.candidate_id for result in investigation_a_results
    }
    investigation_b_ids = {
        result.candidate_id for result in investigation_b_results
    }

    assert retrieval_dataset["chunks_a"][0].id in investigation_a_ids
    assert retrieval_dataset["chunks_b"][0].id not in investigation_a_ids

    assert retrieval_dataset["chunks_b"][0].id in investigation_b_ids
    assert retrieval_dataset["chunks_a"][0].id not in investigation_b_ids


def test_retrieval_excludes_documents_with_mismatched_ownership(
    retriever,
    retrieval_dataset,
):
    results = retriever.retrieve_chunks_hybrid(
        retrieval_dataset["investigation_a"].id,
        "confidential refund policy information",
    )

    result_ids = {result.candidate_id for result in results}

    assert retrieval_dataset["foreign_chunks"][0].id not in result_ids


def test_retrieval_excludes_incomplete_document_versions(
    retriever,
    retrieval_dataset,
):
    results = retriever.retrieve_chunks_hybrid(
        retrieval_dataset["investigation_a"].id,
        "refund policy document",
    )

    result_ids = {result.candidate_id for result in results}

    excluded_chunks = (
        retrieval_dataset["pending_chunks"]
        + retrieval_dataset["processing_chunks"]
        + retrieval_dataset["failed_chunks"]
    )

    for chunk in excluded_chunks:
        assert chunk.id not in result_ids


def test_retrieval_preserves_chunk_provenance(
    retriever,
    retrieval_dataset,
):
    expected_chunk = retrieval_dataset["chunks_a"][0]

    results = retriever.retrieve_chunks_hybrid(
        retrieval_dataset["investigation_a"].id,
        "refunds within thirty days",
    )

    result = next(
        item for item in results
        if item.candidate_id == expected_chunk.id
    )

    assert result.document_chunk.page_number == 3
    assert result.document_chunk.chunk_index == 0
    assert (
        result.document_chunk.document_version_id
        == retrieval_dataset["version_a"].id
    )
    assert result.document_chunk.char_start == 100
    assert result.document_chunk.char_end == 210


@pytest.mark.parametrize(
    "method_name",
    [
        "retrieve_chunks_vector",
        "retrieve_chunks_lexical",
        "retrieve_chunks_hybrid",
    ],
)
def test_retrieval_returns_empty_for_unknown_investigation(
    retriever,
    method_name,
):
    method = getattr(retriever, method_name)

    results = method(
        uuid4(),
        "refund policy",
    )

    assert results == []


@pytest.mark.parametrize(
    "method_name",
    [
        "retrieve_chunks_vector",
        "retrieve_chunks_lexical",
        "retrieve_chunks_hybrid",
    ],
)
def test_retrieval_returns_empty_for_invalid_limit(
    retriever,
    retrieval_dataset,
    method_name,
):
    method = getattr(retriever, method_name)

    results = method(
        retrieval_dataset["investigation_a"].id,
        "refund policy",
        limit=0,
    )

    assert results == []

def test_investigation_retrieval_isolates_document_versions(
    db: Session,
):
    """All retrieval strategies must respect exact attached versions."""

    owner = User(
        email=f"{uuid4()}@version-isolation-test.com",
        hashed_password="test-hash",
        is_active=True,
    )
    db.add(owner)
    db.flush()

    investigation = Investigation(
        user_id=owner.id,
        title="Version isolation integration test",
    )
    document = Document(
        user_id=owner.id,
        name="versioned-refund-policy.txt",
    )
    db.add_all([investigation, document])
    db.flush()

    embedding = [1.0] + [0.0] * 767

    def create_version(number: int, content: str):
        version = DocumentVersion(
            document_id=document.id,
            version_number=number,
            original_filename="versioned-refund-policy.txt",
            content_type="text/plain",
            size_bytes=len(content),
            sha256=uuid4().hex + uuid4().hex,
            storage_key=f"version-isolation/{uuid4()}.txt",
            processing_status=DocumentProcessingStatus.COMPLETED.value,
        )
        db.add(version)
        db.flush()

        chunk = DocumentChunk(
            document_version_id=version.id,
            chunk_index=0,
            content=content,
            embedding=embedding,
        )
        db.add(chunk)
        db.flush()

        return version, chunk

    version_1, chunk_1 = create_version(
        1,
        "Refund policy version one specifies thirty days for refunds.",
    )
    version_2, chunk_2 = create_version(
        2,
        "Refund policy version two specifies sixty days for refunds.",
    )

    link_1 = InvestigationDocument(
        investigation_id=investigation.id,
        document_version_id=version_1.id,
    )
    db.add(link_1)
    db.flush()

    retriever = PostgreSQLEvidenceRetriever(db)
    retriever.embedding_service = FakeQueryEmbeddingService()

    retrieval_methods = (
        retriever.retrieve_chunks_vector,
        retriever.retrieve_chunks_lexical,
        retriever.retrieve_chunks_hybrid,
    )

    def assert_retrieved(expected_ids: set):
        for retrieve in retrieval_methods:
            results = retrieve(
                investigation.id,
                "refund policy",
                limit=20,
            )
            actual_ids = {
                result.candidate_id for result in results
            }
            assert actual_ids == expected_ids, (
                f"{retrieve.__name__}: expected {expected_ids}, "
                f"received {actual_ids}"
            )

    # State 1: Only version 1 is attached.
    assert_retrieved({chunk_1.id})

    # State 2: Both versions are attached independently.
    link_2 = InvestigationDocument(
        investigation_id=investigation.id,
        document_version_id=version_2.id,
    )
    db.add(link_2)
    db.flush()

    assert_retrieved({chunk_1.id, chunk_2.id})

    # State 3: Removing version 1 must not affect version 2.
    db.delete(link_1)
    db.flush()

    assert_retrieved({chunk_2.id})

    # State 4: A newly uploaded version must not be implicitly attached.
    _, chunk_3 = create_version(
        3,
        "Refund policy version three specifies ninety days for refunds.",
    )

    assert_retrieved({chunk_2.id})
    assert chunk_3.id not in {
        result.candidate_id
        for result in retriever.retrieve_chunks_hybrid(
            investigation.id,
            "refund policy",
            limit=20,
        )
    }

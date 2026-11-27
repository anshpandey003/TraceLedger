
from uuid import uuid4

import pytest

from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.evidence import Evidence
from backend.app.retrieval.models import RetrievalResult


def make_evidence() -> Evidence:
    return Evidence(
        id=uuid4(),
        title="Test evidence",
        content="Evidence content",
    )


def make_document_chunk() -> DocumentChunk:
    return DocumentChunk(
        id=uuid4(),
        document_version_id=uuid4(),
        chunk_index=0,
        content="Document chunk content",
        metadata_json={},
    )


def test_retrieval_result_preserves_evidence_compatibility():
    evidence = make_evidence()

    result = RetrievalResult(
        evidence=evidence,
        score=0.8,
        source="vector",
        rank=1,
    )

    assert result.evidence is evidence
    assert result.candidate is evidence
    assert result.candidate_id == evidence.id
    assert result.candidate_type == "evidence"
    assert result.candidate_key == ("evidence", evidence.id)
    assert result.content == evidence.content
    assert result.title == evidence.title


def test_retrieval_result_supports_document_chunk():
    chunk = make_document_chunk()

    result = RetrievalResult(
        evidence=None,
        document_chunk=chunk,
        score=0.7,
        source="vector",
        rank=1,
    )

    assert result.evidence is None
    assert result.document_chunk is chunk
    assert result.candidate is chunk
    assert result.candidate_id == chunk.id
    assert result.candidate_type == "document_chunk"
    assert result.candidate_key == ("document_chunk", chunk.id)
    assert result.content == chunk.content
    assert result.title == ""


def test_retrieval_result_preserves_ranking_metadata():
    evidence = make_evidence()

    result = RetrievalResult(
        evidence=evidence,
        score=0.9,
        source="hybrid",
        rank=2,
        raw_score=0.8,
        vector_score=0.7,
        lexical_score=0.6,
        rerank_score=0.95,
    )

    assert result.score == 0.9
    assert result.source == "hybrid"
    assert result.rank == 2
    assert result.raw_score == 0.8
    assert result.vector_score == 0.7
    assert result.lexical_score == 0.6
    assert result.rerank_score == 0.95


@pytest.mark.parametrize(
    ("evidence", "document_chunk"),
    [
        (None, None),
        ("evidence", "document_chunk"),
    ],
)
def test_retrieval_result_requires_exactly_one_candidate(
    evidence,
    document_chunk,
):
    with pytest.raises(ValueError, match="Exactly one"):
        RetrievalResult(
            evidence=evidence,
            document_chunk=document_chunk,
            score=0.5,
            source="vector",
            rank=1,
        )


def test_candidate_keys_distinguish_candidate_types():
    shared_id = uuid4()

    evidence = make_evidence()
    evidence.id = shared_id

    chunk = make_document_chunk()
    chunk.id = shared_id

    evidence_result = RetrievalResult(
        evidence=evidence,
        score=0.8,
        source="vector",
        rank=1,
    )

    chunk_result = RetrievalResult(
        evidence=None,
        document_chunk=chunk,
        score=0.7,
        source="vector",
        rank=2,
    )

    assert evidence_result.candidate_id == chunk_result.candidate_id
    assert evidence_result.candidate_key != chunk_result.candidate_key

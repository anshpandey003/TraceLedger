
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.evidence import Evidence


RetrievalCandidate = Evidence | DocumentChunk
CandidateType = Literal["evidence", "document_chunk"]


@dataclass(frozen=True)
class RetrievalResult:
    """A ranked retrieval candidate with its retrieval metadata.

    Exactly one of `evidence` or `document_chunk` must be provided.

    The `evidence` field is retained for backward compatibility with the
    existing Evidence-based retrieval and investigation pipeline.
    """

    evidence: Evidence | None
    score: float
    source: str
    rank: int
    raw_score: float | None = None
    vector_score: float | None = None
    lexical_score: float | None = None
    rerank_score: float | None = None
    document_chunk: DocumentChunk | None = None

    def __post_init__(self) -> None:
        if (self.evidence is None) == (self.document_chunk is None):
            raise ValueError(
                "Exactly one of evidence or document_chunk must be provided."
            )

    @property
    def candidate(self) -> RetrievalCandidate:
        """Return the underlying Evidence or DocumentChunk."""
        if self.evidence is not None:
            return self.evidence

        assert self.document_chunk is not None
        return self.document_chunk

    @property
    def candidate_id(self) -> UUID:
        return self.candidate.id

    @property
    def candidate_type(self) -> CandidateType:
        if self.evidence is not None:
            return "evidence"

        return "document_chunk"

    @property
    def candidate_key(self) -> tuple[CandidateType, UUID]:
        """Return a type-safe identity for fusion and reranking."""
        return (self.candidate_type, self.candidate_id)

    @property
    def content(self) -> str:
        return self.candidate.content

    @property
    def title(self) -> str:
        """Return the title when available; chunks have no native title."""
        if self.evidence is not None:
            return self.evidence.title or ""

        return ""

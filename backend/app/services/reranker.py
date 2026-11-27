
from typing import Any, Sequence

from flashrank import Ranker, RerankRequest

from backend.app.retrieval.models import RetrievalResult


class FlashRankReranker:
    """Rerank retrieved evidence and document chunks using FlashRank."""

    DEFAULT_MODEL = "ms-marco-MiniLM-L-12-v2"

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        ranker: Any | None = None,
    ) -> None:
        self.model_name = model_name
        self._ranker = ranker

    def _get_ranker(self) -> Any:
        if self._ranker is None:
            self._ranker = Ranker(model_name=self.model_name)
        return self._ranker

    @staticmethod
    def _candidate_text(result: RetrievalResult) -> str:
        title = result.title
        content = result.content

        if title:
            return f"{title}\n\n{content}"

        return content

    @staticmethod
    def _flashrank_id(result: RetrievalResult) -> str:
        return f"{result.candidate_type}:{result.candidate_id}"

    def rerank(
        self,
        query: str,
        results: Sequence[RetrievalResult],
        *,
        top_k: int = 10,
    ) -> list[RetrievalResult]:
        if top_k <= 0:
            raise ValueError("top_k must be greater than zero")

        if not results:
            return []

        passages = []
        results_by_id: dict[str, RetrievalResult] = {}
        legacy_evidence_ids: dict[str, RetrievalResult] = {}

        for result in results:
            candidate_id = self._flashrank_id(result)

            if candidate_id in results_by_id:
                raise ValueError(
                    f"Duplicate candidate ID in reranking candidates: "
                    f"{candidate_id}"
                )

            results_by_id[candidate_id] = result

            # Backward compatibility for Evidence-only integrations
            # and test doubles returning bare Evidence UUIDs.
            if result.evidence is not None:
                legacy_id = str(result.evidence.id)

                if legacy_id in legacy_evidence_ids:
                    raise ValueError(
                        f"Duplicate evidence ID in reranking candidates: "
                        f"{legacy_id}"
                    )

                legacy_evidence_ids[legacy_id] = result

            passages.append(
                {
                    "id": candidate_id,
                    "text": self._candidate_text(result),
                }
            )

        request = RerankRequest(
            query=query,
            passages=passages,
        )

        ranked_passages = self._get_ranker().rerank(request)

        reranked_results = []

        for rank, passage in enumerate(ranked_passages[:top_k], start=1):
            candidate_id = str(passage["id"])

            original = results_by_id.get(candidate_id)

            if original is None:
                original = legacy_evidence_ids.get(candidate_id)

            if original is None:
                raise ValueError(
                    f"FlashRank returned an unknown evidence ID or "
                    f"candidate ID: {candidate_id}"
                )

            reranked_results.append(
                RetrievalResult(
                    evidence=original.evidence,
                    document_chunk=original.document_chunk,
                    score=original.score,
                    source="hybrid_reranked",
                    rank=rank,
                    raw_score=original.raw_score,
                    vector_score=original.vector_score,
                    lexical_score=original.lexical_score,
                    rerank_score=float(passage["score"]),
                )
            )

        return reranked_results

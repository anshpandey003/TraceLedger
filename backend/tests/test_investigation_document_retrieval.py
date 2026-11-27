
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from backend.app.retrieval.models import RetrievalResult
from backend.app.services.investigation_service import InvestigationService


class FakeSession:
    def add(self, instance):
        pass

    def flush(self):
        pass


class FakeRetriever:
    def __init__(self, evidence_results, chunk_results):
        self.evidence_results = evidence_results
        self.chunk_results = chunk_results
        self.calls = []

    def retrieve_hybrid(self, *, claim_id, query, as_of, limit):
        self.calls.append(("evidence", query, limit))
        return self.evidence_results

    def retrieve_chunks_hybrid(self, *, investigation_id, query, limit):
        self.calls.append(("chunks", query, limit))
        return self.chunk_results


class FakeReranker:
    def __init__(self, ordered_results=None):
        self.ordered_results = ordered_results
        self.calls = []

    def rerank(self, *, query, results, top_k):
        self.calls.append({
            "query": query,
            "results": results,
            "top_k": top_k,
        })

        if self.ordered_results is not None:
            return self.ordered_results[:top_k]

        return list(results)[:top_k]


class FakeAdmissionService:
    def __init__(self, admitted_evidence=None):
        self.admitted_evidence = admitted_evidence or []
        self.calls = []

    def admit(
        self,
        *,
        claim_id,
        investigation_id,
        accepted_chunk_ids,
    ):
        self.calls.append({
            "claim_id": claim_id,
            "investigation_id": investigation_id,
            "accepted_chunk_ids": accepted_chunk_ids,
        })
        return self.admitted_evidence


def make_evidence(evidence_id=None):
    return SimpleNamespace(
        id=evidence_id or uuid4(),
    )


def make_chunk(chunk_id=None):
    return SimpleNamespace(
        id=chunk_id or uuid4(),
        content="Document chunk content",
    )


def make_evidence_result(evidence):
    return RetrievalResult(
        evidence=evidence,
        score=0.9,
        source="hybrid",
        rank=1,
    )


def make_chunk_result(chunk, score=0.8, rank=1):
    return RetrievalResult(
        evidence=None,
        document_chunk=chunk,
        score=score,
        source="hybrid",
        rank=rank,
    )


def make_service(
    evidence_results,
    chunk_results,
    *,
    ordered_results=None,
    admitted_evidence=None,
):
    claim_id = uuid4()
    investigation_id = uuid4()

    claim = SimpleNamespace(
        id=claim_id,
        investigation_id=investigation_id,
        text="The refund API supports refunds up to Rs 50,000",
        as_of=datetime(2026, 9, 22, tzinfo=timezone.utc),
    )

    retriever = FakeRetriever(
        evidence_results=evidence_results,
        chunk_results=chunk_results,
    )

    reranker = FakeReranker(ordered_results)
    admission = FakeAdmissionService(admitted_evidence)

    service = InvestigationService(
        db=FakeSession(),
        verifier=None,
        retriever=retriever,
        reranker=reranker,
        evidence_admission_service=admission,
    )

    return (
        service,
        claim,
        retriever,
        reranker,
        admission,
    )


def test_document_chunks_are_automatically_admitted():
    existing_evidence = make_evidence()
    chunk = make_chunk()
    admitted_evidence = make_evidence()

    evidence_result = make_evidence_result(existing_evidence)
    chunk_result = make_chunk_result(chunk)

    service, claim, retriever, reranker, admission = make_service(
        evidence_results=[evidence_result],
        chunk_results=[chunk_result],
        admitted_evidence=[admitted_evidence],
    )

    result = service._retrieve_evidence({"claim": claim})

    assert len(retriever.calls) == 2
    assert len(reranker.calls) == 1
    assert len(admission.calls) == 1

    assert admission.calls[0]["claim_id"] == claim.id
    assert admission.calls[0]["investigation_id"] == claim.investigation_id
    assert admission.calls[0]["accepted_chunk_ids"] == [chunk.id]

    assert result["evidence"] == [
        existing_evidence,
        admitted_evidence,
    ]

    assert result["retrieved_chunks"] == [chunk]
    assert result["admitted_evidence_ids"] == [admitted_evidence.id]


def test_only_top_three_reranked_chunks_are_admitted():
    chunks = [make_chunk() for _ in range(5)]
    chunk_results = [
        make_chunk_result(chunk, score=0.9 - index * 0.1, rank=index + 1)
        for index, chunk in enumerate(chunks)
    ]

    reranked_results = [
        chunk_results[3],
        chunk_results[1],
        chunk_results[4],
        chunk_results[0],
        chunk_results[2],
    ]

    service, claim, retriever, reranker, admission = make_service(
        evidence_results=[],
        chunk_results=chunk_results,
        ordered_results=reranked_results,
    )

    service._retrieve_evidence({"claim": claim})

    assert len(reranker.calls) == 1
    assert reranker.calls[0]["top_k"] == service.RERANK_LIMIT

    assert len(admission.calls) == 1
    assert admission.calls[0]["accepted_chunk_ids"] == [
        chunks[3].id,
        chunks[1].id,
        chunks[4].id,
    ]

    assert len(admission.calls[0]["accepted_chunk_ids"]) == 3


def test_existing_and_admitted_evidence_are_deduplicated():
    shared_evidence = make_evidence()
    another_evidence = make_evidence()
    chunk = make_chunk()

    evidence_results = [
        make_evidence_result(shared_evidence),
        make_evidence_result(shared_evidence),
        make_evidence_result(another_evidence),
    ]

    chunk_result = make_chunk_result(chunk)

    # Simulate admission returning Evidence already present
    # in the existing retrieval candidates.
    service, claim, _, _, admission = make_service(
        evidence_results=evidence_results,
        chunk_results=[chunk_result],
        admitted_evidence=[shared_evidence],
    )

    result = service._retrieve_evidence({"claim": claim})

    returned_ids = [
        evidence.id for evidence in result["evidence"]
    ]

    assert len(returned_ids) == len(set(returned_ids))
    assert set(returned_ids) == {
        shared_evidence.id,
        another_evidence.id,
    }

    assert len(admission.calls) == 1


def test_no_document_chunks_preserves_evidence_only_workflow():
    evidence_a = make_evidence()
    evidence_b = make_evidence()

    evidence_results = [
        make_evidence_result(evidence_a),
        make_evidence_result(evidence_b),
    ]

    service, claim, retriever, reranker, admission = make_service(
        evidence_results=evidence_results,
        chunk_results=[],
    )

    result = service._retrieve_evidence({"claim": claim})

    assert result["evidence"] == [evidence_a, evidence_b]

    assert len(retriever.calls) == 2
    assert reranker.calls == []
    assert admission.calls == []

    assert "retrieved_chunks" not in result
    assert "admitted_evidence_ids" not in result

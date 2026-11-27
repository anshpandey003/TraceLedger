
from typing import TypedDict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph.graph import END, START, StateGraph

from backend.app.core.enums import ClaimStatus, InvestigationStatus
from backend.app.core.time import utc_now
from backend.app.models.claim import Claim
from backend.app.models.contradiction import Contradiction
from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.evidence import Evidence
from backend.app.models.evidence_analysis import EvidenceAnalysis
from backend.app.models.investigation import Investigation
from backend.app.models.investigation_result import InvestigationResult
from backend.app.models.result_citation import ResultCitation
from backend.app.retrieval.postgres import PostgreSQLEvidenceRetriever
from backend.app.services.evidence_admission_service import (
    EvidenceAdmissionService,
)
from backend.app.services.evidence_verifier import EvidenceVerifier
from backend.app.services.investigation_analysis import (
    InvestigationAnalysis,
    InvestigationAnalysisService,
)
from backend.app.services.query_rewriter import QueryRewriter
from backend.app.services.reranker import FlashRankReranker
from backend.app.services.verification_validator import VerificationValidator


class ClaimWorkflowState(TypedDict, total=False):
    claim: Claim
    evidence: list[Evidence]
    analysis: InvestigationAnalysis
    decision: object
    result: InvestigationResult
    search_query: str
    retrieved_chunks: list[DocumentChunk]
    admitted_evidence_ids: list[UUID]


class InvestigationAlreadyRunningError(Exception):
    """Raised when an investigation is already being executed."""


class InvestigationNotFoundError(Exception):
    """Raised when the requested investigation does not exist."""


class InvestigationService:
    RETRIEVAL_LIMIT = 10
    ADMISSION_LIMIT = 3
    RERANK_LIMIT = 20

    def __init__(
        self,
        db: Session,
        verifier: EvidenceVerifier,
        retriever: PostgreSQLEvidenceRetriever,
        analysis_service: InvestigationAnalysisService | None = None,
        query_rewriter: QueryRewriter | None = None,
        reranker: FlashRankReranker | None = None,
        evidence_admission_service: EvidenceAdmissionService | None = None,
    ) -> None:
        self.db = db
        self.verifier = verifier
        self.retriever = retriever

        self.analysis_service = (
            analysis_service or InvestigationAnalysisService()
        )
        self.query_rewriter = query_rewriter or QueryRewriter()

        # FlashRank loads its underlying model lazily.
        self.reranker = reranker or FlashRankReranker()

        # Initialize admission service only when document chunks
        # actually need to be admitted.
        self.evidence_admission_service = evidence_admission_service

        self.graph = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(ClaimWorkflowState)

        workflow.add_node("retrieve", self._retrieve_evidence)
        workflow.add_node("rewrite_query", self._rewrite_query)
        workflow.add_node("retrieve_retry", self._retrieve_evidence)
        workflow.add_node("analyze", self._analyze_evidence)
        workflow.add_node("verify", self._verify_claim)
        workflow.add_node("persist_result", self._persist_result)
        workflow.add_node("persist_inconclusive", self._persist_inconclusive)

        workflow.add_edge(START, "retrieve")

        workflow.add_conditional_edges(
            "retrieve",
            self._route_after_retrieval,
            {
                "analyze": "analyze",
                "rewrite_query": "rewrite_query",
            },
        )

        workflow.add_edge("rewrite_query", "retrieve_retry")

        workflow.add_conditional_edges(
            "retrieve_retry",
            self._route_after_retry,
            {
                "analyze": "analyze",
                "persist_inconclusive": "persist_inconclusive",
            },
        )

        workflow.add_edge("analyze", "verify")
        workflow.add_edge("verify", "persist_result")

        workflow.add_edge("persist_result", END)
        workflow.add_edge("persist_inconclusive", END)

        return workflow.compile()

    def run(self, investigation_id: UUID) -> Investigation:
        # Acquire a row-level lock to serialize concurrent execution requests.
        investigation = self.db.scalar(
            select(Investigation)
            .where(Investigation.id == investigation_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if investigation is None:
            raise InvestigationNotFoundError("Investigation not found")

        if investigation.status == InvestigationStatus.RUNNING:
            raise InvestigationAlreadyRunningError(
                "Investigation is already running"
            )

        if investigation.status == InvestigationStatus.COMPLETED:
            return investigation

        now = utc_now()
        investigation.status = InvestigationStatus.RUNNING
        investigation.started_at = now
        investigation.heartbeat_at = now

        self.db.commit()
        self.db.refresh(investigation)

        current_claim_id: UUID | None = None

        try:
            claims = list(
                self.db.scalars(
                    select(Claim)
                    .where(Claim.investigation_id == investigation_id)
                    .order_by(Claim.created_at)
                ).all()
            )

            for claim in claims:
                current_claim_id = claim.id

                self._process_claim(claim)

                investigation.heartbeat_at = utc_now()
                self.db.commit()

                current_claim_id = None

            investigation.status = InvestigationStatus.COMPLETED
            self.db.commit()
            self.db.refresh(investigation)

            return investigation

        except Exception:
            self.db.rollback()

            # Persist failure state in a fresh transaction.
            investigation = self.db.get(
                Investigation,
                investigation_id,
            )

            if investigation is not None:
                investigation.status = InvestigationStatus.FAILED

            if current_claim_id is not None:
                failed_claim = self.db.get(Claim, current_claim_id)

                if failed_claim is not None:
                    failed_claim.status = ClaimStatus.FAILED

            self.db.commit()

            if investigation is not None:
                self.db.refresh(investigation)

            raise

    def _process_claim(self, claim: Claim) -> None:
        existing_result = self.db.scalar(
            select(InvestigationResult).where(
                InvestigationResult.claim_id == claim.id
            )
        )

        # Skip claims that already have persisted results.
        if existing_result is not None:
            claim.status = ClaimStatus.COMPLETED
            return

        claim.status = ClaimStatus.INVESTIGATING

        self.graph.invoke({"claim": claim})

    def _retrieve_evidence(self, state: ClaimWorkflowState) -> dict:
        claim = state["claim"]
        query = state.get("search_query", claim.text)

        # Step 1: Retrieve existing Evidence using temporal-aware retrieval.
        evidence_results = self.retriever.retrieve_hybrid(
            claim_id=claim.id,
            query=query,
            as_of=claim.as_of,
            limit=self.RETRIEVAL_LIMIT,
        )

        evidence_candidates = [
            item
            for item in evidence_results
            if item.evidence is not None
        ]

        # Step 2: Retrieve investigation-scoped document chunks.
        investigation_id = getattr(claim, "investigation_id", None)

        chunk_retrieval = getattr(
            self.retriever,
            "retrieve_chunks_hybrid",
            None,
        )

        chunk_results = []

        # Preserve compatibility with existing fake claims and retrievers.
        if isinstance(investigation_id, UUID) and callable(chunk_retrieval):
            chunk_results = chunk_retrieval(
                investigation_id=investigation_id,
                query=query,
                limit=self.RETRIEVAL_LIMIT,
            )

        chunk_candidates = [
            item
            for item in chunk_results
            if item.document_chunk is not None
        ]

        # Step 3: If there are no document chunks, retain the old workflow.
        if not chunk_candidates:
            return {
                "evidence": [
                    item.evidence
                    for item in evidence_candidates
                ]
            }

        # Step 4: Combine and rerank both candidate types.
        combined_candidates = evidence_candidates + chunk_candidates

        reranked_results = self.reranker.rerank(
            query=query,
            results=combined_candidates,
            top_k=self.RERANK_LIMIT,
        )

        # Step 5: Select the highest-ranked document chunks.
        selected_chunk_ids = [
            item.document_chunk.id
            for item in reranked_results
            if item.document_chunk is not None
        ][:self.ADMISSION_LIMIT]

        # Step 6: Automatically admit selected chunks as Evidence.
        admitted_evidence = []

        if selected_chunk_ids:
            if self.db is None:
                raise RuntimeError(
                    "A database session is required to admit document chunks."
                )

            if self.evidence_admission_service is None:
                self.evidence_admission_service = EvidenceAdmissionService(
                    self.db
                )

            admitted_evidence = self.evidence_admission_service.admit(
                claim_id=claim.id,
                investigation_id=investigation_id,
                accepted_chunk_ids=selected_chunk_ids,
            )

        # Step 7: Merge existing and newly admitted Evidence.
        # Dictionary keys ensure Evidence IDs are unique.
        merged_evidence = {}

        for item in reranked_results:
            if item.evidence is not None:
                merged_evidence[item.evidence.id] = item.evidence

        for evidence_item in admitted_evidence:
            merged_evidence[evidence_item.id] = evidence_item

        return {
            "evidence": list(merged_evidence.values()),
            "retrieved_chunks": [
                item.document_chunk
                for item in chunk_candidates
            ],
            "admitted_evidence_ids": [
                item.id for item in admitted_evidence
            ],
        }

    def _rewrite_query(self, state: ClaimWorkflowState) -> dict:
        claim = state["claim"]

        rewritten_query = self.query_rewriter.rewrite(
            claim.text
        )

        return {
            "search_query": rewritten_query
        }

    @staticmethod
    def _route_after_retrieval(
        state: ClaimWorkflowState,
    ) -> str:
        return (
            "analyze"
            if state.get("evidence")
            else "rewrite_query"
        )

    @staticmethod
    def _route_after_retry(
        state: ClaimWorkflowState,
    ) -> str:
        return (
            "analyze"
            if state.get("evidence")
            else "persist_inconclusive"
        )

    def _analyze_evidence(self, state: ClaimWorkflowState) -> dict:
        claim = state["claim"]

        analysis = self.analysis_service.analyze(
            state["evidence"],
            as_of=claim.as_of,
        )

        return {"analysis": analysis}

    def _verify_claim(self, state: ClaimWorkflowState) -> dict:
        verify_with_analysis = getattr(
            self.verifier,
            "verify_with_analysis",
            None,
        )

        if callable(verify_with_analysis):
            decision = verify_with_analysis(
                claim=state["claim"],
                evidence=state["evidence"],
                analysis=state["analysis"],
            )
        else:
            decision = self.verifier.verify(
                claim=state["claim"],
                evidence=state["evidence"],
            )

        decision = VerificationValidator.validate(
            decision=decision,
            evidence=state["evidence"],
        )

        return {"decision": decision}

    def _persist_result(self, state: ClaimWorkflowState) -> dict:
        claim = state["claim"]
        evidence = state["evidence"]
        analysis = state["analysis"]
        decision = state["decision"]

        result = InvestigationResult(
            claim_id=claim.id,
            verdict=decision.verdict,
            explanation=decision.explanation,
            confidence=decision.confidence,
        )

        self.db.add(result)
        self.db.flush()

        self._persist_analysis(
            result=result,
            analysis=analysis,
        )

        cited_evidence_ids = set(decision.evidence_ids)

        for evidence_item in evidence:
            if evidence_item.id in cited_evidence_ids:
                self.db.add(
                    ResultCitation(
                        result_id=result.id,
                        evidence_id=evidence_item.id,
                    )
                )

        claim.status = ClaimStatus.COMPLETED

        return {"result": result}

    def _persist_inconclusive(self, state: ClaimWorkflowState) -> dict:
        claim = state["claim"]

        result = InvestigationResult(
            claim_id=claim.id,
            verdict="inconclusive",
            explanation=(
                "No relevant evidence was found after the initial "
                "retrieval and one reformulated retrieval attempt."
            ),
            confidence=0.0,
        )

        self.db.add(result)
        claim.status = ClaimStatus.COMPLETED

        return {"result": result}

    def _persist_analysis(
        self,
        result: InvestigationResult,
        analysis: InvestigationAnalysis,
    ) -> None:
        for evidence_analysis in analysis.evidence_analysis:
            quality = evidence_analysis.quality

            self.db.add(
                EvidenceAnalysis(
                    result_id=result.id,
                    evidence_id=evidence_analysis.evidence_id,
                    authority_score=quality.authority_score,
                    freshness_score=quality.freshness_score,
                    temporal_valid=quality.temporal_valid,
                    completeness_score=quality.completeness_score,
                )
            )

        for contradiction in analysis.contradictions:
            self.db.add(
                Contradiction(
                    result_id=result.id,
                    evidence_a_id=contradiction.evidence_a_id,
                    evidence_b_id=contradiction.evidence_b_id,
                    conflict_type=contradiction.conflict_type,
                    values_a=[
                        self._serialize_assertion(value)
                        for value in contradiction.values_a
                    ],
                    values_b=[
                        self._serialize_assertion(value)
                        for value in contradiction.values_b
                    ],
                )
            )

    @staticmethod
    def _serialize_assertion(assertion) -> dict:
        return {
            "assertion_type": assertion.assertion_type,
            "raw_text": assertion.fact.raw_text,
            "value": assertion.fact.value,
            "unit": assertion.fact.unit,
        }

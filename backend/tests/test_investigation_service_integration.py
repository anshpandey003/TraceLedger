
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import select

from backend.app.core.enums import (
    ClaimStatus,
    DocumentProcessingStatus,
    InvestigationStatus,
)
from backend.app.models.document import Document
from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.document_version import DocumentVersion
from backend.app.models.investigation_document import InvestigationDocument
from backend.app.models.user import User
from backend.app.services.evidence_admission_service import (
    EvidenceAdmissionService,
)

from backend.app.core.enums import ClaimStatus, InvestigationStatus
from backend.app.db.session import SessionLocal
from backend.app.models.claim import Claim
from backend.app.models.contradiction import Contradiction
from backend.app.models.evidence import Evidence
from backend.app.models.evidence_analysis import EvidenceAnalysis
from backend.app.models.investigation import Investigation
from backend.app.models.investigation_result import InvestigationResult
from backend.app.models.result_citation import ResultCitation
from backend.app.retrieval.postgres import PostgreSQLEvidenceRetriever
from backend.app.schemas.verification import VerificationDecision
from backend.app.services.investigation_service import (
    InvestigationAlreadyRunningError,
    InvestigationService,
)


class FakeVerifier:
    def __init__(self):
        self.calls = 0

    def verify(self, *, claim, evidence):
        self.calls += 1
        assert evidence

        return VerificationDecision(
            verdict="contradicted",
            explanation=(
                "The supplied evidence states a maximum refund amount "
                "of ₹25,000, contradicting the claim of ₹50,000."
            ),
            confidence=0.95,
            evidence_ids=[evidence[0].id],
        )


class FakeQueryEmbeddingService:
    def embed_query(self, query: str) -> list[float]:
        return [1.0] + [0.0] * 767


class FakeReranker:
    def rerank(self, *, query, results, top_k=10):
        return list(results)[:top_k]



CLAIM_TEXT = "The maximum refund amount is ₹50,000."

EVIDENCE_CONTENT = (
    "Refund API documentation. "
    "The maximum refund amount is ₹25,000 per transaction. "
    "Refund requests above ₹25,000 are not supported."
)

AS_OF = datetime(
    2026,
    9,
    26,
    tzinfo=timezone.utc,
)


def make_test_embedding() -> list[float]:
    embedding = [0.0] * 768
    embedding[0] = 1.0
    return embedding


def test_investigation_persists_analysis_and_result():
    db = SessionLocal()
    investigation = None

    try:
        investigation = Investigation(
            id=uuid4(),
            title="Persistence Integration Test",
            description=(
                "Verifies retrieval, analysis, result, "
                "citation, and persistence."
            ),
            status=InvestigationStatus.PENDING,
        )

        db.add(investigation)
        db.flush()

        claim = Claim(
            id=uuid4(),
            investigation_id=investigation.id,
            text=CLAIM_TEXT,
            scope="Production refund API",
            as_of=AS_OF,
            status=ClaimStatus.PENDING,
        )

        db.add(claim)
        db.flush()

        evidence = Evidence(
            id=uuid4(),
            claim_id=claim.id,
            source_type="official_documentation",
            title="Refund Maximum Parameter",
            content=EVIDENCE_CONTENT,
            source_url="https://example.com/refunds",
            published_at=datetime(
                2026,
                9,
                20,
                tzinfo=timezone.utc,
            ),
            observed_at=datetime(
                2026,
                9,
                20,
                tzinfo=timezone.utc,
            ),
            authority="official",
            embedding=make_test_embedding(),
        )

        db.add(evidence)
        db.commit()

        verifier = FakeVerifier()

        service = InvestigationService(
            db=db,
            verifier=verifier,
            retriever=PostgreSQLEvidenceRetriever(db, embedding_service=FakeQueryEmbeddingService()),
        )

        # First execution creates and persists the result.
        service.run(investigation.id)

        # Second execution should reuse the existing result.
        service.run(investigation.id)

        # The verifier should only have run once.
        assert verifier.calls == 1

        db.expire_all()

        persisted_investigation = db.get(
            Investigation,
            investigation.id,
        )

        assert persisted_investigation is not None
        assert (
            persisted_investigation.status
            == InvestigationStatus.COMPLETED
        )

        persisted_claim = db.get(
            Claim,
            claim.id,
        )

        assert persisted_claim is not None
        assert persisted_claim.status == ClaimStatus.COMPLETED

        results = list(
            db.scalars(
                select(InvestigationResult).where(
                    InvestigationResult.claim_id == claim.id
                )
            ).all()
        )

        # Rerunning must not create a duplicate result.
        assert len(results) == 1

        result = results[0]

        assert result.verdict.value == "contradicted"
        assert result.confidence == 0.95
        assert result.explanation

        analysis_rows = list(
            db.scalars(
                select(EvidenceAnalysis).where(
                    EvidenceAnalysis.result_id == result.id
                )
            ).all()
        )

        assert len(analysis_rows) == 1

        analysis = analysis_rows[0]

        assert analysis.result_id == result.id
        assert analysis.evidence_id == evidence.id
        assert 0.0 <= analysis.authority_score <= 1.0
        assert 0.0 <= analysis.freshness_score <= 1.0
        assert 0.0 <= analysis.completeness_score <= 1.0
        assert analysis.temporal_valid is True

        citations = list(
            db.scalars(
                select(ResultCitation).where(
                    ResultCitation.result_id == result.id
                )
            ).all()
        )

        assert len(citations) == 1
        assert citations[0].result_id == result.id
        assert citations[0].evidence_id == evidence.id

        contradictions = list(
            db.scalars(
                select(Contradiction).where(
                    Contradiction.result_id == result.id
                )
            ).all()
        )

        assert contradictions == []

    finally:
        db.rollback()

        if investigation is not None:
            persisted_investigation = db.get(
                Investigation,
                investigation.id,
            )

            if persisted_investigation is not None:
                db.delete(persisted_investigation)
                db.commit()

        db.close()

def test_retrieval_failure_marks_investigation_failed():
    db = SessionLocal()
    investigation = None

    class FailingRetriever:
        def retrieve_hybrid(self, **kwargs):
            raise RuntimeError("Simulated retrieval failure")

    try:
        investigation = Investigation(
            id=uuid4(),
            title="Retrieval Failure Test",
            description="Verifies failure handling during retrieval.",
            status=InvestigationStatus.PENDING,
        )

        db.add(investigation)
        db.flush()

        claim = Claim(
            id=uuid4(),
            investigation_id=investigation.id,
            text=CLAIM_TEXT,
            scope="Production refund API",
            as_of=AS_OF,
            status=ClaimStatus.PENDING,
        )

        db.add(claim)
        db.commit()

        service = InvestigationService(
            db=db,
            verifier=FakeVerifier(),
            retriever=FailingRetriever(),
        )

        with pytest.raises(
            RuntimeError,
            match="Simulated retrieval failure",
        ):
            service.run(investigation.id)

        db.expire_all()

        persisted_investigation = db.get(
            Investigation,
            investigation.id,
        )
        persisted_claim = db.get(Claim, claim.id)

        assert persisted_investigation.status == InvestigationStatus.FAILED
        assert persisted_claim.status == ClaimStatus.FAILED

        result = db.scalar(
            select(InvestigationResult).where(
                InvestigationResult.claim_id == claim.id
            )
        )

        assert result is None

    finally:
        db.rollback()

        if investigation is not None:
            persisted_investigation = db.get(
                Investigation,
                investigation.id,
            )

            if persisted_investigation is not None:
                db.delete(persisted_investigation)
                db.commit()

        db.close()

def test_concurrent_execution_rejects_second_run(monkeypatch):
    first_run_started = Event()
    release_first_run = Event()

    investigation_id = uuid4()
    first_error = []

    # Create an investigation with one claim.
    db = SessionLocal()

    try:
        investigation = Investigation(
            id=investigation_id,
            title="Concurrency Integration Test",
            description="Tests concurrent execution protection.",
            status=InvestigationStatus.PENDING,
        )

        db.add(investigation)
        db.flush()

        claim = Claim(
            id=uuid4(),
            investigation_id=investigation_id,
            text=CLAIM_TEXT,
            scope="Production refund API",
            as_of=AS_OF,
            status=ClaimStatus.PENDING,
        )

        db.add(claim)
        db.commit()

    finally:
        db.close()

    # Pause the first execution during claim processing.
    def blocking_process_claim(self, claim):
        first_run_started.set()

        if not release_first_run.wait(timeout=10):
            raise TimeoutError("First execution was not released")

    monkeypatch.setattr(
        InvestigationService,
        "_process_claim",
        blocking_process_claim,
    )

    def execute_first_run():
        session = SessionLocal()

        try:
            service = InvestigationService(
                db=session,
                verifier=FakeVerifier(),
                retriever=PostgreSQLEvidenceRetriever(session, embedding_service=FakeQueryEmbeddingService()),
            )

            service.run(investigation_id)

        except Exception as exc:
            first_error.append(exc)

        finally:
            session.close()

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first_future = executor.submit(execute_first_run)

            # Wait until the first execution reaches claim processing.
            assert first_run_started.wait(timeout=10), (
                "First execution did not reach claim processing"
            )

            # Attempt a second execution using an independent session.
            second_db = SessionLocal()

            try:
                second_service = InvestigationService(
                    db=second_db,
                    verifier=FakeVerifier(),
                    retriever=PostgreSQLEvidenceRetriever(second_db, embedding_service=FakeQueryEmbeddingService()),
                )

                with pytest.raises(
                    InvestigationAlreadyRunningError,
                    match="Investigation is already running",
                ):
                    second_service.run(investigation_id)

            finally:
                second_db.close()
                release_first_run.set()

            first_future.result(timeout=15)

        # The first execution must not have failed.
        assert first_error == []

        # Verify the final persisted state.
        verification_db = SessionLocal()

        try:
            persisted = verification_db.get(
                Investigation,
                investigation_id,
            )

            assert persisted is not None
            assert persisted.status == InvestigationStatus.COMPLETED

        finally:
            verification_db.close()

    finally:
        # Prevent a blocked worker if an assertion fails.
        release_first_run.set()

        cleanup_db = SessionLocal()

        try:
            persisted = cleanup_db.get(
                Investigation,
                investigation_id,
            )

            if persisted is not None:
                cleanup_db.delete(persisted)
                cleanup_db.commit()

        finally:
            cleanup_db.close()

def test_postgres_for_update_blocks_second_transaction(monkeypatch):
    first_lock_acquired = Event()
    release_first_transaction = Event()
    second_lock_acquired = Event()

    investigation_id = uuid4()

    # Create a test investigation.
    setup_db = SessionLocal()
    try:
        investigation = Investigation(
            id=investigation_id,
            title="PostgreSQL Row Lock Test",
            description="Tests SELECT FOR UPDATE behavior.",
            status=InvestigationStatus.PENDING,
        )
        setup_db.add(investigation)
        setup_db.commit()
    finally:
        setup_db.close()

    def first_transaction():
        db = SessionLocal()
        try:
            investigation = db.scalar(
                select(Investigation)
                .where(Investigation.id == investigation_id)
                .with_for_update()
            )

            assert investigation is not None
            first_lock_acquired.set()

            if not release_first_transaction.wait(timeout=10):
                raise TimeoutError("First transaction was not released")

            investigation.status = InvestigationStatus.RUNNING
            db.commit()
        finally:
            db.close()

    def second_transaction():
        db = SessionLocal()
        try:
            investigation = db.scalar(
                select(Investigation)
                .where(Investigation.id == investigation_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            assert investigation is not None
            second_lock_acquired.set()

            observed_status = investigation.status
            db.commit()

            return observed_status
        finally:
            db.close()

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first_future = executor.submit(first_transaction)

            assert first_lock_acquired.wait(timeout=5), (
                "First transaction did not acquire the row lock"
            )

            second_future = executor.submit(second_transaction)

            # The second transaction should remain blocked.
            assert not second_lock_acquired.wait(timeout=0.5), (
                "Second transaction acquired the row lock too early"
            )

            # Release the first transaction.
            release_first_transaction.set()
            first_future.result(timeout=10)

            assert second_lock_acquired.wait(timeout=5), (
                "Second transaction did not acquire the row lock"
            )

            observed_status = second_future.result(timeout=5)

        assert observed_status == InvestigationStatus.RUNNING

    finally:
        release_first_transaction.set()

        cleanup_db = SessionLocal()
        try:
            investigation = cleanup_db.get(
                Investigation,
                investigation_id,
            )
            if investigation is not None:
                cleanup_db.delete(investigation)
                cleanup_db.commit()
        finally:
            cleanup_db.close()


    
def test_uploaded_document_chunk_flows_into_investigation_result(
    monkeypatch,
):
    db = SessionLocal()
    investigation = None
    document = None

    try:
        owner = User(
            email=f"{uuid4()}@workflow-test.com",
            hashed_password="test-hash",
            is_active=True,
        )
        db.add(owner)
        db.flush()

        investigation = Investigation(
            user_id=owner.id,
            title="Uploaded Document Workflow Test",
            description="Tests automatic document evidence admission.",
            status=InvestigationStatus.PENDING,
        )
        db.add(investigation)
        db.flush()

        claim = Claim(
            investigation_id=investigation.id,
            text="The maximum refund amount is ₹50,000.",
            scope="Production refund API",
            as_of=AS_OF,
            status=ClaimStatus.PENDING,
        )
        db.add(claim)
        db.flush()

        document = Document(
            user_id=owner.id,
            name="Refund Policy.pdf",
        )
        db.add(document)
        db.flush()

        version = DocumentVersion(
            document_id=document.id,
            version_number=1,
            original_filename="refund-policy.pdf",
            content_type="application/pdf",
            size_bytes=1024,
            sha256=uuid4().hex + uuid4().hex,
            storage_key=f"workflow-tests/{uuid4()}.pdf",
            processing_status=DocumentProcessingStatus.COMPLETED.value,
        )
        db.add(version)
        db.flush()

        chunk = DocumentChunk(
            document_version_id=version.id,
            chunk_index=0,
            content=(
                "The maximum refund amount is ₹25,000 per transaction. "
                "Refund requests above ₹25,000 are not supported."
            ),
            embedding=make_test_embedding(),
            page_number=3,
            char_start=100,
            char_end=220,
            token_count=20,
        )
        db.add(chunk)
        db.flush()

        db.add(
            InvestigationDocument(
                investigation_id=investigation.id,
                document_version_id=version.id,
            )
        )
        db.commit()

        # Use deterministic embeddings while retaining real PostgreSQL
        # vector and lexical retrieval.
        retriever = PostgreSQLEvidenceRetriever(db, embedding_service=FakeQueryEmbeddingService())
        retriever.embedding_service = FakeQueryEmbeddingService()

        verifier = FakeVerifier()

        service = InvestigationService(
            db=db,
            verifier=verifier,
            retriever=retriever,
            reranker=FakeReranker(),
            evidence_admission_service=EvidenceAdmissionService(db),
        )

        service.run(investigation.id)

        db.expire_all()

        # The uploaded chunk must have been admitted as Evidence.
        admitted_evidence = db.query(Evidence).filter(
            Evidence.claim_id == claim.id,
            Evidence.source_chunk_id == chunk.id,
        ).one()

        assert admitted_evidence.source_type == "uploaded_document"
        assert admitted_evidence.content == chunk.content
        assert admitted_evidence.title == document.name

        # The investigation must have persisted its result.
        result = db.query(InvestigationResult).filter(
            InvestigationResult.claim_id == claim.id,
        ).one()

        assert result.verdict.value == "contradicted"
        assert result.confidence == 0.95

        # The result citation must reference the admitted Evidence.
        citation = db.query(ResultCitation).filter(
            ResultCitation.result_id == result.id,
            ResultCitation.evidence_id == admitted_evidence.id,
        ).one()

        assert citation.evidence_id == admitted_evidence.id

        # The verifier must have received the admitted Evidence.
        assert verifier.calls == 1

    finally:
        db.rollback()

        if investigation is not None:
            persisted_investigation = db.get(
                Investigation,
                investigation.id,
            )
            if persisted_investigation is not None:
                db.delete(persisted_investigation)

        if document is not None:
            persisted_document = db.get(Document, document.id)
            if persisted_document is not None:
                db.delete(persisted_document)

        db.commit()
        db.close()
        

def create_failure_test_case(db, *, with_uploaded_chunk=False):
    """Create an investigation, claim, and optional uploaded evidence chunk."""
    owner = None
    document = None

    if with_uploaded_chunk:
        owner = User(
            email=f"{uuid4()}@failure-test.com",
            hashed_password="test-hash",
            is_active=True,
        )
        db.add(owner)
        db.flush()

    investigation = Investigation(
        user_id=owner.id if owner else None,
        title="Failure Injection Test",
        description="Tests workflow failure handling.",
        status=InvestigationStatus.PENDING,
    )
    db.add(investigation)
    db.flush()

    claim = Claim(
        investigation_id=investigation.id,
        text=CLAIM_TEXT,
        scope="Production refund API",
        as_of=AS_OF,
        status=ClaimStatus.PENDING,
    )
    db.add(claim)
    db.flush()

    if with_uploaded_chunk:
        document = Document(
            user_id=owner.id,
            name="Failure Test Refund Policy.pdf",
        )
        db.add(document)
        db.flush()

        version = DocumentVersion(
            document_id=document.id,
            version_number=1,
            original_filename="failure-test-refund-policy.pdf",
            content_type="application/pdf",
            size_bytes=1024,
            sha256=uuid4().hex + uuid4().hex,
            storage_key=f"failure-tests/{uuid4()}.pdf",
            processing_status=DocumentProcessingStatus.COMPLETED.value,
        )
        db.add(version)
        db.flush()

        chunk = DocumentChunk(
            document_version_id=version.id,
            chunk_index=0,
            content=EVIDENCE_CONTENT,
            embedding=make_test_embedding(),
            page_number=1,
            char_start=0,
            char_end=len(EVIDENCE_CONTENT),
            token_count=20,
        )
        db.add(chunk)
        db.flush()

        db.add(
            InvestigationDocument(
                investigation_id=investigation.id,
                document_version_id=version.id,
            )
        )

    else:
        evidence = Evidence(
            id=uuid4(),
            claim_id=claim.id,
            source_type="official_documentation",
            title="Refund Maximum Parameter",
            content=EVIDENCE_CONTENT,
            source_url="https://example.com/refunds",
            published_at=datetime(2026, 9, 20, tzinfo=timezone.utc),
            observed_at=datetime(2026, 9, 20, tzinfo=timezone.utc),
            authority="official",
            embedding=make_test_embedding(),
        )
        db.add(evidence)

    db.commit()

    return investigation, claim, document


def assert_failed_investigation(db, investigation_id, claim_id):
    """Assert that a failed workflow leaves no persisted result."""
    db.rollback()
    db.expire_all()

    investigation = db.get(Investigation, investigation_id)
    claim = db.get(Claim, claim_id)

    assert investigation is not None
    assert investigation.status == InvestigationStatus.FAILED

    assert claim is not None
    assert claim.status == ClaimStatus.FAILED

    result = db.scalar(
        select(InvestigationResult).where(
            InvestigationResult.claim_id == claim_id
        )
    )
    assert result is None


def test_reranking_failure_marks_investigation_failed():
    db = SessionLocal()
    investigation = None

    class FailingReranker:
        def rerank(self, *, query, results, top_k=10):
            raise RuntimeError("Simulated reranking failure")

    try:
        investigation, claim, document = create_failure_test_case(
            db,
            with_uploaded_chunk=True,
        )

        retriever = PostgreSQLEvidenceRetriever(db, embedding_service=FakeQueryEmbeddingService())
        retriever.embedding_service = FakeQueryEmbeddingService()

        service = InvestigationService(
            db=db,
            verifier=FakeVerifier(),
            retriever=retriever,
            reranker=FailingReranker(),
            evidence_admission_service=EvidenceAdmissionService(db),
        )

        with pytest.raises(
            RuntimeError,
            match="Simulated reranking failure",
        ):
            service.run(investigation.id)

        assert_failed_investigation(
            db,
            investigation.id,
            claim.id,
        )

    finally:
        db.rollback()

        if investigation is not None:
            persisted = db.get(Investigation, investigation.id)
            if persisted is not None:
                db.delete(persisted)
                db.commit()

        db.close()


def test_evidence_admission_failure_marks_investigation_failed():
    db = SessionLocal()
    investigation = None

    class FailingAdmissionService:
        def admit(self, **kwargs):
            raise RuntimeError("Simulated evidence admission failure")

    try:
        investigation, claim, document = create_failure_test_case(
            db,
            with_uploaded_chunk=True,
        )

        retriever = PostgreSQLEvidenceRetriever(db, embedding_service=FakeQueryEmbeddingService())
        retriever.embedding_service = FakeQueryEmbeddingService()

        service = InvestigationService(
            db=db,
            verifier=FakeVerifier(),
            retriever=retriever,
            reranker=FakeReranker(),
            evidence_admission_service=FailingAdmissionService(),
        )

        with pytest.raises(
            RuntimeError,
            match="Simulated evidence admission failure",
        ):
            service.run(investigation.id)

        assert_failed_investigation(
            db,
            investigation.id,
            claim.id,
        )

        admitted_count = db.scalar(
            select(Evidence.id).where(
                Evidence.claim_id == claim.id,
                Evidence.source_chunk_id.is_not(None),
            )
        )
        assert admitted_count is None

    finally:
        db.rollback()

        if investigation is not None:
            persisted = db.get(Investigation, investigation.id)
            if persisted is not None:
                db.delete(persisted)
                db.commit()

        db.close()


def test_analysis_failure_rolls_back_admitted_evidence():
    db = SessionLocal()
    investigation = None

    class FailingAnalysisService:
        def analyze(self, evidence, *, as_of):
            raise RuntimeError("Simulated analysis failure")

    try:
        investigation, claim, document = create_failure_test_case(
            db,
            with_uploaded_chunk=True,
        )

        retriever = PostgreSQLEvidenceRetriever(db, embedding_service=FakeQueryEmbeddingService())
        retriever.embedding_service = FakeQueryEmbeddingService()

        service = InvestigationService(
            db=db,
            verifier=FakeVerifier(),
            retriever=retriever,
            reranker=FakeReranker(),
            evidence_admission_service=EvidenceAdmissionService(db),
            analysis_service=FailingAnalysisService(),
        )

        with pytest.raises(
            RuntimeError,
            match="Simulated analysis failure",
        ):
            service.run(investigation.id)

        assert_failed_investigation(
            db,
            investigation.id,
            claim.id,
        )

        # Evidence admission happened before analysis.
        # The failed workflow must roll it back.
        admitted_count = db.scalar(
            select(Evidence.id).where(
                Evidence.claim_id == claim.id,
                Evidence.source_chunk_id.is_not(None),
            )
        )
        assert admitted_count is None

    finally:
        db.rollback()

        if investigation is not None:
            persisted = db.get(Investigation, investigation.id)
            if persisted is not None:
                db.delete(persisted)
                db.commit()

        db.close()


def test_verification_failure_marks_investigation_failed():
    db = SessionLocal()
    investigation = None

    class FailingVerifier:
        def verify(self, *, claim, evidence):
            raise RuntimeError("Simulated verification failure")

    try:
        investigation, claim, document = create_failure_test_case(db)

        service = InvestigationService(
            db=db,
            verifier=FailingVerifier(),
            retriever=PostgreSQLEvidenceRetriever(db, embedding_service=FakeQueryEmbeddingService()),
        )

        with pytest.raises(
            RuntimeError,
            match="Simulated verification failure",
        ):
            service.run(investigation.id)

        assert_failed_investigation(
            db,
            investigation.id,
            claim.id,
        )

    finally:
        db.rollback()

        if investigation is not None:
            persisted = db.get(Investigation, investigation.id)
            if persisted is not None:
                db.delete(persisted)
                db.commit()

        db.close()

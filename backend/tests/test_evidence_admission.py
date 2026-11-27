from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.enums import DocumentProcessingStatus
from backend.app.db.session import SessionLocal
from backend.app.models.claim import Claim
from backend.app.models.document import Document
from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.document_version import DocumentVersion
from backend.app.models.evidence import Evidence
from backend.app.models.investigation import Investigation
from backend.app.models.investigation_document import InvestigationDocument
from backend.app.models.user import User
from backend.app.services.evidence_admission_service import (
    EvidenceAdmissionService,
)


@pytest.fixture
def db():
    session = SessionLocal()

    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def admission_dataset(db: Session):
    owner = User(
        email=f"{uuid4()}@admission-test.com",
        hashed_password="test-hash",
        is_active=True,
    )
    db.add(owner)
    db.flush()

    investigation = Investigation(
        user_id=owner.id,
        title="Evidence Admission Test",
    )
    db.add(investigation)
    db.flush()

    claim = Claim(
        investigation_id=investigation.id,
        text="The policy allows refunds within thirty days.",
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
        storage_key=f"admission-tests/{uuid4()}.pdf",
        processing_status=DocumentProcessingStatus.COMPLETED.value,
    )
    db.add(version)
    db.flush()

    db.add(
        InvestigationDocument(
            investigation_id=investigation.id,
            document_version_id=version.id,
        )
    )

    chunk = DocumentChunk(
        document_version_id=version.id,
        chunk_index=0,
        content="Eligible customers may receive refunds within thirty days.",
        embedding=[1.0] + [0.0] * 767,
        page_number=4,
        char_start=100,
        char_end=160,
        token_count=10,
    )
    db.add(chunk)
    db.flush()

    return {
        "owner": owner,
        "investigation": investigation,
        "claim": claim,
        "document": document,
        "version": version,
        "chunk": chunk,
    }


def test_admits_accepted_chunk_with_provenance(
    db: Session,
    admission_dataset,
):
    data = admission_dataset
    service = EvidenceAdmissionService(db)

    admitted = service.admit(
        claim_id=data["claim"].id,
        investigation_id=data["investigation"].id,
        accepted_chunk_ids=[data["chunk"].id],
    )

    assert len(admitted) == 1

    evidence = admitted[0]

    assert evidence.claim_id == data["claim"].id
    assert evidence.source_chunk_id == data["chunk"].id
    assert evidence.source_type == "uploaded_document"
    assert evidence.title == "Refund Policy.pdf"
    assert evidence.content == data["chunk"].content
    assert evidence.embedding == data["chunk"].embedding

    assert evidence.source_url is None
    assert evidence.published_at is None
    assert evidence.observed_at is None
    assert evidence.valid_from is None
    assert evidence.valid_to is None
    assert evidence.authority is None

    assert evidence.id is not None


def test_admission_is_idempotent(
    db: Session,
    admission_dataset,
):
    data = admission_dataset
    service = EvidenceAdmissionService(db)

    first = service.admit(
        claim_id=data["claim"].id,
        investigation_id=data["investigation"].id,
        accepted_chunk_ids=[data["chunk"].id],
    )

    second = service.admit(
        claim_id=data["claim"].id,
        investigation_id=data["investigation"].id,
        accepted_chunk_ids=[data["chunk"].id, data["chunk"].id],
    )

    assert len(first) == 1
    assert len(second) == 1
    assert first[0].id == second[0].id

    count = db.scalar(
        select(Evidence.id).where(
            Evidence.claim_id == data["claim"].id,
            Evidence.source_chunk_id == data["chunk"].id,
        )
    )

    assert count == first[0].id


def test_admission_rejects_claim_from_another_investigation(
    db: Session,
    admission_dataset,
):
    data = admission_dataset
    other_investigation = Investigation(
        user_id=data["owner"].id,
        title="Another Investigation",
    )
    db.add(other_investigation)
    db.flush()

    service = EvidenceAdmissionService(db)

    with pytest.raises(ValueError, match="does not belong"):
        service.admit(
            claim_id=data["claim"].id,
            investigation_id=other_investigation.id,
            accepted_chunk_ids=[data["chunk"].id],
        )


def test_admission_rejects_unlinked_or_unknown_chunk(
    db: Session,
    admission_dataset,
):
    data = admission_dataset
    service = EvidenceAdmissionService(db)

    with pytest.raises(ValueError, match="unavailable"):
        service.admit(
            claim_id=data["claim"].id,
            investigation_id=data["investigation"].id,
            accepted_chunk_ids=[uuid4()],
        )


def test_admission_rejects_incomplete_document_version(
    db: Session,
    admission_dataset,
):
    data = admission_dataset

    pending_version = DocumentVersion(
        document_id=data["document"].id,
        version_number=2,
        original_filename="refund-policy-v2.pdf",
        content_type="application/pdf",
        size_bytes=1024,
        sha256=uuid4().hex + uuid4().hex,
        storage_key=f"admission-tests/{uuid4()}.pdf",
        processing_status=DocumentProcessingStatus.PENDING.value,
    )
    db.add(pending_version)
    db.flush()

    db.add(
        InvestigationDocument(
            investigation_id=data["investigation"].id,
            document_version_id=pending_version.id,
        )
    )

    pending_chunk = DocumentChunk(
        document_version_id=pending_version.id,
        chunk_index=0,
        content="This document has not completed processing.",
    )
    db.add(pending_chunk)
    db.flush()

    service = EvidenceAdmissionService(db)

    with pytest.raises(ValueError, match="unavailable"):
        service.admit(
            claim_id=data["claim"].id,
            investigation_id=data["investigation"].id,
            accepted_chunk_ids=[pending_chunk.id],
        )


def test_admission_rejects_foreign_owned_document(
    db: Session,
    admission_dataset,
):
    data = admission_dataset

    foreign_owner = User(
        email=f"{uuid4()}@admission-test.com",
        hashed_password="test-hash",
        is_active=True,
    )
    db.add(foreign_owner)
    db.flush()

    foreign_document = Document(
        user_id=foreign_owner.id,
        name="Foreign Document.pdf",
    )
    db.add(foreign_document)
    db.flush()

    foreign_version = DocumentVersion(
        document_id=foreign_document.id,
        version_number=1,
        original_filename="foreign-document.pdf",
        content_type="application/pdf",
        size_bytes=1024,
        sha256=uuid4().hex + uuid4().hex,
        storage_key=f"admission-tests/{uuid4()}.pdf",
        processing_status=DocumentProcessingStatus.COMPLETED.value,
    )
    db.add(foreign_version)
    db.flush()

    db.add(
        InvestigationDocument(
            investigation_id=data["investigation"].id,
            document_version_id=foreign_version.id,
        )
    )

    foreign_chunk = DocumentChunk(
        document_version_id=foreign_version.id,
        chunk_index=0,
        content="This document belongs to another user.",
    )
    db.add(foreign_chunk)
    db.flush()

    service = EvidenceAdmissionService(db)

    with pytest.raises(ValueError, match="unavailable"):
        service.admit(
            claim_id=data["claim"].id,
            investigation_id=data["investigation"].id,
            accepted_chunk_ids=[foreign_chunk.id],
        )


def test_admission_batch_is_all_or_nothing(
    db: Session,
    admission_dataset,
):
    data = admission_dataset
    service = EvidenceAdmissionService(db)

    with pytest.raises(ValueError):
        service.admit(
            claim_id=data["claim"].id,
            investigation_id=data["investigation"].id,
            accepted_chunk_ids=[
                data["chunk"].id,
                uuid4(),
            ],
        )

    admitted_count = db.scalar(
        select(Evidence.id).where(
            Evidence.claim_id == data["claim"].id,
            Evidence.source_chunk_id == data["chunk"].id,
        )
    )

    assert admitted_count is None


def test_empty_admission_returns_empty_list(
    db: Session,
    admission_dataset,
):
    data = admission_dataset
    service = EvidenceAdmissionService(db)

    admitted = service.admit(
        claim_id=data["claim"].id,
        investigation_id=data["investigation"].id,
        accepted_chunk_ids=[],
    )

    assert admitted == []
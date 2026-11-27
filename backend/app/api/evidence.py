
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_current_user,
    get_owned_claim,
    get_owned_evidence,
)
from backend.app.db.session import get_db
from backend.app.models.evidence import Evidence
from backend.app.models.user import User
from backend.app.schemas.evidence import EvidenceCreate, EvidenceResponse
from backend.app.services.embedding_service import EmbeddingService


router = APIRouter(
    prefix="/claims/{claim_id}/evidence",
    tags=["evidence"],
)


@router.post(
    "/",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_evidence(
    claim_id: UUID,
    payload: EvidenceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EvidenceResponse:
    get_owned_claim(db, claim_id, current_user.id)

    embedding = EmbeddingService().embed_document(
        title=payload.title,
        content=payload.content,
    )

    evidence = Evidence(
        claim_id=claim_id,
        source_type=payload.source_type,
        title=payload.title,
        content=payload.content,
        source_url=payload.source_url,
        published_at=payload.published_at,
        observed_at=payload.observed_at,
        authority=payload.authority,
        embedding=embedding,
    )

    db.add(evidence)
    db.commit()
    db.refresh(evidence)

    return evidence


@router.get("/", response_model=list[EvidenceResponse])
def list_evidence(
    claim_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Evidence]:
    get_owned_claim(db, claim_id, current_user.id)

    statement = (
        select(Evidence)
        .where(Evidence.claim_id == claim_id)
        .order_by(Evidence.created_at.desc())
    )

    return list(db.scalars(statement).all())


@router.get("/{evidence_id}", response_model=EvidenceResponse)
def get_evidence(
    claim_id: UUID,
    evidence_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EvidenceResponse:
    return get_owned_evidence(
        db,
        claim_id,
        evidence_id,
        current_user.id,
    )


@router.delete(
    "/{evidence_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_evidence(
    claim_id: UUID,
    evidence_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    evidence = get_owned_evidence(
        db,
        claim_id,
        evidence_id,
        current_user.id,
    )

    db.delete(evidence)
    db.commit()

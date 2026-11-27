
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_current_user,
    get_owned_claim,
    get_owned_result,
    get_owned_citation,
    get_owned_evidence,
)
from backend.app.db.session import get_db
from backend.app.models.result_citation import ResultCitation
from backend.app.models.user import User
from backend.app.schemas.result_citation import (
    ResultCitationCreate,
    ResultCitationResponse,
)


router = APIRouter(
    prefix="/claims/{claim_id}/result/{result_id}/citations",
    tags=["result-citations"],
)


@router.post(
    "/",
    response_model=ResultCitationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_result_citation(
    claim_id: UUID,
    result_id: UUID,
    payload: ResultCitationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ResultCitationResponse:
    get_owned_claim(db, claim_id, current_user.id)
    get_owned_result(db, claim_id, result_id, current_user.id)
    get_owned_evidence(
        db,
        claim_id,
        payload.evidence_id,
        current_user.id,
    )

    existing = db.scalar(
        select(ResultCitation).where(
            ResultCitation.result_id == result_id,
            ResultCitation.evidence_id == payload.evidence_id,
        )
    )

    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evidence is already cited by this result",
        )

    citation = ResultCitation(
        result_id=result_id,
        evidence_id=payload.evidence_id,
    )

    db.add(citation)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evidence is already cited by this result",
        )

    db.refresh(citation)
    return citation


@router.get("/", response_model=list[ResultCitationResponse])
def list_result_citations(
    claim_id: UUID,
    result_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ResultCitation]:
    get_owned_result(db, claim_id, result_id, current_user.id)

    statement = (
        select(ResultCitation)
        .where(ResultCitation.result_id == result_id)
        .order_by(ResultCitation.created_at.asc())
    )

    return list(db.scalars(statement).all())


@router.delete(
    "/{citation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_result_citation(
    claim_id: UUID,
    result_id: UUID,
    citation_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    citation = get_owned_citation(
        db,
        claim_id,
        result_id,
        citation_id,
        current_user.id,
    )

    db.delete(citation)
    db.commit()

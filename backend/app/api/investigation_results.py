
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_current_user,
    get_owned_claim,
    get_owned_result,
)
from backend.app.db.session import get_db
from backend.app.models.investigation_result import InvestigationResult
from backend.app.models.user import User
from backend.app.schemas.investigation_result import (
    InvestigationResultCreate,
    InvestigationResultResponse,
)


router = APIRouter(
    prefix="/claims/{claim_id}/result",
    tags=["investigation-results"],
)


@router.post(
    "/",
    response_model=InvestigationResultResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_investigation_result(
    claim_id: UUID,
    payload: InvestigationResultCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InvestigationResultResponse:
    get_owned_claim(db, claim_id, current_user.id)

    existing_result = db.scalar(
        select(InvestigationResult).where(
            InvestigationResult.claim_id == claim_id
        )
    )

    if existing_result is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Investigation result already exists for this claim",
        )

    result = InvestigationResult(
        claim_id=claim_id,
        verdict=payload.verdict,
        explanation=payload.explanation,
        confidence=payload.confidence,
    )

    db.add(result)
    db.commit()
    db.refresh(result)

    return result


@router.get("/", response_model=InvestigationResultResponse)
def get_investigation_result(
    claim_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InvestigationResultResponse:
    return get_owned_result(
        db,
        claim_id,
        result_id=None,
        user_id=current_user.id,
    )

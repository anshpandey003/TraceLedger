
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_current_user,
    get_owned_investigation,
)
from backend.app.db.session import get_db
from backend.app.models.user import User
from backend.app.retrieval.postgres import PostgreSQLEvidenceRetriever
from backend.app.services.gemini_verifier import GeminiVerifier
from backend.app.services.investigation_service import (
    InvestigationAlreadyRunningError,
    InvestigationNotFoundError,
    InvestigationService,
)


router = APIRouter(
    prefix="/investigations",
    tags=["investigation-runs"],
)


@router.post("/{investigation_id}/run")
def run_investigation(
    investigation_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    existing_investigation = get_owned_investigation(
        db,
        investigation_id,
        current_user.id,
    )

    was_already_completed = (
        existing_investigation.status.value == "completed"
    )

    service = InvestigationService(
        db=db,
        verifier=GeminiVerifier(),
        retriever=PostgreSQLEvidenceRetriever(db),
    )

    try:
        investigation = service.run(investigation_id)

    except InvestigationNotFoundError as exc:
        raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=str(exc),
    ) from exc

    except InvestigationAlreadyRunningError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return {
        "id": str(investigation.id),
        "status": investigation.status.value,
        "message": (
            "Investigation was already completed."
            if was_already_completed
            else "Investigation completed successfully."
        ),
    }

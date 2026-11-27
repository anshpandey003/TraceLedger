
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.app.models.document import Document
from backend.app.core.security import decode_access_token
from backend.app.db.session import get_db
from backend.app.models.claim import Claim
from backend.app.models.evidence import Evidence
from backend.app.models.investigation import Investigation
from backend.app.models.investigation_result import InvestigationResult
from backend.app.models.result_citation import ResultCitation
from backend.app.models.user import User


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def unauthorized_exception() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def not_found(resource: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"{resource} not found",
    )


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    try:
        payload = decode_access_token(token)
        subject = payload.get("sub")

        if not subject:
            raise unauthorized_exception()

        user_id = UUID(subject)

    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise unauthorized_exception()

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise unauthorized_exception()

    return user


def get_owned_investigation(
    db: Session,
    investigation_id: UUID,
    user_id: UUID,
) -> Investigation:
    investigation = db.scalar(
        select(Investigation).where(
            Investigation.id == investigation_id,
            Investigation.user_id == user_id,
        )
    )

    if investigation is None:
        raise not_found("Investigation")

    return investigation


def get_owned_claim(
    db: Session,
    claim_id: UUID,
    user_id: UUID,
) -> Claim:
    claim = db.scalar(
        select(Claim)
        .join(
            Investigation,
            Claim.investigation_id == Investigation.id,
        )
        .where(
            Claim.id == claim_id,
            Investigation.user_id == user_id,
        )
    )

    if claim is None:
        raise not_found("Claim")

    return claim


def get_owned_evidence(
    db: Session,
    claim_id: UUID,
    evidence_id: UUID,
    user_id: UUID,
) -> Evidence:
    evidence = db.scalar(
        select(Evidence)
        .join(Claim, Evidence.claim_id == Claim.id)
        .join(
            Investigation,
            Claim.investigation_id == Investigation.id,
        )
        .where(
            Evidence.id == evidence_id,
            Evidence.claim_id == claim_id,
            Investigation.user_id == user_id,
        )
    )

    if evidence is None:
        raise not_found("Evidence")

    return evidence


def get_owned_result(
    db: Session,
    claim_id: UUID,
    result_id: UUID | None,
    user_id: UUID,
) -> InvestigationResult:
    statement = (
        select(InvestigationResult)
        .join(
            Claim,
            InvestigationResult.claim_id == Claim.id,
        )
        .join(
            Investigation,
            Claim.investigation_id == Investigation.id,
        )
        .where(
            InvestigationResult.claim_id == claim_id,
            Investigation.user_id == user_id,
        )
    )

    if result_id is not None:
        statement = statement.where(
            InvestigationResult.id == result_id,
        )

    result = db.scalar(statement)

    if result is None:
        raise not_found("Investigation result")

    return result


def get_owned_citation(
    db: Session,
    claim_id: UUID,
    result_id: UUID,
    citation_id: UUID,
    user_id: UUID,
) -> ResultCitation:
    citation = db.scalar(
        select(ResultCitation)
        .join(
            InvestigationResult,
            ResultCitation.result_id == InvestigationResult.id,
        )
        .join(
            Claim,
            InvestigationResult.claim_id == Claim.id,
        )
        .join(
            Investigation,
            Claim.investigation_id == Investigation.id,
        )
        .where(
            ResultCitation.id == citation_id,
            InvestigationResult.id == result_id,
            Claim.id == claim_id,
            Investigation.user_id == user_id,
        )
    )

    if citation is None:
        raise not_found("Result citation")

    return citation


def get_owned_document(
    db: Session,
    document_id: UUID,
    user_id: UUID,
) -> Document:
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id,
        )
    )

    if document is None:
        raise not_found("Document")

    return document

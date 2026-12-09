from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_current_user,
    get_owned_investigation,
)
from backend.app.core.enums import InvestigationStatus
from backend.app.db.session import get_db
from backend.app.models.document import Document
from backend.app.models.document_version import DocumentVersion
from backend.app.models.investigation_document import InvestigationDocument
from backend.app.models.user import User
from backend.app.schemas.investigation_document import (
    InvestigationDocumentAttachRequest,
    InvestigationDocumentResponse,
)


router = APIRouter(
    prefix="/investigations",
    tags=["investigation documents"],
)


def _ensure_not_running(investigation) -> None:
    if investigation.status == InvestigationStatus.RUNNING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Documents cannot be changed while the investigation is running.",
        )


def _serialize_link(link, version, document) -> InvestigationDocumentResponse:
    return InvestigationDocumentResponse(
        id=link.id,
        investigation_id=link.investigation_id,
        document_version_id=version.id,
        selected_at=link.selected_at,
        document_id=document.id,
        document_name=document.name,
        version_number=version.version_number,
        original_filename=version.original_filename,
        content_type=version.content_type,
        size_bytes=version.size_bytes,
        processing_status=version.processing_status,
        error_message=version.error_message,
        created_at=version.created_at,
        processed_at=version.processed_at,
    )


@router.get(
    "/{investigation_id}/documents",
    response_model=list[InvestigationDocumentResponse],
)
def list_investigation_documents(
    investigation_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[InvestigationDocumentResponse]:
    get_owned_investigation(
        db=db,
        investigation_id=investigation_id,
        user_id=current_user.id,
    )

    statement = (
        select(InvestigationDocument, DocumentVersion, Document)
        .join(
            DocumentVersion,
            InvestigationDocument.document_version_id == DocumentVersion.id,
        )
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            InvestigationDocument.investigation_id == investigation_id,
            Document.user_id == current_user.id,
        )
        .order_by(InvestigationDocument.selected_at.desc())
    )

    rows = db.execute(statement).all()
    return [
        _serialize_link(link, version, document)
        for link, version, document in rows
    ]


@router.post(
    "/{investigation_id}/documents",
    response_model=InvestigationDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
def attach_investigation_document(
    investigation_id: UUID,
    payload: InvestigationDocumentAttachRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InvestigationDocumentResponse:
    investigation = get_owned_investigation(
        db=db,
        investigation_id=investigation_id,
        user_id=current_user.id,
    )
    _ensure_not_running(investigation)

    version_statement = (
        select(DocumentVersion, Document)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            DocumentVersion.id == payload.document_version_id,
            Document.user_id == current_user.id,
        )
    )
    row = db.execute(version_statement).first()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found.",
        )

    version, document = row

    existing_statement = select(InvestigationDocument).where(
        InvestigationDocument.investigation_id == investigation_id,
        InvestigationDocument.document_version_id == version.id,
    )
    existing = db.scalars(existing_statement).first()

    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This document version is already attached to the investigation.",
        )

    link = InvestigationDocument(
        investigation_id=investigation_id,
        document_version_id=version.id,
    )
    db.add(link)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This document version is already attached to the investigation.",
        )

    db.refresh(link)
    return _serialize_link(link, version, document)


@router.delete(
    "/{investigation_id}/documents/{version_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def detach_investigation_document(
    investigation_id: UUID,
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    investigation = get_owned_investigation(
        db=db,
        investigation_id=investigation_id,
        user_id=current_user.id,
    )
    _ensure_not_running(investigation)

    statement = (
        select(InvestigationDocument)
        .join(
            DocumentVersion,
            InvestigationDocument.document_version_id == DocumentVersion.id,
        )
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            InvestigationDocument.investigation_id == investigation_id,
            InvestigationDocument.document_version_id == version_id,
            Document.user_id == current_user.id,
        )
    )
    link = db.scalars(statement).first()

    if link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attached document version not found.",
        )

    db.delete(link)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

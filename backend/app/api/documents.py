
import logging
from urllib.parse import quote
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.api.dependencies import (
    get_current_user,
    get_owned_document,
)
from backend.app.db.session import get_db
from backend.app.models.document import Document
from backend.app.models.document_version import DocumentVersion
from backend.app.models.investigation_document import InvestigationDocument
from backend.app.models.user import User
from backend.app.schemas.document import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentUploadResponse,
    DocumentVersionResponse,
)
from backend.app.services.document_ingestion import (
    DocumentIngestionError,
    DocumentIngestionService,
)
from backend.app.services.document_storage import DocumentStorageError


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

ingestion_service = DocumentIngestionService()


@router.post(
    "",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    response: Response,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    content = await file.read()

    try:
        document, upload_status, version_number = (
            ingestion_service.ingest_or_resolve(
                db,
                user_id=current_user.id,
                filename=file.filename or "",
                content_type=file.content_type or "application/octet-stream",
                content=content,
            )
        )
    except DocumentIngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    response.status_code = (
        status.HTTP_200_OK
        if upload_status == "duplicate"
        else status.HTTP_201_CREATED
    )

    return {
        "id": document.id,
        "name": document.name,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
        "upload_status": upload_status,
        "version_number": version_number,
    }


@router.get(
    "",
    response_model=DocumentListResponse,
)
def list_documents(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    filters = [Document.user_id == current_user.id]

    total = (
        db.scalar(
            select(func.count())
            .select_from(Document)
            .where(*filters)
        )
        or 0
    )

    documents = db.scalars(
        select(Document)
        .where(*filters)
        .order_by(
            Document.created_at.desc(),
            Document.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    return DocumentListResponse(
        items=documents,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
)
def get_document(
    document_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document = db.scalar(
        select(Document)
        .options(selectinload(Document.versions))
        .where(
            Document.id == document_id,
            Document.user_id == current_user.id,
        )
    )

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    return document


@router.post(
    "/{document_id}/versions",
    response_model=DocumentVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document_version(
    document_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document = get_owned_document(
        db,
        document_id=document_id,
        user_id=current_user.id,
    )

    content = await file.read()

    try:
        version = ingestion_service.add_version(
            db,
            user_id=current_user.id,
            document_id=document.id,
            filename=file.filename or "",
            content_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except DocumentIngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return version


@router.get(
    "/{document_id}/versions/{version_id}/content",
    response_class=Response,
)
def get_document_version_content(
    document_id: UUID,
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    version = db.scalar(
        select(DocumentVersion)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            Document.id == document_id,
            Document.user_id == current_user.id,
            DocumentVersion.id == version_id,
        )
    )

    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found.",
        )

    try:
        content = ingestion_service.storage.read(version.storage_key)
    except DocumentStorageError as exc:
        logger.exception("Unable to read document version content.")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored document content is unavailable.",
        ) from exc

    filename = quote(version.original_filename, safe="")
    return Response(
        content=content,
        media_type=version.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{filename}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.get(
    "/{document_id}/versions/{version_id}",
    response_model=DocumentVersionResponse,
)
def get_document_version(
    document_id: UUID,
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    version = db.scalar(
        select(DocumentVersion)
        .join(
            Document,
            DocumentVersion.document_id == Document.id,
        )
        .where(
            Document.id == document_id,
            Document.user_id == current_user.id,
            DocumentVersion.id == version_id,
        )
    )

    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found.",
        )

    return version


@router.post(
    "/{document_id}/versions/{version_id}/retry",
    response_model=DocumentVersionResponse,
)
def retry_document_version(
    document_id: UUID,
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    version = db.scalar(
        select(DocumentVersion)
        .join(
            Document,
            DocumentVersion.document_id == Document.id,
        )
        .where(
            Document.id == document_id,
            Document.user_id == current_user.id,
            DocumentVersion.id == version_id,
        )
    )

    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found.",
        )

    try:
        return ingestion_service.retry_version(
            db,
            user_id=current_user.id,
            version_id=version.id,
        )
    except DocumentIngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_document(
    document_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document = db.scalar(
        select(Document)
        .options(selectinload(Document.versions))
        .where(
            Document.id == document_id,
            Document.user_id == current_user.id,
        )
        .with_for_update()
    )

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    version_ids = [
        version.id for version in document.versions
    ]

    if version_ids:
        linked_version = db.scalar(
            select(InvestigationDocument.id)
            .where(
                InvestigationDocument.document_version_id.in_(
                    version_ids
                )
            )
            .limit(1)
        )

        if linked_version is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Cannot delete a document linked to an investigation."
                ),
            )

    storage_keys = [
        version.storage_key for version in document.versions
    ]

    try:
        db.delete(document)
        db.commit()

    except IntegrityError as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cannot delete this document because it is "
                "referenced by another resource."
            ),
        ) from exc

    except Exception:
        db.rollback()
        raise

    # Database deletion has committed. Clean up original files afterward.
    for storage_key in storage_keys:
        try:
            ingestion_service.storage.delete(storage_key)
        except DocumentStorageError:
            logger.exception(
                "Failed to delete document storage file after "
                "database deletion: %s",
                storage_key,
            )

    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
    )

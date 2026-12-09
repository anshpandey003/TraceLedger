
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from backend.app.core.enums import DocumentProcessingStatus


class DocumentVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    version_number: int
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    processing_status: DocumentProcessingStatus
    error_message: str | None
    created_at: datetime
    processed_at: datetime | None


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(DocumentResponse):
    upload_status: str
    version_number: int


class DocumentDetailResponse(DocumentResponse):
    versions: list[DocumentVersionResponse]


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int

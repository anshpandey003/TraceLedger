from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class InvestigationDocumentAttachRequest(BaseModel):
    document_version_id: UUID


class InvestigationDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    investigation_id: UUID
    document_version_id: UUID
    selected_at: datetime

    document_id: UUID
    document_name: str
    version_number: int
    original_filename: str
    content_type: str
    size_bytes: int
    processing_status: str
    error_message: str | None
    created_at: datetime
    processed_at: datetime | None

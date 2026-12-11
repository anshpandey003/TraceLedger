from __future__ import annotations

from backend.app.core.config import Settings, settings
from backend.app.services.document_storage import DocumentStorage
from backend.app.services.document_storage_protocol import (
    DocumentStorageProtocol,
)
from backend.app.services.supabase_document_storage import (
    SupabaseDocumentStorage,
)


def create_document_storage(
    config: Settings | None = None,
) -> DocumentStorageProtocol:
    """Create the configured document storage backend."""

    config = config or settings

    if config.document_storage_backend == "local":
        return DocumentStorage(config.local_document_storage_dir)

    if config.document_storage_backend == "supabase":
        if not config.supabase_url or not config.supabase_url.strip():
            raise ValueError(
                "SUPABASE_URL is required for Supabase storage."
            )

        if (
            not config.supabase_secret_key
            or not config.supabase_secret_key.strip()
        ):
            raise ValueError(
                "SUPABASE_SECRET_KEY is required "
                "for Supabase storage."
            )

        return SupabaseDocumentStorage(
            supabase_url=config.supabase_url,
            secret_key=config.supabase_secret_key,
            bucket=config.supabase_bucket,
        )

    raise ValueError("Unsupported document storage backend.")

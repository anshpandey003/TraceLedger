from pathlib import Path

import pytest

from backend.app.core.config import Settings
from backend.app.services.document_storage import DocumentStorage
from backend.app.services.document_storage_factory import (
    create_document_storage,
)
from backend.app.services.supabase_document_storage import (
    SupabaseDocumentStorage,
)


def make_settings(**overrides):
    values = {
        "jwt_secret_key": "test-jwt-secret",
        "gemini_api_key": "test-gemini-key",
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


def test_factory_creates_local_storage(tmp_path):
    config = make_settings(
        local_document_storage_dir=str(tmp_path / "documents")
    )

    storage = create_document_storage(config)

    assert isinstance(storage, DocumentStorage)
    assert Path(config.local_document_storage_dir).is_dir()


def test_factory_creates_supabase_storage():
    config = make_settings(
        document_storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_secret_key="test-service-role-key",
        supabase_bucket="documents",
    )

    storage = create_document_storage(config)

    assert isinstance(storage, SupabaseDocumentStorage)
    assert storage.base_url == "https://example.supabase.co"
    assert storage.bucket == "documents"


def test_supabase_requires_url():
    config = make_settings(
        document_storage_backend="supabase",
        supabase_secret_key="test-service-role-key",
    )

    with pytest.raises(ValueError, match="SUPABASE_URL"):
        create_document_storage(config)


def test_supabase_requires_secret_key():
    config = make_settings(
        document_storage_backend="supabase",
        supabase_url="https://example.supabase.co",
    )

    with pytest.raises(ValueError, match="SUPABASE_SECRET_KEY"):
        create_document_storage(config)

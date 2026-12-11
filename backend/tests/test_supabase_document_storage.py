import httpx
import pytest

from backend.app.services.document_storage import DocumentStorageError
from backend.app.services.supabase_document_storage import (
    SupabaseDocumentStorage,
)


@pytest.fixture
def storage():
    return SupabaseDocumentStorage(
        supabase_url="https://example.supabase.co",
        secret_key="test-secret",
        bucket="documents",
    )


def response(status_code=200, json_data=None, content=None):
    kwargs = {}

    if json_data is not None:
        kwargs["json"] = json_data
    else:
        kwargs["content"] = content if content is not None else b""

    return httpx.Response(
        status_code=status_code,
        **kwargs,
        request=httpx.Request("GET", "https://example.com"),
    )


def test_save_uploads_content_and_returns_key(storage, monkeypatch):
    calls = []

    def mock_post(url, **kwargs):
        calls.append((url, kwargs))
        return response()

    monkeypatch.setattr(httpx, "post", mock_post)

    key = storage.save(b"TraceLedger document")

    assert len(key) == 32
    assert all(char in "0123456789abcdef" for char in key)
    assert calls[0][0].endswith(f"/documents/{key}")
    assert calls[0][1]["content"] == b"TraceLedger document"
    assert calls[0][1]["headers"]["x-upsert"] == "false"
    assert calls[0][1]["headers"]["apikey"] == "test-secret"
    assert "Authorization" not in calls[0][1]["headers"]


def test_save_rejects_empty_content(storage, monkeypatch):
    def unexpected_call(*args, **kwargs):
        pytest.fail("HTTP request should not be made")

    monkeypatch.setattr(httpx, "post", unexpected_call)

    with pytest.raises(DocumentStorageError, match="empty file"):
        storage.save(b"")


def test_read_returns_downloaded_content(storage, monkeypatch):
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *args, **kwargs: response(content=b"document bytes"),
    )

    assert storage.read("a" * 32) == b"document bytes"


def test_read_missing_document_raises_error(storage, monkeypatch):
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *args, **kwargs: response(status_code=404),
    )

    with pytest.raises(DocumentStorageError, match="not found"):
        storage.read("a" * 32)


def test_delete_uses_supabase_remove_endpoint(storage, monkeypatch):
    calls = []

    def mock_delete(url, **kwargs):
        calls.append((url, kwargs))
        return response()

    monkeypatch.setattr(httpx, "request", lambda method, url, **kwargs: mock_delete(url, **kwargs) if method == "DELETE" else None)

    storage.delete("a" * 32)

    assert calls[0][0].endswith("/storage/v1/object/documents")
    assert calls[0][1]["json"] == {"prefixes": ["a" * 32]}


def test_exists_returns_true_for_exact_object(storage, monkeypatch):
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: response(
            json_data=[{"name": "a" * 32}]
        ),
    )

    assert storage.exists("a" * 32) is True


def test_exists_returns_false_for_missing_object(storage, monkeypatch):
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: response(json_data=[]),
    )

    assert storage.exists("a" * 32) is False


@pytest.mark.parametrize(
    "invalid_key",
    ["../secret", "/etc/passwd", "", "a" * 31, "a" * 33],
)
def test_invalid_keys_are_rejected(storage, invalid_key):
    with pytest.raises(DocumentStorageError, match="Invalid storage key"):
        storage.read(invalid_key)

    with pytest.raises(DocumentStorageError, match="Invalid storage key"):
        storage.delete(invalid_key)

    with pytest.raises(DocumentStorageError, match="Invalid storage key"):
        storage.exists(invalid_key)


def test_network_error_is_translated(storage, monkeypatch):
    def fail_request(*args, **kwargs):
        request = httpx.Request("GET", "https://example.com")
        raise httpx.ConnectError("connection failed", request=request)

    monkeypatch.setattr(httpx, "get", fail_request)

    with pytest.raises(
        DocumentStorageError,
        match="reach document storage",
    ):
        storage.read("a" * 32)

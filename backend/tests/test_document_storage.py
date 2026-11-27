
import pytest

from backend.app.services.document_storage import (
    DocumentStorage,
    DocumentStorageError,
)


@pytest.fixture
def storage(tmp_path):
    return DocumentStorage(tmp_path / "documents")


def test_save_returns_generated_storage_key(storage):
    key = storage.save(b"TraceLedger document")

    assert len(key) == 32
    assert all(char in "0123456789abcdef" for char in key)


def test_save_and_read_document(storage):
    content = b"TraceLedger original document"

    key = storage.save(content)

    assert storage.read(key) == content


def test_storage_key_is_not_original_filename(storage):
    key = storage.save(b"document")

    assert key != "original-document.pdf"


def test_saved_document_exists(storage):
    key = storage.save(b"document")

    assert storage.exists(key) is True


def test_deleted_document_no_longer_exists(storage):
    key = storage.save(b"document")

    storage.delete(key)

    assert storage.exists(key) is False


def test_delete_is_idempotent(storage):
    key = storage.save(b"document")

    storage.delete(key)
    storage.delete(key)

    assert storage.exists(key) is False


def test_read_missing_document_raises_error(storage):
    key = "a" * 32

    with pytest.raises(
        DocumentStorageError,
        match="not found",
    ):
        storage.read(key)


def test_empty_file_is_rejected(storage):
    with pytest.raises(
        DocumentStorageError,
        match="empty file",
    ):
        storage.save(b"")


@pytest.mark.parametrize(
    "invalid_key",
    [
        "../secret",
        "../../etc/passwd",
        "/etc/passwd",
        "document.pdf",
        "",
        "a" * 31,
        "a" * 33,
    ],
)
def test_invalid_storage_keys_are_rejected(storage, invalid_key):
    with pytest.raises(DocumentStorageError, match="Invalid storage key"):
        storage.read(invalid_key)


def test_storage_directory_is_created_automatically(tmp_path):
    directory = tmp_path / "nested" / "documents"

    DocumentStorage(directory)

    assert directory.is_dir()


def test_different_uploads_get_different_keys(storage):
    first = storage.save(b"first document")
    second = storage.save(b"second document")

    assert first != second
    assert storage.read(first) == b"first document"
    assert storage.read(second) == b"second document"


from collections.abc import Generator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.api import documents as documents_api
from backend.app.core.enums import DocumentProcessingStatus
from backend.app.core.security import create_access_token, hash_password
from backend.app.db.session import SessionLocal, get_db
from backend.app.main import app
from backend.app.models.document import Document
from backend.app.models.document_version import DocumentVersion
from backend.app.models.investigation import Investigation
from backend.app.models.investigation_document import InvestigationDocument
from backend.app.models.user import User
from backend.app.services.document_chunker import DocumentChunker
from backend.app.services.document_ingestion import DocumentIngestionService
from backend.app.services.document_storage import DocumentStorage


class FakeEmbeddingService:
    DIMENSIONS = 768

    def embed_document(self, document_name: str, text: str) -> list[float]:
        return [1.0] + [0.0] * (self.DIMENSIONS - 1)


class FailingEmbeddingService:
    DIMENSIONS = 768

    def embed_document(self, document_name: str, text: str) -> list[float]:
        raise RuntimeError("Simulated embedding failure")


@pytest.fixture
def db() -> Generator[Session, None, None]:
    session = SessionLocal()

    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def test_user(db: Session) -> User:
    user = User(
        email=f"{uuid4()}@traceledger-test.com",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


@pytest.fixture
def storage(tmp_path):
    return DocumentStorage(tmp_path / "documents")


@pytest.fixture
def ingestion_service(storage):
    return DocumentIngestionService(
        storage=storage,
        chunker=DocumentChunker(
            chunk_size=100,
            chunk_overlap=20,
        ),
        embedding_service=FakeEmbeddingService(),
    )


@pytest.fixture
def api_client(db: Session, test_user: User, ingestion_service, monkeypatch):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(
        documents_api,
        "ingestion_service",
        ingestion_service,
    )

    token = create_access_token(test_user.id)

    client = TestClient(
        app,
        headers={"Authorization": f"Bearer {token}"},
    )

    yield client

    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def cleanup_user_data(db: Session, test_user: User):
    yield

    db.rollback()

    # Remove investigations first because their document links
    # restrict deletion of linked document versions.
    investigations = (
        db.query(Investigation)
        .filter(Investigation.user_id == test_user.id)
        .all()
    )

    for investigation in investigations:
        db.delete(investigation)

    db.flush()

    persisted_user = db.get(User, test_user.id)

    if persisted_user is not None:
        db.delete(persisted_user)

    db.commit()


def upload_file(
    client: TestClient,
    filename: str = "traceledger-notes.txt",
    content: bytes | None = None,
):
    if content is None:
        content = (
            b"TraceLedger verifies claims using reliable evidence. "
            b"Every claim must be supported by traceable sources. "
        ) * 10

    return client.post(
        "/documents",
        files={
            "file": (
                filename,
                content,
                "text/plain",
            )
        },
    )


def test_upload_and_list_documents(
    api_client,
    db,
    test_user,
    cleanup_user_data,
):
    response = upload_file(api_client)

    assert response.status_code == 201

    uploaded = response.json()

    assert uploaded["name"] == "traceledger-notes.txt"
    assert "id" in uploaded

    document_id = uploaded["id"]

    list_response = api_client.get("/documents")

    assert list_response.status_code == 200

    payload = list_response.json()

    assert payload["total"] == 1
    assert payload["limit"] == 20
    assert payload["offset"] == 0
    assert len(payload["items"]) == 1
    assert payload["items"][0]["id"] == document_id

    # Internal storage details must never leak through the API.
    assert "storage_key" not in str(payload)



def test_upload_identical_content_returns_duplicate(
    api_client,
    cleanup_user_data,
):
    original = upload_file(api_client)
    assert original.status_code == 201
    original_payload = original.json()
    assert original_payload["upload_status"] == "document_created"
    assert original_payload["version_number"] == 1

    duplicate = upload_file(api_client)
    assert duplicate.status_code == 200
    duplicate_payload = duplicate.json()
    assert duplicate_payload["upload_status"] == "duplicate"
    assert duplicate_payload["id"] == original_payload["id"]
    assert duplicate_payload["version_number"] == 1

    assert api_client.get("/documents").json()["total"] == 1


def test_upload_same_content_with_different_filename_creates_document(
    api_client,
    cleanup_user_data,
):
    original = upload_file(api_client, filename="original.txt")
    assert original.status_code == 201

    separate = upload_file(api_client, filename="renamed-copy.txt")
    assert separate.status_code == 201
    payload = separate.json()
    assert payload["upload_status"] == "document_created"
    assert payload["version_number"] == 1
    assert payload["id"] != original.json()["id"]

    assert api_client.get("/documents").json()["total"] == 2


def test_upload_same_filename_with_changed_content_creates_version(
    api_client,
    cleanup_user_data,
):
    original = upload_file(api_client)
    assert original.status_code == 201

    updated = upload_file(
        api_client,
        filename="traceledger-notes.txt",
        content=b"Updated evidence content with different bytes. " * 10,
    )
    assert updated.status_code == 201
    payload = updated.json()
    assert payload["upload_status"] == "version_created"
    assert payload["version_number"] == 2
    assert payload["id"] == original.json()["id"]

    detail = api_client.get(f"/documents/{payload['id']}").json()
    assert [v["version_number"] for v in detail["versions"]] == [1, 2]


def test_upload_different_filename_and_content_creates_document(
    api_client,
    cleanup_user_data,
):
    original = upload_file(api_client)
    assert original.status_code == 201

    separate = upload_file(
        api_client,
        filename="another-document.txt",
        content=b"A completely separate document with different content. " * 10,
    )
    assert separate.status_code == 201
    payload = separate.json()
    assert payload["upload_status"] == "document_created"
    assert payload["version_number"] == 1
    assert payload["id"] != original.json()["id"]

    assert api_client.get("/documents").json()["total"] == 2


def test_get_document_returns_version_history(
    api_client,
    cleanup_user_data,
):
    upload_response = upload_file(api_client)

    assert upload_response.status_code == 201

    document_id = upload_response.json()["id"]

    response = api_client.get(f"/documents/{document_id}")

    assert response.status_code == 200

    document = response.json()

    assert document["id"] == document_id
    assert document["name"] == "traceledger-notes.txt"
    assert len(document["versions"]) == 1

    version = document["versions"][0]

    assert version["version_number"] == 1
    assert version["processing_status"] == (
        DocumentProcessingStatus.COMPLETED.value
    )


def test_upload_document_version(
    api_client,
    cleanup_user_data,
):
    upload_response = upload_file(api_client)

    assert upload_response.status_code == 201

    document_id = upload_response.json()["id"]

    response = api_client.post(
        f"/documents/{document_id}/versions",
        files={
            "file": (
                "traceledger-notes-v2.txt",
                b"Updated TraceLedger document content. " * 10,
                "text/plain",
            )
        },
    )

    assert response.status_code == 201

    version = response.json()

    assert version["document_id"] == document_id
    assert version["version_number"] == 2
    assert version["original_filename"] == "traceledger-notes-v2.txt"
    assert version["processing_status"] == (
        DocumentProcessingStatus.COMPLETED.value
    )

    detail_response = api_client.get(f"/documents/{document_id}")

    assert detail_response.status_code == 200

    versions = detail_response.json()["versions"]

    assert len(versions) == 2
    assert [item["version_number"] for item in versions] == [1, 2]


def test_get_document_version(
    api_client,
    cleanup_user_data,
):
    upload_response = upload_file(api_client)

    document_id = upload_response.json()["id"]

    detail_response = api_client.get(f"/documents/{document_id}")

    version_id = detail_response.json()["versions"][0]["id"]

    response = api_client.get(
        f"/documents/{document_id}/versions/{version_id}"
    )

    assert response.status_code == 200
    assert response.json()["id"] == version_id
    assert response.json()["version_number"] == 1



def test_document_ownership_isolation(
    api_client,
    db,
    test_user,
    cleanup_user_data,
):
    upload_response = upload_file(api_client)

    assert upload_response.status_code == 201

    document_id = upload_response.json()["id"]

    # Create a second user with an independent account.
    other_user = User(
        email=f"{uuid4()}@traceledger-test.com",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
    )

    db.add(other_user)
    db.commit()
    db.refresh(other_user)

    other_token = create_access_token(other_user.id)

    # Switch authentication to the second user.
    api_client.headers.update({
        "Authorization": f"Bearer {other_token}"
    })

    try:
        # Another user cannot access the document.
        response = api_client.get(
            f"/documents/{document_id}"
        )
        assert response.status_code == 404

        # Retrieve the version ID for the ownership check.
        version = (
            db.query(DocumentVersion)
            .filter(
                DocumentVersion.document_id == UUID(document_id)
            )
            .first()
        )

        assert version is not None

        # Another user cannot access the document version.
        response = api_client.get(
            f"/documents/{document_id}/versions/{version.id}"
        )
        assert response.status_code == 404

        # Another user cannot upload a new version.
        response = api_client.post(
            f"/documents/{document_id}/versions",
            files={
                "file": (
                    "unauthorized.txt",
                    b"Unauthorized content",
                    "text/plain",
                )
            },
        )
        assert response.status_code == 404

        # Another user cannot delete the document.
        response = api_client.delete(
            f"/documents/{document_id}"
        )
        assert response.status_code == 404

        # The second user's document list must not expose User A's document.
        response = api_client.get("/documents")

        assert response.status_code == 200
        assert response.json()["total"] == 0

    finally:
        # Remove the second user and restore the database state.
        db.rollback()

        persisted_other_user = db.get(User, other_user.id)

        if persisted_other_user is not None:
            db.delete(persisted_other_user)
            db.commit()



def test_retry_failed_document_version(
    api_client,
    ingestion_service,
    monkeypatch,
    cleanup_user_data,
):
    monkeypatch.setattr(
        ingestion_service,
        "embedding_service",
        FailingEmbeddingService(),
    )

    upload_response = upload_file(api_client)

    assert upload_response.status_code == 201

    document_id = upload_response.json()["id"]

    detail_response = api_client.get(f"/documents/{document_id}")

    version_id = detail_response.json()["versions"][0]["id"]

    assert detail_response.json()["versions"][0]["processing_status"] == (
        DocumentProcessingStatus.FAILED.value
    )

    monkeypatch.setattr(
        ingestion_service,
        "embedding_service",
        FakeEmbeddingService(),
    )

    retry_response = api_client.post(
        f"/documents/{document_id}/versions/{version_id}/retry"
    )

    assert retry_response.status_code == 200

    assert retry_response.json()["processing_status"] == (
        DocumentProcessingStatus.COMPLETED.value
    )


def test_retry_completed_version_returns_conflict(
    api_client,
    cleanup_user_data,
):
    upload_response = upload_file(api_client)

    document_id = upload_response.json()["id"]

    detail_response = api_client.get(f"/documents/{document_id}")

    version_id = detail_response.json()["versions"][0]["id"]

    response = api_client.post(
        f"/documents/{document_id}/versions/{version_id}/retry"
    )

    assert response.status_code == 409


def test_delete_document_removes_database_records_and_storage(
    api_client,
    db,
    ingestion_service,
    cleanup_user_data,
):
    upload_response = upload_file(api_client)

    document_id = UUID(upload_response.json()["id"])

    version = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == document_id)
        .first()
    )

    assert version is not None

    storage_key = version.storage_key

    assert ingestion_service.storage.exists(storage_key)

    response = api_client.delete(f"/documents/{document_id}")

    assert response.status_code == 204

    db.expire_all()

    assert db.get(Document, document_id) is None
    assert db.get(DocumentVersion, version.id) is None
    assert not ingestion_service.storage.exists(storage_key)


def test_delete_document_linked_to_investigation_returns_conflict(
    api_client,
    db,
    test_user,
    ingestion_service,
    cleanup_user_data,
):
    upload_response = upload_file(api_client)

    document_id = UUID(upload_response.json()["id"])

    version = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == document_id)
        .first()
    )

    investigation = Investigation(
        user_id=test_user.id,
        title="Document deletion integrity test",
        description="Ensuring linked document versions cannot be deleted.",
    )

    db.add(investigation)
    db.flush()

    link = InvestigationDocument(
        investigation_id=investigation.id,
        document_version_id=version.id,
    )

    db.add(link)
    db.commit()

    storage_key = version.storage_key

    response = api_client.delete(f"/documents/{document_id}")

    assert response.status_code == 409

    db.expire_all()

    assert db.get(Document, document_id) is not None
    assert ingestion_service.storage.exists(storage_key)

    # Remove the investigation link, then deletion should succeed.
    persisted_investigation = db.get(Investigation, investigation.id)

    db.delete(persisted_investigation)
    db.commit()

    retry_response = api_client.delete(f"/documents/{document_id}")

    assert retry_response.status_code == 204

    db.expire_all()

    assert db.get(Document, document_id) is None
    assert not ingestion_service.storage.exists(storage_key)


def test_missing_document_returns_404(
    api_client,
    cleanup_user_data,
):
    missing_id = uuid4()

    response = api_client.get(f"/documents/{missing_id}")

    assert response.status_code == 404

    response = api_client.delete(f"/documents/{missing_id}")

    assert response.status_code == 404


def test_unauthenticated_document_access_is_rejected():
    client = TestClient(app)

    response = client.get("/documents")

    assert response.status_code == 401

    response = client.post(
        "/documents",
        files={
            "file": (
                "unauthorized.txt",
                b"Unauthorized",
                "text/plain",
            )
        },
    )

    assert response.status_code == 401

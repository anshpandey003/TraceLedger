from collections.abc import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.core.enums import (
    DocumentProcessingStatus,
    InvestigationStatus,
)
from backend.app.core.security import create_access_token, hash_password
from backend.app.db.session import SessionLocal, get_db
from backend.app.main import app
from backend.app.models.document import Document
from backend.app.models.document_version import DocumentVersion
from backend.app.models.investigation import Investigation
from backend.app.models.investigation_document import InvestigationDocument
from backend.app.models.user import User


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
def api_client(db: Session, test_user: User, monkeypatch):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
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


def create_investigation(
    db: Session,
    user: User,
    *,
    status: InvestigationStatus = InvestigationStatus.PENDING,
) -> Investigation:
    investigation = Investigation(
        user_id=user.id,
        title="Document management integration test",
        description="Testing investigation document associations.",
        status=status,
    )
    db.add(investigation)
    db.commit()
    db.refresh(investigation)
    return investigation


def create_document_version(
    db: Session,
    user: User,
    *,
    filename: str = "source.txt",
    processing_status: str = DocumentProcessingStatus.COMPLETED.value,
) -> tuple[Document, DocumentVersion]:
    document = Document(
        user_id=user.id,
        name=filename,
    )
    db.add(document)
    db.flush()

    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        original_filename=filename,
        content_type="text/plain",
        size_bytes=128,
        sha256="a" * 64,
        storage_key=f"test/{uuid4()}/{filename}",
        processing_status=processing_status,
    )
    db.add(version)
    db.commit()
    db.refresh(document)
    db.refresh(version)
    return document, version


def create_user(db: Session) -> User:
    user = User(
        email=f"{uuid4()}@traceledger-test.com",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_attach_list_duplicate_and_detach_document(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    investigation = create_investigation(db, test_user)
    document, version = create_document_version(db, test_user)

    # Attach a specific document version.
    response = api_client.post(
        f"/investigations/{investigation.id}/documents",
        json={"document_version_id": str(version.id)},
    )

    assert response.status_code == 201
    payload = response.json()

    assert payload["investigation_id"] == str(investigation.id)
    assert payload["document_version_id"] == str(version.id)
    assert payload["document_id"] == str(document.id)
    assert payload["document_name"] == document.name
    assert payload["version_number"] == 1
    assert payload["processing_status"] == (
        DocumentProcessingStatus.COMPLETED.value
    )

    # The attached document appears in the investigation's list.
    response = api_client.get(
        f"/investigations/{investigation.id}/documents"
    )

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["document_version_id"] == str(version.id)

    # Duplicate attachment is rejected.
    response = api_client.post(
        f"/investigations/{investigation.id}/documents",
        json={"document_version_id": str(version.id)},
    )

    assert response.status_code == 409

    # Detaching removes only the association.
    response = api_client.delete(
        f"/investigations/{investigation.id}/documents/{version.id}"
    )

    assert response.status_code == 204

    response = api_client.get(
        f"/investigations/{investigation.id}/documents"
    )
    assert response.status_code == 200
    assert response.json() == []

    # The library document and version remain intact.
    assert db.get(Document, document.id) is not None
    assert db.get(DocumentVersion, version.id) is not None


def test_cannot_attach_another_users_document_version(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    investigation = create_investigation(db, test_user)
    other_user = create_user(db)
    _, other_version = create_document_version(db, other_user)

    response = api_client.post(
        f"/investigations/{investigation.id}/documents",
        json={"document_version_id": str(other_version.id)},
    )

    assert response.status_code == 404

    # The other user's document must not appear in this investigation.
    response = api_client.get(
        f"/investigations/{investigation.id}/documents"
    )
    assert response.status_code == 200
    assert response.json() == []

    # Clean up the second user's records.
    db.delete(other_user)
    db.commit()


def test_investigation_documents_are_owner_scoped(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    other_user = create_user(db)
    other_investigation = create_investigation(db, other_user)

    response = api_client.get(
        f"/investigations/{other_investigation.id}/documents"
    )
    assert response.status_code == 404

    response = api_client.post(
        f"/investigations/{other_investigation.id}/documents",
        json={"document_version_id": str(uuid4())},
    )
    assert response.status_code == 404

    db.delete(other_user)
    db.commit()


def test_document_changes_are_rejected_while_investigation_is_running(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    investigation = create_investigation(db, test_user)
    _, first_version = create_document_version(db, test_user)
    _, second_version = create_document_version(
        db,
        test_user,
        filename="second-source.txt",
    )

    # Attaching is allowed before execution.
    response = api_client.post(
        f"/investigations/{investigation.id}/documents",
        json={"document_version_id": str(first_version.id)},
    )
    assert response.status_code == 201

    # Simulate an active investigation run.
    investigation.status = InvestigationStatus.RUNNING
    db.commit()

    # New attachments are rejected while running.
    response = api_client.post(
        f"/investigations/{investigation.id}/documents",
        json={"document_version_id": str(second_version.id)},
    )
    assert response.status_code == 409

    # Detaching is also rejected while running.
    response = api_client.delete(
        f"/investigations/{investigation.id}/documents/{first_version.id}"
    )
    assert response.status_code == 409

    # Existing association remains intact.
    response = api_client.get(
        f"/investigations/{investigation.id}/documents"
    )
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["document_version_id"] == str(first_version.id)


def test_attach_unknown_document_version_returns_404(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    investigation = create_investigation(db, test_user)

    response = api_client.post(
        f"/investigations/{investigation.id}/documents",
        json={"document_version_id": str(uuid4())},
    )

    assert response.status_code == 404


def test_detach_unknown_document_version_returns_404(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    investigation = create_investigation(db, test_user)

    response = api_client.delete(
        f"/investigations/{investigation.id}/documents/{uuid4()}"
    )

    assert response.status_code == 404

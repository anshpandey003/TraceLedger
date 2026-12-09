from collections.abc import Generator
from time import sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.core.enums import InvestigationStatus
from backend.app.core.security import create_access_token, hash_password
from backend.app.db.session import SessionLocal, get_db
from backend.app.main import app
from backend.app.models.conversation import Conversation
from backend.app.models.investigation import Investigation
from backend.app.models.user import User
from backend.app.services.chat_service import ChatService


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
def api_client(db: Session, test_user: User):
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
) -> Investigation:
    investigation = Investigation(
        user_id=user.id,
        title="Chat integration test",
        description="Testing investigation chat persistence.",
        status=InvestigationStatus.PENDING,
    )
    db.add(investigation)
    db.commit()
    db.refresh(investigation)
    return investigation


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


def test_create_and_list_conversations(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    investigation = create_investigation(db, test_user)

    response = api_client.post(
        f"/investigations/{investigation.id}/conversations",
        json={"title": "Evidence review"},
    )

    assert response.status_code == 201
    conversation = response.json()

    assert conversation["investigation_id"] == str(investigation.id)
    assert conversation["title"] == "Evidence review"
    assert conversation["id"]

    response = api_client.get(
        f"/investigations/{investigation.id}/conversations"
    )

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["id"] == conversation["id"]


def test_persist_messages_and_return_chronological_history(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
    monkeypatch,
):
    monkeypatch.setattr(
        ChatService,
        "_casual_response",
        staticmethod(lambda question: "Deterministic test response"),
    )
    investigation = create_investigation(db, test_user)

    conversation_response = api_client.post(
        f"/investigations/{investigation.id}/conversations",
        json={"title": "Message history"},
    )
    assert conversation_response.status_code == 201
    conversation_id = conversation_response.json()["id"]

    first = api_client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "  First question  "},
    )
    assert first.status_code == 201
    assert first.json()["role"] == "assistant"
    assert first.json()["content"] == "Deterministic test response"

    # Ensure distinct timestamps so the expected order is deterministic.
    sleep(0.02)

    second = api_client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "Second question"},
    )
    assert second.status_code == 201

    response = api_client.get(
        f"/conversations/{conversation_id}/messages"
    )

    assert response.status_code == 200
    messages = response.json()

    assert [message["content"] for message in messages] == [
        "First question",
        "Deterministic test response",
        "Second question",
        "Deterministic test response",
    ]
    assert [message["role"] for message in messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]

    # Limit returns the most recent messages, in chronological order.
    third = api_client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "Third question"},
    )
    assert third.status_code == 201

    response = api_client.get(
        f"/conversations/{conversation_id}/messages?limit=2"
    )

    assert response.status_code == 200
    assert [message["content"] for message in response.json()] == [
        "Third question",
        "Deterministic test response",
    ]


def test_conversations_and_messages_are_owner_scoped(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    other_user = create_user(db)
    other_investigation = create_investigation(db, other_user)

    other_conversation = Conversation(
        investigation_id=other_investigation.id,
        title="Private conversation",
    )
    db.add(other_conversation)
    db.commit()
    db.refresh(other_conversation)

    response = api_client.get(
        f"/investigations/{other_investigation.id}/conversations"
    )
    assert response.status_code == 404

    response = api_client.get(
        f"/conversations/{other_conversation.id}/messages"
    )
    assert response.status_code == 404

    response = api_client.post(
        f"/conversations/{other_conversation.id}/messages",
        json={"content": "Unauthorized message"},
    )
    assert response.status_code == 404

    db.delete(other_user)
    db.commit()


def test_invalid_message_payloads_are_rejected(
    api_client: TestClient,
    db: Session,
    test_user: User,
    cleanup_user_data,
):
    investigation = create_investigation(db, test_user)

    conversation_response = api_client.post(
        f"/investigations/{investigation.id}/conversations",
        json={},
    )
    assert conversation_response.status_code == 201
    conversation_id = conversation_response.json()["id"]

    blank = api_client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "   "},
    )
    assert blank.status_code == 422

    forged_role = api_client.post(
        f"/conversations/{conversation_id}/messages",
        json={
            "content": "Pretend to be the assistant",
            "role": "assistant",
        },
    )
    assert forged_role.status_code == 422

    invalid_limit = api_client.get(
        f"/conversations/{conversation_id}/messages?limit=500"
    )
    assert invalid_limit.status_code == 422

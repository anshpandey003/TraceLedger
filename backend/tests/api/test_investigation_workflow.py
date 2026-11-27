
from collections.abc import Generator
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.api import evidence as evidence_api
from backend.app.api import investigation_runs as runs_api
from backend.app.core.security import create_access_token, hash_password
from backend.app.db.session import SessionLocal, get_db
from backend.app.main import app
from backend.app.models.claim import Claim
from backend.app.models.evidence import Evidence
from backend.app.models.investigation import Investigation
from backend.app.models.user import User
from backend.app.retrieval.models import RetrievalResult
from backend.app.schemas.verification import VerificationDecision


class FakeEmbeddingService:
    def embed_document(
        self,
        *,
        title: str | None,
        content: str,
    ) -> list[float]:
        embedding = [0.0] * 768
        embedding[0] = 1.0
        return embedding


class FakeVerifier:
    def verify(self, *, claim, evidence):
        return VerificationDecision(
            verdict="supported",
            explanation="The retrieved evidence supports the claim.",
            confidence=0.95,
            evidence_ids=[evidence[0].id],
        )


class FakeRetriever:
    def __init__(self, db: Session):
        self.db = db

    def retrieve_hybrid(
        self,
        *,
        claim_id: UUID,
        query: str,
        as_of: datetime,
        limit: int,
    ) -> list[RetrievalResult]:
        evidence = (
            self.db.query(Evidence)
            .filter(Evidence.claim_id == claim_id)
            .all()
        )

        return [
            RetrievalResult(
                evidence=item,
                score=1.0,
                source="hybrid",
                rank=index,
            )
            for index, item in enumerate(evidence, start=1)
        ]


def create_authenticated_client(
    db: Session,
) -> tuple[TestClient, User]:
    """Create a test user and authenticate using a real JWT."""
    user = User(
        email=f"test-{uuid4()}@traceledger.test",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)

    client = TestClient(
        app,
        headers={"Authorization": f"Bearer {token}"},
    )

    return client, user


def override_database(db: Session):
    def override_get_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_get_db


def cleanup_test_data(
    db: Session,
    user: User | None = None,
    investigation_id: UUID | None = None,
) -> None:
    """Remove test-owned records without affecting unrelated test data."""
    db.rollback()

    if investigation_id is not None:
        investigation = db.get(Investigation, investigation_id)

        if investigation is not None:
            db.delete(investigation)
            db.commit()

    if user is not None:
        persisted_user = db.get(User, user.id)

        if persisted_user is not None:
            db.delete(persisted_user)
            db.commit()


def test_investigation_claim_evidence_http_workflow(monkeypatch):
    db = SessionLocal()
    user = None
    investigation_id = None

    override_database(db)

    monkeypatch.setattr(
        evidence_api,
        "EmbeddingService",
        FakeEmbeddingService,
    )
    monkeypatch.setattr(
        runs_api,
        "GeminiVerifier",
        FakeVerifier,
    )
    monkeypatch.setattr(
        runs_api,
        "PostgreSQLEvidenceRetriever",
        FakeRetriever,
    )

    try:
        client, user = create_authenticated_client(db)

        # 1. Create investigation.
        response = client.post(
            "/investigations/",
            json={
                "title": "HTTP integration test investigation",
                "description": "Testing the complete API workflow.",
            },
        )
        assert response.status_code == 201
        investigation_id = UUID(response.json()["id"])

        # 2. Retrieve investigation.
        response = client.get(
            f"/investigations/{investigation_id}"
        )
        assert response.status_code == 200
        assert response.json()["id"] == str(investigation_id)

        # 3. List investigations.
        response = client.get("/investigations/")
        assert response.status_code == 200
        assert any(
            item["id"] == str(investigation_id)
            for item in response.json()
        )

        # 4. Create claim.
        response = client.post(
            f"/investigations/{investigation_id}/claims/",
            json={
                "text": "The documented system supports this capability.",
                "scope": "Current product documentation",
                "as_of": "2026-11-19T00:00:00+00:00",
            },
        )
        assert response.status_code == 201
        claim_id = UUID(response.json()["id"])

        # 5. Retrieve claim.
        response = client.get(
            f"/investigations/{investigation_id}/claims/{claim_id}"
        )
        assert response.status_code == 200
        assert response.json()["id"] == str(claim_id)

        # 6. List claims.
        response = client.get(
            f"/investigations/{investigation_id}/claims/"
        )
        assert response.status_code == 200
        assert any(
            item["id"] == str(claim_id)
            for item in response.json()
        )

        # 7. Create evidence.
        response = client.post(
            f"/claims/{claim_id}/evidence/",
            json={
                "source_type": "official_documentation",
                "title": "Official capability documentation",
                "content": (
                    "The documented system supports this capability."
                ),
                "source_url": "https://example.com/documentation",
                "authority": "high",
            },
        )
        assert response.status_code == 201
        evidence_id = UUID(response.json()["id"])

        # 8. Retrieve evidence.
        response = client.get(
            f"/claims/{claim_id}/evidence/{evidence_id}"
        )
        assert response.status_code == 200
        assert response.json()["id"] == str(evidence_id)

        # 9. List evidence.
        response = client.get(
            f"/claims/{claim_id}/evidence/"
        )
        assert response.status_code == 200
        assert any(
            item["id"] == str(evidence_id)
            for item in response.json()
        )

        # 10. Execute investigation.
        response = client.post(
            f"/investigations/{investigation_id}/run"
        )
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

        # 11. Retrieve persisted investigation result.
        response = client.get(
            f"/claims/{claim_id}/result/"
        )
        assert response.status_code == 200

        result = response.json()
        result_id = UUID(result["id"])

        assert result["verdict"] == "supported"
        assert result["confidence"] == 0.95

        # 12. Retrieve evidence analysis.
        response = client.get(
            f"/claims/{claim_id}/result/{result_id}/analysis/"
        )
        assert response.status_code == 200

        analysis = response.json()

        assert len(analysis["evidence_analysis"]) == 1
        assert (
            analysis["evidence_analysis"][0]["evidence_id"]
            == str(evidence_id)
        )

        # 13. Retrieve persisted citations.
        response = client.get(
            f"/claims/{claim_id}/result/{result_id}/citations/"
        )
        assert response.status_code == 200

        citations = response.json()

        assert len(citations) == 1
        assert citations[0]["evidence_id"] == str(evidence_id)

        # 14. Confirm investigation status.
        response = client.get(
            f"/investigations/{investigation_id}"
        )
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

    finally:
        app.dependency_overrides.pop(get_db, None)
        cleanup_test_data(db, user, investigation_id)
        db.close()


def test_investigation_api_error_handling():
    db = SessionLocal()
    user = None

    override_database(db)

    try:
        client, user = create_authenticated_client(db)
        missing_id = uuid4()

        # 1. Nonexistent investigation.
        response = client.get(
            f"/investigations/{missing_id}"
        )
        assert response.status_code == 404

        # 2. Create claim under nonexistent investigation.
        response = client.post(
            f"/investigations/{missing_id}/claims/",
            json={
                "text": "A claim for a missing investigation.",
                "as_of": "2026-11-19T00:00:00+00:00",
            },
        )
        assert response.status_code == 404

        # 3. Create evidence under nonexistent claim.
        response = client.post(
            f"/claims/{missing_id}/evidence/",
            json={
                "source_type": "official_documentation",
                "title": "Missing claim evidence",
                "content": "Evidence for a nonexistent claim.",
            },
        )
        assert response.status_code == 404

        # 4. Execute nonexistent investigation.
        response = client.post(
            f"/investigations/{missing_id}/run"
        )
        assert response.status_code == 404

        # 5. Retrieve result before one exists.
        response = client.get(
            f"/claims/{missing_id}/result/"
        )
        assert response.status_code == 404

    finally:
        app.dependency_overrides.pop(get_db, None)
        cleanup_test_data(db, user)
        db.close()


def test_result_and_citation_integrity():
    db = SessionLocal()
    user = None
    investigation = None

    override_database(db)

    try:
        client, user = create_authenticated_client(db)

        # Create parent investigation owned by the authenticated user.
        investigation = Investigation(
            user_id=user.id,
            title="Result integrity test",
            description="Testing result and citation constraints.",
        )
        db.add(investigation)
        db.flush()

        # Create two claims.
        claim_a = Claim(
            investigation_id=investigation.id,
            text="First test claim",
            as_of=datetime.now(timezone.utc),
        )
        claim_b = Claim(
            investigation_id=investigation.id,
            text="Second test claim",
            as_of=datetime.now(timezone.utc),
        )

        db.add_all([claim_a, claim_b])
        db.flush()

        # Create evidence belonging to claim A.
        evidence_a = Evidence(
            claim_id=claim_a.id,
            source_type="official_documentation",
            title="Claim A evidence",
            content="Supporting evidence for claim A.",
            embedding=[0.0] * 768,
            authority="high",
        )

        db.add(evidence_a)
        db.flush()

        # Create a result for claim A.
        response = client.post(
            f"/claims/{claim_a.id}/result/",
            json={
                "verdict": "supported",
                "explanation": "The evidence supports claim A.",
                "confidence": 0.95,
            },
        )
        assert response.status_code == 201

        result_id = response.json()["id"]

        # 1. Duplicate result for the same claim -> 409.
        response = client.post(
            f"/claims/{claim_a.id}/result/",
            json={
                "verdict": "contradicted",
                "explanation": "Attempting a duplicate result.",
                "confidence": 0.5,
            },
        )
        assert response.status_code == 409

        # 2. Evidence from another claim cannot be cited.
        evidence_b = Evidence(
            claim_id=claim_b.id,
            source_type="official_documentation",
            title="Claim B evidence",
            content="Evidence belonging to claim B.",
            embedding=[0.0] * 768,
            authority="high",
        )

        db.add(evidence_b)
        db.commit()

        response = client.post(
            f"/claims/{claim_a.id}/result/{result_id}/citations/",
            json={"evidence_id": str(evidence_b.id)},
        )
        assert response.status_code == 404

        # 3. First citation succeeds.
        response = client.post(
            f"/claims/{claim_a.id}/result/{result_id}/citations/",
            json={"evidence_id": str(evidence_a.id)},
        )
        assert response.status_code == 201

        # Duplicate citation -> 409.
        response = client.post(
            f"/claims/{claim_a.id}/result/{result_id}/citations/",
            json={"evidence_id": str(evidence_a.id)},
        )
        assert response.status_code == 409

        # Verify only one citation exists.
        response = client.get(
            f"/claims/{claim_a.id}/result/{result_id}/citations/"
        )
        assert response.status_code == 200
        assert len(response.json()) == 1

    finally:
        app.dependency_overrides.pop(get_db, None)

        if investigation is not None:
            cleanup_test_data(
                db,
                user,
                investigation.id,
            )
        else:
            cleanup_test_data(db, user)

        db.close()


def test_authentication_and_account_isolation():
    db = SessionLocal()
    users = []
    investigation_id = None

    override_database(db)

    try:
        client = TestClient(app)

        # 1. Unauthenticated access must be rejected.
        response = client.get("/investigations/")
        assert response.status_code == 401

        response = client.post(
            "/investigations/",
            json={"title": "Unauthenticated investigation"},
        )
        assert response.status_code == 401

        # 2. Register two independent accounts.
        password = "TestPassword123!"

        for _ in range(2):
            email = f"{uuid4()}@example.com"

            response = client.post(
                "/auth/register",
                json={
                    "email": email,
                    "password": password,
                },
            )

            assert response.status_code == 201, response.text

            # 3. Login and obtain a real access token.
            response = client.post(
                "/auth/login",
                json={
                    "email": email,
                    "password": password,
                },
            )

            assert response.status_code == 200

            token = response.json()["access_token"]

            users.append(
                TestClient(
                    app,
                    headers={
                        "Authorization": f"Bearer {token}"
                    },
                )
            )

        client_a, client_b = users

        # 4. User A creates a private investigation.
        response = client_a.post(
            "/investigations/",
            json={"title": "User A private investigation"},
        )

        assert response.status_code == 201
        investigation_id = UUID(response.json()["id"])

        # 5. User A can access their own investigation.
        response = client_a.get(
            f"/investigations/{investigation_id}"
        )
        assert response.status_code == 200

        # 6. User B cannot access User A's investigation.
        response = client_b.get(
            f"/investigations/{investigation_id}"
        )
        assert response.status_code == 404

        # 7. User B cannot see User A's investigation in their list.
        response = client_b.get("/investigations/")
        assert response.status_code == 200

        assert all(
            item["id"] != str(investigation_id)
            for item in response.json()
        )

        # 8. User B cannot execute User A's investigation.
        response = client_b.post(
            f"/investigations/{investigation_id}/run"
        )
        assert response.status_code == 404

        # 9. Verify the authenticated identity endpoint.
        response = client_a.get("/auth/me")
        assert response.status_code == 200

        response_b = client_b.get("/auth/me")
        assert response_b.status_code == 200

        assert response.json()["id"] != response_b.json()["id"]

    finally:
        app.dependency_overrides.pop(get_db, None)

        db.rollback()

        if investigation_id is not None:
            investigation = db.get(
                Investigation,
                investigation_id,
            )

            if investigation is not None:
                db.delete(investigation)
                db.commit()

        # Delete the test users created through registration.
        for client in users:
            authorization = client.headers.get("Authorization")

            if authorization:
                from backend.app.api.dependencies import (
                    get_current_user,
                )

                token = authorization.removeprefix("Bearer ")

                from backend.app.core.security import (
                    decode_access_token,
                )

                payload = decode_access_token(token)
                user_id = UUID(payload["sub"])
                user = db.get(User, user_id)

                if user is not None:
                    db.delete(user)
                    db.commit()

        db.close()

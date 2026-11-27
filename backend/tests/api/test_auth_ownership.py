
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.db.session import SessionLocal, get_db
from backend.app.main import app


def test_authentication_and_account_isolation():
    db = SessionLocal()

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    try:
        # Unauthenticated access must be rejected.
        response = client.get("/investigations/")
        assert response.status_code == 401

        response = client.post(
            "/investigations/",
            json={"title": "Unauthenticated investigation"},
        )
        assert response.status_code == 401

        # Register two independent accounts.
        password = "TestPassword123!"

        users = []

        for _ in range(2):
            email = f"{uuid4()}@example.com"

            response = client.post(
                "/auth/register",
                json={
                    "email": email,
                    "password": password,
                },
            )

            assert response.status_code == 201

            response = client.post(
                "/auth/login",
                json={
                    "email": email,
                    "password": password,
                },
            )

            assert response.status_code == 200

            access_token = response.json()["access_token"]

            me_response = client.get(
                "/auth/me",
                headers={
                    "Authorization": f"Bearer {access_token}"
                },
            )

            assert me_response.status_code == 200

            users.append({
                "id": me_response.json()["id"],
                "token": access_token,
            })

        # Authenticate as User A and create an investigation.
        client.headers.update({
            "Authorization": f"Bearer {users[0]['token']}"
        })

        response = client.post(
            "/investigations/",
            json={"title": "User A private investigation"},
        )

        assert response.status_code == 201
        investigation_id = response.json()["id"]

        # User A can access their own investigation.
        response = client.get(
            f"/investigations/{investigation_id}"
        )
        assert response.status_code == 200

        # User B cannot access User A's investigation.
        client.headers.update({
            "Authorization": f"Bearer {users[1]['token']}"
        })

        response = client.get(
            f"/investigations/{investigation_id}"
        )
        assert response.status_code == 404

        # User B's investigation list must not contain User A's data.
        response = client.get("/investigations/")
        assert response.status_code == 200
        assert all(
            item["id"] != investigation_id
            for item in response.json()
        )

        # User B cannot execute User A's investigation.
        response = client.post(
            f"/investigations/{investigation_id}/run"
        )
        assert response.status_code == 404

    finally:
        app.dependency_overrides.pop(get_db, None)
        db.rollback()
        db.close()

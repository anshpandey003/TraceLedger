
"""
Test environment bootstrap.

All application database connections during pytest use the isolated
traceledger_test database.
"""

import os
from datetime import datetime, timezone
from uuid import UUID

import pytest

TEST_DATABASE_URL = (
    "postgresql+psycopg://traceledger:traceledger"
    "@localhost:5432/traceledger_test"
)

# Deliberately override any DATABASE_URL from the developer's shell.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL


@pytest.fixture(scope="session", autouse=True)
def seed_refund_test_data():
    """Create the stable refund dataset required by integration tests."""

    # Import only after setting DATABASE_URL.
    from sqlalchemy import select

    from backend.app.db.session import SessionLocal
    from backend.app.models.claim import Claim
    from backend.app.models.evidence import Evidence
    from backend.app.models.investigation import Investigation

    investigation_id = UUID(
        "01294525-db9d-46a2-83d9-8c19536d67f5"
    )
    claim_id = UUID(
        "26375a50-4491-477e-bf46-8adc1eff0734"
    )

    as_of = datetime(2026, 9, 24, tzinfo=timezone.utc)

    # Deterministic unit vector. This is test data, not a Gemini embedding.
    test_embedding = [1.0] + [0.0] * 767

    evidence_records = [
        {
            "id": UUID("27859f13-58a0-4b40-ab11-3a77903981c9"),
            "source_type": "documentation",
            "title": "Refund API Documentation",
            "content": (
                "Refunds are supported up to ₹25,000 per transaction."
            ),
            "source_url": "https://example.com/refunds",
            "authority": "Internal API Documentation",
            "created_at": datetime(
                2026, 9, 24, 16, 56, 47, 221708,
                tzinfo=timezone.utc,
            ),
        },
        {
            "id": UUID("fa95fc41-6a14-4c5b-af03-6c60b9625a78"),
            "source_type": "support_article",
            "title": "Refund Eligibility and Limits",
            "content": (
                "Refunds are allowed for eligible transactions, "
                "with a maximum refundable amount of ₹25,000."
            ),
            "source_url": "https://example.com/refund-limits",
            "authority": "Customer Support Knowledge Base",
            "created_at": datetime(
                2026, 9, 24, 17, 32, 30, 99709,
                tzinfo=timezone.utc,
            ),
        },
        {
            "id": UUID("9b61da9f-4d0c-434a-a3a8-02978b73eac1"),
            "source_type": "api_reference",
            "title": "Refund Maximum Parameter",
            "content": (
                "The refund API parameter max_refund_amount "
                "is set to 25000 for standard transactions."
            ),
            "source_url": "https://example.com/api/refund-reference",
            "authority": "API Reference",
            "created_at": datetime(
                2026, 9, 24, 17, 56, 33, 657580,
                tzinfo=timezone.utc,
            ),
        },
    ]

    db = SessionLocal()

    try:
        investigation = db.get(Investigation, investigation_id)

        if investigation is None:
            investigation = Investigation(
                id=investigation_id,
                title="Embedding Pipeline Test",
            )
            db.add(investigation)
            db.flush()

        claim = db.get(Claim, claim_id)

        if claim is None:
            claim = Claim(
                id=claim_id,
                investigation_id=investigation_id,
                text="The refund API supports refunds up to ₹50,000",
                scope="Public refund API",
                as_of=as_of,
            )
            db.add(claim)
            db.flush()

        for record in evidence_records:
            if db.get(Evidence, record["id"]) is not None:
                continue

            db.add(
                Evidence(
                    id=record["id"],
                    claim_id=claim_id,
                    source_type=record["source_type"],
                    title=record["title"],
                    content=record["content"],
                    source_url=record["source_url"],
                    authority=record["authority"],
                    embedding=test_embedding,
                    retrieved_at=record["created_at"],
                    created_at=record["created_at"],
                )
            )

        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

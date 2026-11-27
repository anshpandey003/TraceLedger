from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from backend.app.core.enums import DocumentProcessingStatus
from backend.app.models.claim import Claim
from backend.app.models.document import Document
from backend.app.models.document_chunk import DocumentChunk
from backend.app.models.document_version import DocumentVersion
from backend.app.models.evidence import Evidence
from backend.app.models.investigation import Investigation
from backend.app.models.investigation_document import InvestigationDocument


class EvidenceAdmissionService:
    SOURCE_TYPE = "uploaded_document"

    def __init__(self, db: Session):
        self.db = db

    def admit(
        self,
        *,
        claim_id: UUID,
        investigation_id: UUID,
        accepted_chunk_ids: Sequence[UUID],
    ) -> list[Evidence]:
        # Deduplicate while preserving the caller's order.
        chunk_ids = list(dict.fromkeys(accepted_chunk_ids))

        # Verify that the claim belongs to the requested investigation.
        claim_owner = self.db.execute(
            select(Claim.id, Investigation.user_id)
            .join(
                Investigation,
                Claim.investigation_id == Investigation.id,
            )
            .where(
                Claim.id == claim_id,
                Claim.investigation_id == investigation_id,
            )
        ).one_or_none()

        if claim_owner is None:
            raise ValueError(
                "Claim does not belong to the requested investigation."
            )

        investigation_owner_id = claim_owner.user_id

        if investigation_owner_id is None:
            raise ValueError(
                "Investigation must have an owner before admitting Evidence."
            )

        if not chunk_ids:
            return []

        # Only admit chunks linked to this investigation, from completed
        # versions, with consistent document/investigation ownership.
        eligible_rows = self.db.execute(
            select(DocumentChunk, Document.name)
            .join(
                DocumentVersion,
                DocumentChunk.document_version_id == DocumentVersion.id,
            )
            .join(
                InvestigationDocument,
                InvestigationDocument.document_version_id
                == DocumentVersion.id,
            )
            .join(
                Investigation,
                InvestigationDocument.investigation_id == Investigation.id,
            )
            .join(
                Document,
                DocumentVersion.document_id == Document.id,
            )
            .where(
                DocumentChunk.id.in_(chunk_ids),
                Investigation.id == investigation_id,
                Investigation.user_id == investigation_owner_id,
                Document.user_id == investigation_owner_id,
                DocumentVersion.processing_status
                == DocumentProcessingStatus.COMPLETED.value,
            )
        ).all()

        eligible_by_id = {
            chunk.id: (chunk, document_name)
            for chunk, document_name in eligible_rows
        }

        invalid_ids = [
            chunk_id
            for chunk_id in chunk_ids
            if chunk_id not in eligible_by_id
        ]

        # Validate the entire batch before inserting anything.
        if invalid_ids:
            raise ValueError(
                "One or more accepted chunks are unavailable, "
                "unlinked, incomplete, or not owned by the investigation."
            )

        existing_rows = self.db.scalars(
            select(Evidence).where(
                Evidence.claim_id == claim_id,
                Evidence.source_chunk_id.in_(chunk_ids),
            )
        ).all()

        existing_chunk_ids = {
            evidence.source_chunk_id
            for evidence in existing_rows
        }

        new_values = []

        for chunk_id in chunk_ids:
            if chunk_id in existing_chunk_ids:
                continue

            chunk, document_name = eligible_by_id[chunk_id]

            new_values.append(
                {
                    "claim_id": claim_id,
                    "source_chunk_id": chunk.id,
                    "source_type": self.SOURCE_TYPE,
                    "title": document_name,
                    "content": chunk.content,
                    "embedding": (
                        list(chunk.embedding)
                        if chunk.embedding is not None
                        else None
                    ),
                    "source_url": None,
                    "published_at": None,
                    "observed_at": None,
                    "valid_from": None,
                    "valid_to": None,
                    "authority": None,
                }
            )

        if new_values:
            statement = (
                pg_insert(Evidence)
                .values(new_values)
                .on_conflict_do_nothing(
                    index_elements=[
                        Evidence.claim_id,
                        Evidence.source_chunk_id,
                    ]
                )
            )

            self.db.execute(statement)

        # Fetch both newly inserted and previously admitted Evidence.
        admitted_rows = self.db.scalars(
            select(Evidence).where(
                Evidence.claim_id == claim_id,
                Evidence.source_chunk_id.in_(chunk_ids),
            )
        ).all()

        admitted_by_chunk_id = {
            evidence.source_chunk_id: evidence
            for evidence in admitted_rows
        }

        return [
            admitted_by_chunk_id[chunk_id]
            for chunk_id in chunk_ids
        ]
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.time import utc_now
from backend.app.db.base import Base

if TYPE_CHECKING:
    from backend.app.models.chat_message import ChatMessage
    from backend.app.models.document_chunk import DocumentChunk


class ChatMessageCitation(Base):
    __tablename__ = "chat_message_citations"
    __table_args__ = (
        UniqueConstraint(
            "message_id",
            "document_chunk_id",
            name="uq_chat_citation_message_chunk",
        ),
        UniqueConstraint(
            "message_id",
            "rank",
            name="uq_chat_citation_message_rank",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    message_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("chat_messages.id", ondelete="CASCADE"),
        nullable=False,
    )

    document_chunk_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("document_chunks.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    rank: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    message: Mapped["ChatMessage"] = relationship(
        "ChatMessage",
        back_populates="citations",
    )

    document_chunk: Mapped["DocumentChunk"] = relationship(
        "DocumentChunk",
        back_populates="chat_citations",
    )

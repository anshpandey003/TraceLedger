from __future__ import annotations

from typing import Protocol


class DocumentStorageProtocol(Protocol):
    """Common interface for local and remote document storage."""

    def save(self, content: bytes) -> str:
        """Persist document bytes and return a storage key."""
        ...

    def read(self, storage_key: str) -> bytes:
        """Read document bytes using a storage key."""
        ...

    def delete(self, storage_key: str) -> None:
        """Delete a document using its storage key."""
        ...

    def exists(self, storage_key: str) -> bool:
        """Check whether a document exists."""
        ...

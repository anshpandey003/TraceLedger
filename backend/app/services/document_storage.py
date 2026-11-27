
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from uuid import uuid4


class DocumentStorageError(Exception):
    """Raised when document storage operations fail."""


class DocumentStorage:
    """Local filesystem storage for original document files."""

    STORAGE_KEY_PATTERN = re.compile(r"^[a-f0-9]{32}$")

    def __init__(self, storage_dir: str | Path) -> None:
        self.storage_dir = Path(storage_dir).resolve()
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def save(self, content: bytes) -> str:
        """Persist document bytes and return a generated storage key."""

        if not content:
            raise DocumentStorageError("Cannot store an empty file.")

        storage_key = uuid4().hex
        destination = self._resolve_path(storage_key)

        temporary_path: Path | None = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self.storage_dir,
                prefix=".upload-",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                temporary_file.write(content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            os.replace(temporary_path, destination)
            temporary_path = None

            return storage_key

        except OSError as exc:
            raise DocumentStorageError(
                "Unable to store the document."
            ) from exc

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def read(self, storage_key: str) -> bytes:
        """Read a previously stored document."""

        path = self._resolve_path(storage_key)

        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise DocumentStorageError(
                "Stored document was not found."
            ) from exc
        except OSError as exc:
            raise DocumentStorageError(
                "Unable to read the stored document."
            ) from exc

    def delete(self, storage_key: str) -> None:
        """Delete a stored document."""

        path = self._resolve_path(storage_key)

        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise DocumentStorageError(
                "Unable to delete the stored document."
            ) from exc

    def exists(self, storage_key: str) -> bool:
        """Check whether a stored document exists."""

        path = self._resolve_path(storage_key)
        return path.is_file()

    def _resolve_path(self, storage_key: str) -> Path:
        """Validate storage keys and prevent path traversal."""

        if not self.STORAGE_KEY_PATTERN.fullmatch(storage_key):
            raise DocumentStorageError("Invalid storage key.")

        path = (self.storage_dir / storage_key).resolve()

        if path.parent != self.storage_dir:
            raise DocumentStorageError("Invalid storage path.")

        return path

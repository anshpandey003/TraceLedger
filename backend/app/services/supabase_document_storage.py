from __future__ import annotations

import re
from uuid import uuid4

import httpx

from backend.app.services.document_storage import DocumentStorageError


class SupabaseDocumentStorage:
    """Private Supabase Storage adapter for original document files."""

    STORAGE_KEY_PATTERN = re.compile(r"^[a-f0-9]{32}$")

    def __init__(
        self,
        *,
        supabase_url: str,
        secret_key: str,
        bucket: str,
        timeout: float = 15.0,
    ) -> None:
        if not supabase_url.strip():
            raise ValueError("Supabase URL is required.")

        if not secret_key.strip():
            raise ValueError("Supabase service role key is required.")

        if not bucket.strip():
            raise ValueError("Supabase storage bucket is required.")

        self.base_url = supabase_url.rstrip("/")
        self.bucket = bucket
        self.timeout = timeout
        self.headers = {
            "apikey": secret_key,
        }

    def save(self, content: bytes) -> str:
        """Upload document bytes and return a generated storage key."""

        if not content:
            raise DocumentStorageError("Cannot store an empty file.")

        storage_key = uuid4().hex
        url = self._object_url(storage_key)

        headers = {
            **self.headers,
            "Content-Type": "application/octet-stream",
            "x-upsert": "false",
        }

        try:
            response = httpx.post(
                url,
                headers=headers,
                content=content,
                timeout=self.timeout,
            )
            response.raise_for_status()
            return storage_key
        except httpx.HTTPStatusError as exc:
            raise DocumentStorageError(
                "Unable to store the document."
            ) from exc
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Unable to reach document storage."
            ) from exc

    def read(self, storage_key: str) -> bytes:
        """Download a previously stored document."""

        url = self._object_url(storage_key)

        try:
            response = httpx.get(
                url,
                headers=self.headers,
                timeout=self.timeout,
            )
            if response.status_code == 404:
                raise DocumentStorageError(
                    "Stored document was not found."
                )
            response.raise_for_status()
            return response.content
        except DocumentStorageError:
            raise
        except httpx.HTTPStatusError as exc:
            raise DocumentStorageError(
                "Unable to read the stored document."
            ) from exc
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Unable to reach document storage."
            ) from exc

    def delete(self, storage_key: str) -> None:
        """Delete a stored document."""

        self._validate_key(storage_key)
        url = (
            f"{self.base_url}/storage/v1/object/{self.bucket}"
        )

        try:
            response = httpx.request(
                "DELETE",
                url,
                headers=self.headers,
                json={"prefixes": [storage_key]},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise DocumentStorageError(
                "Unable to delete the stored document."
            ) from exc
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Unable to reach document storage."
            ) from exc

    def exists(self, storage_key: str) -> bool:
        """Check whether an object exists without downloading it."""

        self._validate_key(storage_key)
        url = (
            f"{self.base_url}/storage/v1/object/list/{self.bucket}"
        )

        try:
            response = httpx.post(
                url,
                headers=self.headers,
                json={
                    "prefix": "",
                    "search": storage_key,
                    "limit": 100,
                    "offset": 0,
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            objects = response.json()

            if not isinstance(objects, list):
                raise DocumentStorageError(
                    "Unexpected response from document storage."
                )

            return any(
                isinstance(item, dict)
                and item.get("name") == storage_key
                for item in objects
            )
        except DocumentStorageError:
            raise
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            raise DocumentStorageError(
                "Unable to check document storage."
            ) from exc
        except ValueError as exc:
            raise DocumentStorageError(
                "Invalid response from document storage."
            ) from exc

    def _object_url(self, storage_key: str) -> str:
        """Build a validated object URL."""

        self._validate_key(storage_key)
        return (
            f"{self.base_url}/storage/v1/object/"
            f"{self.bucket}/{storage_key}"
        )

    def _validate_key(self, storage_key: str) -> None:
        """Reject malformed keys and path traversal attempts."""

        if not self.STORAGE_KEY_PATTERN.fullmatch(storage_key):
            raise DocumentStorageError("Invalid storage key.")


from __future__ import annotations

from dataclasses import dataclass

from backend.app.services.document_extractor import ExtractedDocument


@dataclass(frozen=True, slots=True)
class TextChunk:
    """A text chunk with its original document location."""

    chunk_index: int
    page_number: int
    content: str
    char_start: int
    char_end: int


class DocumentChunker:
    """Split extracted document pages into overlapping text chunks."""

    def __init__(
        self,
        *,
        chunk_size: int = 1200,
        chunk_overlap: int = 200,
    ) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be greater than zero.")

        if chunk_overlap < 0:
            raise ValueError("chunk_overlap cannot be negative.")

        if chunk_overlap >= chunk_size:
            raise ValueError(
                "chunk_overlap must be smaller than chunk_size."
            )

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk(self, document: ExtractedDocument) -> list[TextChunk]:
        chunks: list[TextChunk] = []

        for page in document.pages:
            page_text = page.text

            if not page_text.strip():
                continue

            start = 0

            while start < len(page_text):
                end = min(start + self.chunk_size, len(page_text))

                # Prefer ending at a whitespace boundary when possible.
                # Avoid making the chunk substantially smaller than configured.
                if end < len(page_text):
                    minimum_end = start + int(self.chunk_size * 0.7)
                    boundary = page_text.rfind(" ", minimum_end, end)

                    if boundary == -1:
                        boundary = page_text.rfind("\n", minimum_end, end)

                    if boundary > start:
                        end = boundary

                content = page_text[start:end]

                if content.strip():
                    chunks.append(
                        TextChunk(
                            chunk_index=len(chunks),
                            page_number=page.page_number,
                            content=content,
                            char_start=start,
                            char_end=end,
                        )
                    )

                if end >= len(page_text):
                    break

                next_start = end - self.chunk_overlap

                # Guarantee forward progress, even for unusual input.
                start = max(next_start, start + 1)

        return chunks


from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    """Text extracted from one page, with its original page number."""

    page_number: int
    text: str


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """Result of extracting text from an uploaded document."""

    pages: tuple[ExtractedPage, ...]

    @property
    def full_text(self) -> str:
        return "\n\n".join(page.text for page in self.pages)

    @property
    def empty_page_numbers(self) -> tuple[int, ...]:
        return tuple(
            page.page_number
            for page in self.pages
            if not page.text.strip()
        )


class DocumentExtractionError(Exception):
    """Raised when a document cannot be extracted."""


class UnsupportedDocumentTypeError(DocumentExtractionError):
    """Raised when the uploaded document format is unsupported."""


class DocumentExtractor:
    """Extract text from supported PDF and TXT documents."""

    SUPPORTED_TYPES = {
        "application/pdf",
        "text/plain",
    }

    def extract(
        self,
        content: bytes,
        *,
        content_type: str,
        filename: str,
    ) -> ExtractedDocument:
        normalized_type = content_type.split(";")[0].strip().lower()

        if normalized_type == "application/pdf":
            return self._extract_pdf(content)

        if normalized_type == "text/plain":
            return self._extract_txt(content)

        raise UnsupportedDocumentTypeError(
            f"Unsupported document type: {content_type}"
        )

    def _extract_pdf(self, content: bytes) -> ExtractedDocument:
        try:
            reader = PdfReader(BytesIO(content), strict=True)

            if reader.is_encrypted:
                raise DocumentExtractionError(
                    "Encrypted PDFs are not supported."
                )

            pages = tuple(
                ExtractedPage(
                    page_number=index,
                    text=(page.extract_text() or "").strip(),
                )
                for index, page in enumerate(reader.pages, start=1)
            )

            if not pages:
                raise DocumentExtractionError(
                    "The PDF contains no pages."
                )

            return ExtractedDocument(pages=pages)

        except DocumentExtractionError:
            raise
        except Exception as exc:
            raise DocumentExtractionError(
                "Unable to extract text from the PDF."
            ) from exc

    def _extract_txt(self, content: bytes) -> ExtractedDocument:
        try:
            text = content.decode("utf-8-sig").strip()
        except UnicodeDecodeError as exc:
            raise DocumentExtractionError(
                "The TXT file must use UTF-8 encoding."
            ) from exc

        if not text:
            raise DocumentExtractionError(
                "The TXT file is empty."
            )

        return ExtractedDocument(
            pages=(ExtractedPage(page_number=1, text=text),)
        )

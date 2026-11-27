
from io import BytesIO

import pytest
from pypdf import PdfWriter

from backend.app.services.document_extractor import (
    DocumentExtractionError,
    DocumentExtractor,
    UnsupportedDocumentTypeError,
)


@pytest.fixture
def extractor():
    return DocumentExtractor()


def create_pdf(page_count: int = 1, password: str | None = None) -> bytes:
    writer = PdfWriter()

    for _ in range(page_count):
        writer.add_blank_page(width=72, height=72)

    if password:
        writer.encrypt(password)

    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_extract_txt(extractor):
    result = extractor.extract(
        b"TraceLedger document content",
        content_type="text/plain",
        filename="sample.txt",
    )

    assert len(result.pages) == 1
    assert result.pages[0].page_number == 1
    assert result.pages[0].text == "TraceLedger document content"
    assert result.full_text == "TraceLedger document content"
    assert result.empty_page_numbers == ()


def test_extract_txt_with_utf8_bom(extractor):
    result = extractor.extract(
        b"\xef\xbb\xbfTraceLedger",
        content_type="text/plain",
        filename="sample.txt",
    )

    assert result.full_text == "TraceLedger"


def test_extract_pdf_preserves_page_numbers(extractor):
    result = extractor.extract(
        create_pdf(page_count=3),
        content_type="application/pdf",
        filename="sample.pdf",
    )

    assert len(result.pages) == 3
    assert [page.page_number for page in result.pages] == [1, 2, 3]


def test_extract_pdf_detects_empty_pages(extractor):
    result = extractor.extract(
        create_pdf(page_count=2),
        content_type="application/pdf",
        filename="sample.pdf",
    )

    assert result.empty_page_numbers == (1, 2)


def test_rejects_encrypted_pdf(extractor):
    with pytest.raises(
        DocumentExtractionError,
        match="Encrypted PDFs are not supported",
    ):
        extractor.extract(
            create_pdf(password="secret"),
            content_type="application/pdf",
            filename="encrypted.pdf",
        )


def test_rejects_invalid_pdf(extractor):
    with pytest.raises(
        DocumentExtractionError,
        match="Unable to extract text from the PDF",
    ):
        extractor.extract(
            b"this is not a valid PDF",
            content_type="application/pdf",
            filename="invalid.pdf",
        )


def test_rejects_invalid_txt_encoding(extractor):
    with pytest.raises(
        DocumentExtractionError,
        match="UTF-8 encoding",
    ):
        extractor.extract(
            b"\xff\xfe\xfa",
            content_type="text/plain",
            filename="invalid.txt",
        )


def test_rejects_empty_txt(extractor):
    with pytest.raises(
        DocumentExtractionError,
        match="TXT file is empty",
    ):
        extractor.extract(
            b"   ",
            content_type="text/plain",
            filename="empty.txt",
        )


def test_rejects_unsupported_file_type(extractor):
    with pytest.raises(UnsupportedDocumentTypeError):
        extractor.extract(
            b"some content",
            content_type="application/msword",
            filename="sample.doc",
        )


def test_normalizes_content_type_parameters(extractor):
    result = extractor.extract(
        b"TraceLedger",
        content_type="text/plain; charset=utf-8",
        filename="sample.txt",
    )

    assert result.full_text == "TraceLedger"

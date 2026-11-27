
import pytest

from backend.app.services.document_chunker import DocumentChunker
from backend.app.services.document_extractor import (
    ExtractedDocument,
    ExtractedPage,
)


def make_document(*pages: str) -> ExtractedDocument:
    return ExtractedDocument(
        pages=tuple(
            ExtractedPage(page_number=index, text=text)
            for index, text in enumerate(pages, start=1)
        )
    )


def test_short_page_produces_one_chunk():
    document = make_document("A short document.")

    chunks = DocumentChunker().chunk(document)

    assert len(chunks) == 1
    assert chunks[0].content == "A short document."
    assert chunks[0].page_number == 1
    assert chunks[0].char_start == 0
    assert chunks[0].char_end == len("A short document.")


def test_long_page_is_split_into_overlapping_chunks():
    text = "word " * 100
    document = make_document(text)

    chunks = DocumentChunker(
        chunk_size=100,
        chunk_overlap=20,
    ).chunk(document)

    assert len(chunks) > 1

    for previous, current in zip(chunks, chunks[1:]):
        assert previous.char_end > current.char_start
        assert previous.page_number == current.page_number


def test_chunk_content_matches_original_page_offsets():
    text = "TraceLedger " * 50
    document = make_document(text)

    chunks = DocumentChunker(
        chunk_size=100,
        chunk_overlap=20,
    ).chunk(document)

    for chunk in chunks:
        assert chunk.content == text[chunk.char_start:chunk.char_end]


def test_chunks_never_cross_page_boundaries():
    document = make_document(
        "First page content. " * 20,
        "Second page content. " * 20,
    )

    chunks = DocumentChunker(
        chunk_size=100,
        chunk_overlap=20,
    ).chunk(document)

    assert {chunk.page_number for chunk in chunks} == {1, 2}

    first_page_chunks = [
        chunk for chunk in chunks if chunk.page_number == 1
    ]
    second_page_chunks = [
        chunk for chunk in chunks if chunk.page_number == 2
    ]

    assert first_page_chunks
    assert second_page_chunks

    assert max(c.chunk_index for c in first_page_chunks) < min(
        c.chunk_index for c in second_page_chunks
    )


def test_empty_pages_are_skipped():
    document = make_document(
        "First page.",
        "   ",
        "Third page.",
    )

    chunks = DocumentChunker().chunk(document)

    assert [chunk.page_number for chunk in chunks] == [1, 3]


def test_chunk_indexes_are_sequential():
    document = make_document(
        "First page. " * 30,
        "Second page. " * 30,
    )

    chunks = DocumentChunker(
        chunk_size=100,
        chunk_overlap=20,
    ).chunk(document)

    assert [chunk.chunk_index for chunk in chunks] == list(
        range(len(chunks))
    )


def test_rejects_invalid_chunk_size():
    with pytest.raises(ValueError, match="chunk_size"):
        DocumentChunker(chunk_size=0)


def test_rejects_negative_overlap():
    with pytest.raises(ValueError, match="chunk_overlap"):
        DocumentChunker(chunk_overlap=-1)


def test_rejects_overlap_equal_to_chunk_size():
    with pytest.raises(ValueError, match="smaller than chunk_size"):
        DocumentChunker(
            chunk_size=100,
            chunk_overlap=100,
        )


def test_empty_document_produces_no_chunks():
    document = make_document("", "   ")

    chunks = DocumentChunker().chunk(document)

    assert chunks == []

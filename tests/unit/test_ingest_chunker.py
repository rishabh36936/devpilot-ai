"""Unit tests: chunk sizes, overlap, page attribution (spec 002, T003)."""

from __future__ import annotations

from backend.ingest.chunker import (
    CHARS_PER_TOKEN,
    MAX_TOKENS,
    OVERLAP_TOKENS,
    approx_tokens,
    chunk_pages,
)
from backend.ingest.parsers import ParsedPage


def _prose(n_paragraphs: int, words_per_paragraph: int = 80) -> str:
    paragraphs = []
    for p in range(n_paragraphs):
        words = [f"w{p}_{i}" for i in range(words_per_paragraph)]
        paragraphs.append(" ".join(words))
    return "\n\n".join(paragraphs)


def test_no_chunk_exceeds_max_tokens():
    pages = [ParsedPage(text=_prose(40), page=None)]
    chunks = chunk_pages(pages)
    assert len(chunks) > 1
    assert all(approx_tokens(c.text) <= MAX_TOKENS for c in chunks)


def test_long_single_paragraph_is_split_and_bounded():
    giant = " ".join(f"token{i}" for i in range(3000))  # one paragraph, no blank lines
    chunks = chunk_pages([ParsedPage(text=giant, page=None)])
    assert len(chunks) > 1
    assert all(approx_tokens(c.text) <= MAX_TOKENS for c in chunks)


def test_consecutive_chunks_overlap():
    chunks = chunk_pages([ParsedPage(text=_prose(40), page=None)])
    assert len(chunks) >= 2
    overlap_chars = OVERLAP_TOKENS * CHARS_PER_TOKEN
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        tail_words = prev.text[-overlap_chars:].split()[1:]  # drop the partial first word
        assert tail_words, "expected overlap text at the end of the previous chunk"
        assert tail_words[-1] in nxt.text, "overlap word missing from the next chunk"


def test_indexes_are_sequential_and_pages_preserved():
    pages = [
        ParsedPage(text=_prose(25), page=1),
        ParsedPage(text=_prose(25), page=2),
    ]
    chunks = chunk_pages(pages)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert {c.page for c in chunks} == {1, 2}
    # chunks never mix pages: page 1 chunks come before page 2 chunks
    pages_in_order = [c.page for c in chunks]
    assert pages_in_order == sorted(pages_in_order)


def test_short_document_is_one_chunk_with_no_overlap_needed():
    chunks = chunk_pages([ParsedPage(text="A short note about invoices.", page=None)])
    assert len(chunks) == 1
    assert chunks[0].text == "A short note about invoices."


def test_empty_pages_produce_no_chunks():
    assert chunk_pages([ParsedPage(text="   \n\n  ", page=3)]) == []

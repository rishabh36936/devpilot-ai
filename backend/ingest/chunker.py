"""Split parsed pages into overlapping chunks of roughly 300 to 800 tokens.

Token count is approximated as ``len(text) / 4`` characters. This is the common rule of thumb for
English prose. It is deterministic and needs no tokenizer download. Limitation: real model token
counts can differ by about 20 percent (see README, "Known limitations").

Chunks are built inside a single page, so every chunk has exactly one page number and citations stay
accurate. Paragraphs are packed first. A paragraph larger than the maximum is split on word boundaries.
Consecutive chunks share about ``OVERLAP_TOKENS`` of text so that facts across a boundary are not lost.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.ingest.parsers import ParsedPage

CHUNKER_VERSION = 1
MIN_TOKENS = 300
MAX_TOKENS = 800
OVERLAP_TOKENS = 60
CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class ChunkSpan:
    text: str
    index: int  # position within the whole document, 0-based
    page: int | None


def approx_tokens(text: str) -> int:
    return -(-len(text) // CHARS_PER_TOKEN)  # ceiling division


def chunk_pages(pages: list[ParsedPage]) -> list[ChunkSpan]:
    chunks: list[ChunkSpan] = []
    for page in pages:
        for piece in _chunk_text(page.text):
            chunks.append(ChunkSpan(text=piece, index=len(chunks), page=page.page))
    return chunks


def _chunk_text(text: str) -> list[str]:
    max_chars = MAX_TOKENS * CHARS_PER_TOKEN
    overlap_chars = OVERLAP_TOKENS * CHARS_PER_TOKEN
    units = _split_units(text, max_chars)

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n\n{unit}" if current else unit
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            chunks.append(current)
            tail = _tail_on_word_boundary(current, overlap_chars)
            current = f"{tail}\n\n{unit}" if tail and len(f"{tail}\n\n{unit}") <= max_chars else unit
        else:
            current = unit
    if current.strip():
        chunks.append(current)
    return [c.strip() for c in chunks if c.strip()]


def _split_units(text: str, max_chars: int) -> list[str]:
    """Paragraphs, with any paragraph longer than max_chars split on whitespace."""
    units: list[str] = []
    for paragraph in (p.strip() for p in text.split("\n\n")):
        if not paragraph:
            continue
        if len(paragraph) <= max_chars:
            units.append(paragraph)
            continue
        units.extend(_hard_split(paragraph, max_chars))
    return units


def _hard_split(text: str, max_chars: int) -> list[str]:
    pieces: list[str] = []
    rest = text
    while len(rest) > max_chars:
        cut = rest.rfind(" ", 0, max_chars)
        if cut <= 0:
            cut = max_chars  # no whitespace in range: split mid-word as a last resort
        pieces.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        pieces.append(rest)
    return pieces


def _tail_on_word_boundary(text: str, size: int) -> str:
    if len(text) <= size:
        return text
    start = len(text) - size
    space = text.find(" ", start)
    return text[space + 1 :] if space != -1 else ""

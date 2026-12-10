"""Parse PDF, DOCX, Markdown, and TXT into page-tagged text.

Each parser returns a list of ``ParsedPage``. ``page`` is 1-based for PDF and ``None`` for formats
without pages (DOCX, MD, TXT). Unsupported types and PDFs with no text layer raise ``ParseError``
so the caller can report the file instead of indexing it as empty.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".md", ".txt"}


class ParseError(ValueError):
    """Raised when a file cannot be turned into text. The message is safe to show to the user."""


@dataclass(frozen=True)
class ParsedPage:
    text: str
    page: int | None


def parse_file(path: Path) -> list[ParsedPage]:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ParseError(f"Unsupported file type '{suffix or 'none'}'. Use PDF, DOCX, MD, or TXT.")
    if suffix == ".pdf":
        pages = _parse_pdf(path)
    elif suffix == ".docx":
        pages = _parse_docx(path)
    else:
        pages = [ParsedPage(text=_read_text(path), page=None)]
    pages = [p for p in pages if p.text.strip()]
    if not pages:
        raise ParseError("No extractable text found. Scanned PDFs need OCR, which is not supported.")
    return pages


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError("File is not valid UTF-8 text.") from exc


def _parse_pdf(path: Path) -> list[ParsedPage]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(str(path))
    except (PdfReadError, OSError) as exc:
        raise ParseError(f"Could not open PDF: {exc}") from exc
    if reader.is_encrypted:
        raise ParseError("PDF is password-protected.")
    return [ParsedPage(text=page.extract_text() or "", page=index) for index, page in enumerate(reader.pages, start=1)]


def _parse_docx(path: Path) -> list[ParsedPage]:
    from docx import Document

    try:
        document = Document(str(path))
    except Exception as exc:  # python-docx raises several unrelated types for corrupt files
        raise ParseError(f"Could not open DOCX: {exc}") from exc
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    return [ParsedPage(text=text, page=None)]

"""Integration: document ingestion is idempotent (spec 002, T006)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from docx import Document

from backend.docstore.qdrant_store import QdrantDocStore
from backend.ingest.pipeline import ingest_directory


class FakeEmbedder:
    dim = 16

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vec(text)

    def _vec(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode()).digest()
        return [b / 255.0 + 0.01 for b in digest[: self.dim]]


@pytest.fixture
def workspace(tmp_path: Path) -> tuple[Path, QdrantDocStore]:
    docs = tmp_path / "docs"
    docs.mkdir()
    body = "\n\n".join("Section " + str(i) + ". " + "alpha beta gamma " * 60 for i in range(12))
    (docs / "guide.md").write_text(body, encoding="utf-8")
    (docs / "notes.txt").write_text("Short note about refunds within 30 days.", encoding="utf-8")
    word_doc = Document()
    for i in range(10):
        word_doc.add_paragraph("Paragraph " + str(i) + ". " + "delta epsilon zeta " * 50)
    word_doc.save(docs / "report.docx")
    return docs, QdrantDocStore(tmp_path / "chroma", collection="test_documents")


async def test_ingest_twice_does_not_duplicate(workspace):
    docs, store = workspace
    first = await ingest_directory(docs, store, FakeEmbedder())
    chunks_after_first = store.stats().chunks
    second = await ingest_directory(docs, store, FakeEmbedder())

    assert chunks_after_first > 0
    assert store.stats().chunks == chunks_after_first
    assert {r.status for r in first} == {"indexed"}
    assert {r.status for r in second} == {"unchanged"}


async def test_changed_file_replaces_old_chunks(workspace):
    docs, store = workspace
    await ingest_directory(docs, store, FakeEmbedder())
    before = store.stats().chunks
    (docs / "notes.txt").write_text("Refunds are now 14 days.", encoding="utf-8")
    results = {r.file: r for r in await ingest_directory(docs, store, FakeEmbedder())}

    assert results["notes.txt"].status == "indexed"
    assert results["guide.md"].status == "unchanged"
    assert store.stats().chunks == before  # one chunk replaced by one chunk, none left behind


async def test_identical_content_under_new_name_is_a_duplicate(workspace):
    docs, store = workspace
    await ingest_directory(docs, store, FakeEmbedder())
    (docs / "copy_of_notes.txt").write_text("Short note about refunds within 30 days.", encoding="utf-8")
    results = {r.file: r for r in await ingest_directory(docs, store, FakeEmbedder())}

    assert results["copy_of_notes.txt"].status == "duplicate"
    assert "notes.txt" in results["copy_of_notes.txt"].detail


async def test_bad_files_are_reported_not_indexed(workspace):
    docs, store = workspace
    (docs / "scan.pdf").write_bytes(b"not really a pdf")
    results = {r.file: r for r in await ingest_directory(docs, store, FakeEmbedder())}

    assert results["scan.pdf"].status == "error"
    assert results["scan.pdf"].chunks == 0

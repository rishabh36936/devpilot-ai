"""Ingest files into the document store. Idempotent: running it twice never duplicates chunks.

Per file:
1. Hash the bytes. If this file name already holds this exact content, report ``unchanged``.
2. If identical content exists under another name, report ``duplicate``. Chunk IDs are content-based,
   so storing it twice would overwrite the other file's metadata.
3. Parse, chunk, embed. Upsert the new chunks first, then delete the file's older versions. If anything
   fails before the upsert, the previous version stays searchable.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from backend.docstore.qdrant_store import ChunkRecord, QdrantDocStore
from backend.ingest.chunker import chunk_pages
from backend.ingest.ids import chunk_id, content_hash
from backend.ingest.parsers import SUPPORTED_SUFFIXES, ParseError, parse_file
from backend.rag.embeddings import DenseEmbedder

Status = Literal["indexed", "unchanged", "duplicate", "error"]


@dataclass(frozen=True)
class IngestResult:
    file: str
    status: Status
    chunks: int = 0
    detail: str = ""


async def ingest_file(
    path: Path, store: QdrantDocStore, embedder: DenseEmbedder, *, key: str | None = None
) -> IngestResult:
    """Index one file. `key` is the store key (per-user documents use an owner-scoped key); default is the file name.

    A keyed ingest skips the cross-file duplicate check: that check would reveal another owner's document names.
    """
    name = key or path.name
    doc_hash = content_hash(await asyncio.to_thread(path.read_bytes))

    if doc_hash in store.file_hashes(name):
        return IngestResult(file=name, status="unchanged", detail="already indexed with the same content")
    other = store.file_for_hash(doc_hash) if key is None else None
    if other is not None and other != name:
        return IngestResult(file=name, status="duplicate", detail=f"same content already indexed as {other}")

    try:
        pages = await asyncio.to_thread(parse_file, path)
    except ParseError as exc:
        return IngestResult(file=name, status="error", detail=str(exc))

    chunks = chunk_pages(pages)
    if not chunks:
        return IngestResult(file=name, status="error", detail="No text to index after parsing.")

    embeddings = await embedder.embed_documents([c.text for c in chunks])
    records = [
        ChunkRecord(
            id=chunk_id(doc_hash, c.index),
            text=c.text,
            embedding=vector,
            file=name,
            doc_hash=doc_hash,
            page=c.page or 0,
            chunk_index=c.index,
        )
        for c, vector in zip(chunks, embeddings, strict=True)
    ]
    store.upsert(records)
    removed = store.delete_file(name, keep_hash=doc_hash)
    detail = f"replaced {removed} older chunks" if removed else ""
    return IngestResult(file=name, status="indexed", chunks=len(records), detail=detail)


def _supported_files(root: Path) -> list[Path]:
    """Shared-library files only. The per-user folder (root/users) is indexed by /kb/me under owner-scoped keys."""
    users = root / "users"
    return sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES and users not in p.parents
    )


async def ingest_directory(root: Path, store: QdrantDocStore, embedder: DenseEmbedder) -> list[IngestResult]:
    files = await asyncio.to_thread(_supported_files, root)
    results: list[IngestResult] = []
    for path in files:
        results.append(await ingest_file(path, store, embedder))
    return results

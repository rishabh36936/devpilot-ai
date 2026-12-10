"""Chroma persistent store for document chunks.

Each chunk is one Chroma record. Its ID is the deterministic chunk ID from ``backend.ingest.ids``.
Metadata: ``file`` (display name), ``doc_hash`` (SHA-256 of the file bytes), ``page`` (1-based, 0 when
the format has no pages), and ``chunk_index``. Chroma metadata cannot hold ``None``, hence ``page=0``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb


@dataclass(frozen=True)
class ChunkRecord:
    id: str
    text: str
    embedding: list[float]
    file: str
    doc_hash: str
    page: int  # 0 = no page
    chunk_index: int


@dataclass(frozen=True)
class StoreStats:
    documents: int
    chunks: int


@dataclass(frozen=True)
class Hit:
    id: str
    text: str
    file: str
    page: int  # 0 = no page
    chunk_index: int
    score: float  # cosine similarity, 1.0 = identical direction


class ChromaDocStore:
    def __init__(self, path: str | Path, collection: str = "documents") -> None:
        Path(path).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(path))
        self._col = self._client.get_or_create_collection(name=collection, metadata={"hnsw:space": "cosine"})

    def upsert(self, records: list[ChunkRecord]) -> None:
        if not records:
            return
        self._col.upsert(
            ids=[r.id for r in records],
            embeddings=[r.embedding for r in records],  # type: ignore[arg-type]
            documents=[r.text for r in records],
            metadatas=[
                {"file": r.file, "doc_hash": r.doc_hash, "page": r.page, "chunk_index": r.chunk_index} for r in records
            ],
        )

    def delete_file(self, file: str, keep_hash: str | None = None) -> int:
        """Delete chunks for a file name. Chunks with ``keep_hash`` are kept, so the current version survives."""
        where: dict[str, Any] = {"file": file}
        if keep_hash is not None:
            where = {"$and": [{"file": file}, {"doc_hash": {"$ne": keep_hash}}]}
        found = self._col.get(where=where, include=[])
        ids = found["ids"]
        if ids:
            self._col.delete(ids=ids)
        return len(ids)

    def file_hashes(self, file: str) -> set[str]:
        found = self._col.get(where={"file": file}, include=["metadatas"])
        return {m["doc_hash"] for m in (found["metadatas"] or [])}

    def file_for_hash(self, doc_hash: str) -> str | None:
        """Return the display name already holding this exact content, if any."""
        found = self._col.get(where={"doc_hash": doc_hash}, limit=1, include=["metadatas"])
        metas = found["metadatas"] or []
        return str(metas[0]["file"]) if metas else None

    def stats(self) -> StoreStats:
        total = self._col.count()
        if total == 0:
            return StoreStats(documents=0, chunks=0)
        metas = self._col.get(include=["metadatas"])["metadatas"] or []
        return StoreStats(documents=len({m["doc_hash"] for m in metas}), chunks=total)

    def chunks_for_file(self, file: str) -> list[Hit]:
        """All chunks of one file in document order. Score is 1.0 because no query was run."""
        found = self._col.get(where={"file": file}, include=["documents", "metadatas"])
        rows = [
            Hit(
                id=found["ids"][i],
                text=(found["documents"] or [])[i] or "",
                file=str(m["file"]),
                page=int(m["page"]),
                chunk_index=int(m["chunk_index"]),
                score=1.0,
            )
            for i, m in enumerate(found["metadatas"] or [])
        ]
        return sorted(rows, key=lambda h: h.chunk_index)

    def file_summaries(self) -> list[dict[str, Any]]:
        """One row per indexed file: name, chunk count, page count (0 if no pages), content hash."""
        found = self._col.get(include=["metadatas"])
        by_file: dict[str, dict[str, Any]] = {}
        for m in found["metadatas"] or []:
            row = by_file.setdefault(
                str(m["file"]),
                {"file": str(m["file"]), "chunks": 0, "pages": set(), "doc_hash": str(m["doc_hash"])},
            )
            row["chunks"] += 1
            if int(m["page"]):
                row["pages"].add(int(m["page"]))
        out = []
        for row in sorted(by_file.values(), key=lambda r: r["file"]):
            out.append({**row, "pages": len(row["pages"])})
        return out

    def query(self, embedding: list[float], k: int) -> list[Hit]:
        """Top-k chunks by cosine similarity. Each hit carries its score (1.0 = identical direction)."""
        if self._col.count() == 0:
            return []
        res = self._col.query(
            query_embeddings=[embedding], n_results=k, include=["documents", "metadatas", "distances"]
        )  # type: ignore[list-item]
        ids = res["ids"][0]
        docs = res["documents"][0] or []
        metas = res["metadatas"][0] or []
        dists = res["distances"][0] or []
        return [
            Hit(
                id=ids[i],
                text=docs[i],
                file=str(metas[i]["file"]),
                page=int(metas[i]["page"]),
                chunk_index=int(metas[i]["chunk_index"]),
                score=1.0 - float(dists[i]),
            )
            for i in range(len(ids))
        ]

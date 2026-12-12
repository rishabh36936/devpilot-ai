"""Qdrant store for document chunks (spec 002). Same interface as the former Chroma store.

Runs in Qdrant's embedded local mode (a folder on disk, no server) by default, and in server mode when
a URL is given. Point IDs are the deterministic chunk IDs from backend.ingest.ids. Payload: file,
doc_hash, page (0 = no page), chunk_index, text.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from qdrant_client import QdrantClient, models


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


def _file_filter(file: str) -> models.Filter:
    return models.Filter(must=[models.FieldCondition(key="file", match=models.MatchValue(value=file))])


def _hit(point_id: Any, payload: dict[str, Any], score: float) -> Hit:
    return Hit(
        id=str(point_id),
        text=str(payload.get("text", "")),
        file=str(payload["file"]),
        page=int(payload.get("page", 0)),
        chunk_index=int(payload.get("chunk_index", 0)),
        score=score,
    )


class QdrantDocStore:
    def __init__(
        self,
        path: str | Path | None = None,
        collection: str = "documents",
        url: str = "",
        api_key: str | None = None,
    ) -> None:
        if url:
            self._client = QdrantClient(url=url, api_key=api_key, timeout=30)
        else:
            if path is None:
                raise ValueError("either a local path or a Qdrant URL is required")
            Path(path).mkdir(parents=True, exist_ok=True)
            self._client = QdrantClient(path=str(path))
        self._name = collection

    def _exists(self) -> bool:
        return self._client.collection_exists(self._name)

    def _scroll(self, flt: models.Filter | None = None) -> list[Any]:
        """Every matching point, page by page. Sized for a document library, not web scale."""
        if not self._exists():
            return []
        points: list[Any] = []
        offset = None
        while True:
            batch, offset = self._client.scroll(
                collection_name=self._name,
                scroll_filter=flt,
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            points.extend(batch)
            if offset is None:
                return points

    def upsert(self, records: list[ChunkRecord]) -> None:
        if not records:
            return
        if not self._exists():
            self._client.create_collection(
                collection_name=self._name,
                vectors_config=models.VectorParams(size=len(records[0].embedding), distance=models.Distance.COSINE),
            )
        points = [
            models.PointStruct(
                id=r.id,
                vector=r.embedding,
                payload={
                    "file": r.file,
                    "doc_hash": r.doc_hash,
                    "page": r.page,
                    "chunk_index": r.chunk_index,
                    "text": r.text,
                },
            )
            for r in records
        ]
        self._client.upsert(collection_name=self._name, points=points, wait=True)

    def delete_file(self, file: str, keep_hash: str | None = None) -> int:
        """Delete a file's chunks. Chunks with keep_hash survive, so the current version is kept."""
        flt = _file_filter(file)
        if keep_hash is not None:
            flt = models.Filter(
                must=[models.FieldCondition(key="file", match=models.MatchValue(value=file))],
                must_not=[models.FieldCondition(key="doc_hash", match=models.MatchValue(value=keep_hash))],
            )
        ids = [p.id for p in self._scroll(flt)]
        if ids:
            self._client.delete(collection_name=self._name, points_selector=models.PointIdsList(points=ids), wait=True)
        return len(ids)

    def file_hashes(self, file: str) -> set[str]:
        return {str(p.payload["doc_hash"]) for p in self._scroll(_file_filter(file))}

    def file_for_hash(self, doc_hash: str) -> str | None:
        """The display name already holding this exact content, if any."""
        flt = models.Filter(must=[models.FieldCondition(key="doc_hash", match=models.MatchValue(value=doc_hash))])
        found = self._scroll(flt)
        return str(found[0].payload["file"]) if found else None

    def stats(self) -> StoreStats:
        points = self._scroll()
        return StoreStats(documents=len({p.payload["doc_hash"] for p in points}), chunks=len(points))

    def chunks_for_file(self, file: str) -> list[Hit]:
        """All chunks of one file in document order. Score is 1.0 because no query was run."""
        rows = [_hit(p.id, p.payload or {}, 1.0) for p in self._scroll(_file_filter(file))]
        return sorted(rows, key=lambda h: h.chunk_index)

    def file_summaries(self) -> list[dict[str, Any]]:
        """One row per indexed file: name, chunk count, page count (0 if no pages), content hash."""
        by_file: dict[str, dict[str, Any]] = {}
        for p in self._scroll():
            payload = p.payload or {}
            name = str(payload["file"])
            row = by_file.setdefault(
                name, {"file": name, "chunks": 0, "pages": set(), "doc_hash": str(payload["doc_hash"])}
            )
            row["chunks"] += 1
            if int(payload.get("page", 0)):
                row["pages"].add(int(payload["page"]))
        return [{**row, "pages": len(row["pages"])} for row in sorted(by_file.values(), key=lambda r: r["file"])]

    def query(self, embedding: list[float], k: int) -> list[Hit]:
        """Top-k chunks by cosine similarity. Each hit carries its score."""
        if not self._exists():
            return []
        result = self._client.query_points(collection_name=self._name, query=embedding, limit=k, with_payload=True)
        return [_hit(p.id, p.payload or {}, float(p.score)) for p in result.points]

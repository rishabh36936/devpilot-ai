"""Qdrant vector store: one collection, named dense + sparse (BM25, IDF) vectors, filterable payload."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from qdrant_client import AsyncQdrantClient, models

from backend.core.config import Settings

NS = uuid.UUID("6f1c3a52-9d0e-4d58-8b8e-3b1d9a7f0c11")
DENSE, SPARSE = "dense", "bm25"
UPSERT_BATCH_SIZE = 256


def point_id(repo: str, branch: str, path: str, idx: int) -> str:
    return str(uuid.uuid5(NS, f"{repo}|{branch}|{path}|{idx}"))


@dataclass
class Filters:
    repo: str | None = None
    branch: str | None = None
    languages: list[str] | None = None
    path_prefix: str | None = None
    chunk_types: list[str] | None = None
    repos: list[str] | None = None  # ACL: restrict to these repos

    def to_qdrant(self) -> models.Filter | None:
        must: list[models.Condition] = []
        if self.repo:
            must.append(models.FieldCondition(key="repo", match=models.MatchValue(value=self.repo)))
        if self.repos is not None:
            must.append(models.FieldCondition(key="repo", match=models.MatchAny(any=self.repos or ["__none__"])))
        if self.branch:
            must.append(models.FieldCondition(key="branch", match=models.MatchValue(value=self.branch)))
        if self.languages:
            must.append(models.FieldCondition(key="language", match=models.MatchAny(any=self.languages)))
        if self.chunk_types:
            must.append(models.FieldCondition(key="chunk_type", match=models.MatchAny(any=self.chunk_types)))
        if self.path_prefix:
            must.append(
                models.FieldCondition(key="path_prefixes", match=models.MatchValue(value=self.path_prefix.strip("/")))
            )
        return models.Filter(must=must) if must else None


def path_prefixes(path: str) -> list[str]:
    parts = path.split("/")
    return ["/".join(parts[: i + 1]) for i in range(len(parts))]


class VectorStore:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.collection = settings.qdrant_collection
        if settings.qdrant_url:
            self.client = AsyncQdrantClient(
                url=settings.qdrant_url, api_key=settings.qdrant_api_key.get_secret_value() or None, timeout=30
            )
        else:
            self.client = AsyncQdrantClient(path=settings.qdrant_local_path)
        self._ready = False

    async def ensure(self) -> None:
        if self._ready:
            return
        if not await self.client.collection_exists(self.collection):
            await self.client.create_collection(
                self.collection,
                vectors_config={DENSE: models.VectorParams(size=self.s.embedding_dim, distance=models.Distance.COSINE)},
                sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
            )
            if self.s.qdrant_url:  # payload indexes are no-ops in local mode
                for k in ("repo", "branch", "language", "chunk_type", "path", "path_prefixes"):
                    await self.client.create_payload_index(self.collection, k, models.PayloadSchemaType.KEYWORD)
        self._ready = True

    async def upsert(
        self,
        ids: list[str],
        dense: list[list[float]],
        sparse: list[tuple[list[int], list[float]]],
        payloads: list[dict[str, Any]],
    ) -> None:
        await self.ensure()
        pts = [
            models.PointStruct(
                id=i, vector={DENSE: d, SPARSE: models.SparseVector(indices=s[0], values=s[1])}, payload=p
            )
            for i, d, s, p in zip(ids, dense, sparse, payloads, strict=True)
        ]
        for k in range(0, len(pts), UPSERT_BATCH_SIZE):
            await self.client.upsert(self.collection, pts[k : k + UPSERT_BATCH_SIZE], wait=True)

    async def delete_file(self, repo: str, branch: str, path: str) -> None:
        await self.delete_files(repo, branch, [path])

    async def delete_files(self, repo: str, branch: str, paths: list[str]) -> None:
        """Delete points for a set of exact paths with one scoped Qdrant request."""
        paths = sorted(set(paths))
        if not paths:
            return
        await self.ensure()
        await self.client.delete(
            self.collection,
            models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(key="repo", match=models.MatchValue(value=repo)),
                        models.FieldCondition(key="branch", match=models.MatchValue(value=branch)),
                        models.FieldCondition(key="path", match=models.MatchAny(any=paths)),
                    ]
                )
            ),
            wait=True,
        )

    async def delete_repo(self, repo: str) -> None:
        await self.ensure()
        await self.client.delete(
            self.collection,
            models.FilterSelector(
                filter=models.Filter(must=[models.FieldCondition(key="repo", match=models.MatchValue(value=repo))])
            ),
            wait=True,
        )

    async def search_dense(self, vec: list[float], flt: Filters, limit: int) -> list[models.ScoredPoint]:
        await self.ensure()
        r = await self.client.query_points(
            self.collection, query=vec, using=DENSE, query_filter=flt.to_qdrant(), limit=limit, with_payload=True
        )
        return r.points

    async def search_sparse(
        self, sv: tuple[list[int], list[float]], flt: Filters, limit: int
    ) -> list[models.ScoredPoint]:
        await self.ensure()
        if not sv[0]:
            return []
        r = await self.client.query_points(
            self.collection,
            query=models.SparseVector(indices=sv[0], values=sv[1]),
            using=SPARSE,
            query_filter=flt.to_qdrant(),
            limit=limit,
            with_payload=True,
        )
        return r.points

    async def find_symbols(self, names: list[str], flt: Filters, limit: int = 10) -> list[models.Record]:
        """Exact symbol-name lookup (qualified `Class.method`, bare `Class`, or `method` suffix)."""
        await self.ensure()
        if not names:
            return []
        base = flt.to_qdrant()
        must = list(base.must) if base and base.must else []  # type: ignore[arg-type]
        recs, _ = await self.client.scroll(
            self.collection,
            scroll_filter=models.Filter(
                must=must, should=[models.FieldCondition(key="symbol", match=models.MatchAny(any=names))]
            ),
            limit=limit,
            with_payload=True,
        )
        return [r for r in recs if r.payload and r.payload.get("symbol") in names]

    async def chunks_for_path(self, repo: str, branch: str, path: str, limit: int = 200) -> list[dict[str, Any]]:
        await self.ensure()
        flt = models.Filter(
            must=[
                models.FieldCondition(key="repo", match=models.MatchValue(value=repo)),
                models.FieldCondition(key="branch", match=models.MatchValue(value=branch)),
                models.FieldCondition(key="path", match=models.MatchValue(value=path)),
            ]
        )
        recs, _ = await self.client.scroll(self.collection, scroll_filter=flt, limit=limit, with_payload=True)
        return sorted((r.payload or {} for r in recs), key=lambda p: p.get("start_line", 0))

    async def count(self, flt: Filters | None = None) -> int:
        await self.ensure()
        return (
            await self.client.count(self.collection, count_filter=flt.to_qdrant() if flt else None, exact=True)
        ).count

    async def stats(self) -> dict[str, Any]:
        await self.ensure()
        return {
            "points": await self.count(),
            "collection": self.collection,
            "mode": "server" if self.s.qdrant_url else "local",
        }

    async def aclose(self) -> None:
        await self.client.close()

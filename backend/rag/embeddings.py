"""Embedding, sparse (BM25) and cross-encoder models.

Default: local ONNX via fastembed (CPU, no GPU, ~130 MB dense + ~90 MB reranker, fits 1 GB). OpenRouter embeddings
are available behind the same interface (see docs/rag-design.md for why they are not the default).
"""

from __future__ import annotations

import asyncio
import re
import threading
from typing import Any, Protocol

import httpx

from backend.core.config import Settings
from backend.core.errors import ConfigurationError, UpstreamError

_lock = threading.Lock()

# Hard cap on the text sent to any embedder. One giant line (minified JS, generated code) can exceed the model's
# 8192-token limit; the stored chunk keeps its full text, only the embedding input is truncated.
MAX_EMBED_CHARS = 6000


def _cap(texts: list[str]) -> list[str]:
    return [t[:MAX_EMBED_CHARS] for t in texts]


class DenseEmbedder(Protocol):
    dim: int

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    async def embed_query(self, text: str) -> list[float]: ...


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def expand_identifiers(text: str) -> str:
    """Append sub-tokens of camelCase / snake_case identifiers so BM25 matches `findUserById` for 'find user'."""
    toks = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", text))
    extra: list[str] = []
    for t in toks:
        parts = [p for p in re.split(r"_+", _CAMEL.sub("_", t)) if p]
        if len(parts) > 1:
            extra.extend(p.lower() for p in parts)
    return text + ("\n" + " ".join(extra) if extra else "")


class FastEmbedDense:
    def __init__(self, settings: Settings) -> None:
        from fastembed import TextEmbedding

        kw: dict[str, Any] = {"cache_dir": settings.fastembed_cache_dir} if settings.fastembed_cache_dir else {}
        self._m = TextEmbedding(settings.embedding_model, **kw)
        self.dim = settings.embedding_dim
        self.batch_size = settings.fastembed_batch_size

    def _doc(self, texts: list[str]) -> list[list[float]]:
        with _lock:
            return [v.tolist() for v in self._m.passage_embed(_cap(texts), batch_size=self.batch_size)]

    def _q(self, text: str) -> list[float]:
        with _lock:
            return next(iter(self._m.query_embed(text[:MAX_EMBED_CHARS]))).tolist()

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await asyncio.to_thread(self._doc, texts) if texts else []

    async def embed_query(self, text: str) -> list[float]:
        return await asyncio.to_thread(self._q, text)


class OpenRouterDense:
    """OpenAI-compatible /embeddings on OpenRouter. Model must be listed at /api/v1/embeddings/models."""

    def __init__(self, settings: Settings) -> None:
        if not settings.openrouter_api_key.get_secret_value():
            raise ConfigurationError("OPENROUTER_API_KEY required for EMBEDDING_PROVIDER=openrouter")
        self.s, self.dim = settings, settings.embedding_dim
        self._c = httpx.AsyncClient(base_url=settings.openrouter_base_url, timeout=60)

    async def _one(self, batch: list[str]) -> list[list[float]]:
        for attempt in range(4):
            r = await self._c.post(
                "/embeddings",
                json={"model": self.s.embedding_model, "input": batch},
                headers={"Authorization": f"Bearer {self.s.openrouter_api_key.get_secret_value()}"},
            )
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            body = r.json()
            if r.status_code != 200 or "data" not in body:
                raise UpstreamError(f"OpenRouter embeddings failed: {str(body.get('error', r.status_code))[:200]}")
            return [d["embedding"] for d in sorted(body["data"], key=lambda d: d["index"])]
        raise UpstreamError("OpenRouter embeddings failed after retries")

    async def _call(self, texts: list[str]) -> list[list[float]]:
        """Batches of 96 sent concurrently (max 4 in flight); order preserved."""
        sem = asyncio.Semaphore(4)

        async def run(batch: list[str]) -> list[list[float]]:
            async with sem:
                return await self._one(batch)

        capped = _cap(texts)
        parts = await asyncio.gather(*(run(capped[i : i + 96]) for i in range(0, len(capped), 96)))
        return [v for p in parts for v in p]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._call(texts) if texts else []

    async def embed_query(self, text: str) -> list[float]:
        return (await self._call([text]))[0]


class SparseEncoder:
    """BM25 sparse vectors (IDF applied server-side by Qdrant via Modifier.IDF)."""

    def __init__(self, settings: Settings) -> None:
        from fastembed import SparseTextEmbedding

        kw: dict[str, Any] = {"cache_dir": settings.fastembed_cache_dir} if settings.fastembed_cache_dir else {}
        self._m = SparseTextEmbedding(settings.sparse_model, **kw)

    def _docs(self, texts: list[str]) -> list[tuple[list[int], list[float]]]:
        with _lock:
            return [
                (e.indices.tolist(), e.values.tolist()) for e in self._m.embed([expand_identifiers(t) for t in texts])
            ]

    def _q(self, text: str) -> tuple[list[int], list[float]]:
        with _lock:
            e = next(iter(self._m.query_embed(expand_identifiers(text))))
            return e.indices.tolist(), e.values.tolist()

    async def encode_documents(self, texts: list[str]) -> list[tuple[list[int], list[float]]]:
        return await asyncio.to_thread(self._docs, texts) if texts else []

    async def encode_query(self, text: str) -> tuple[list[int], list[float]]:
        return await asyncio.to_thread(self._q, text)


class CrossEncoderReranker:
    def __init__(self, settings: Settings) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        kw: dict[str, Any] = {"cache_dir": settings.fastembed_cache_dir} if settings.fastembed_cache_dir else {}
        self._m = TextCrossEncoder(settings.reranker_model, **kw)

    def _score(self, query: str, docs: list[str]) -> list[float]:
        with _lock:
            return [float(x) for x in self._m.rerank(query, docs)]

    async def score(self, query: str, docs: list[str]) -> list[float]:
        return await asyncio.to_thread(self._score, query, docs) if docs else []


def build_dense(settings: Settings) -> DenseEmbedder:
    return OpenRouterDense(settings) if settings.embedding_provider == "openrouter" else FastEmbedDense(settings)


def prefetch(settings: Settings) -> None:
    """Build-time model download."""
    FastEmbedDense(settings)
    SparseEncoder(settings)
    CrossEncoderReranker(settings)

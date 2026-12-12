"""Per-user knowledge base: owner-scoped store keys, URL fetching, and hybrid (dense + BM25) retrieval.

Every stored document key is "user:<owner_id>:<file name>", so two users can hold the same file name without
colliding. Ownership is recorded in the kb_documents table; routes filter by owner_id before touching the store.
"""

from __future__ import annotations

import ipaddress
import math
import re
import socket
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import httpx

from backend.docstore.qdrant_store import Hit, QdrantDocStore
from backend.ingest.parsers import SUPPORTED_SUFFIXES
from backend.rag.embeddings import DenseEmbedder

KEY_PREFIX = "user:"
MAX_BYTES = 20 * 1024 * 1024
RRF_K = 60
_TOKEN = re.compile(r"[a-z0-9_]+")
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def doc_key(owner_id: str, name: str) -> str:
    return KEY_PREFIX + owner_id + ":" + name


def display_name(key: str) -> str:
    parts = key.split(":", 2)
    return parts[2] if key.startswith(KEY_PREFIX) and len(parts) == 3 else key


class UrlRejected(ValueError):
    """The URL cannot be fetched: bad scheme, private address, unsupported type, too large, or an HTTP error."""


def assert_public_host(host: str) -> None:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise UrlRejected("the host does not resolve") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise UrlRejected("private or local addresses are not allowed")


def name_from_url(url: str) -> str:
    """A safe file name from the URL path. Raises UrlRejected when the suffix is not a supported type."""
    raw = Path(unquote(urlparse(url).path)).name
    name = _UNSAFE.sub("_", raw).strip("._") or "document"
    if Path(name).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise UrlRejected("the URL must point to a PDF, DOCX, Markdown or text file")
    return name


async def fetch_url(url: str, client: httpx.AsyncClient | None = None) -> tuple[str, bytes]:
    """Download a document. Only http(s) to public hosts, redirects are not followed, size is capped."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise UrlRejected("only http and https URLs are supported")
    assert_public_host(parsed.hostname)
    name = name_from_url(url)
    own = client is None
    http = client or httpx.AsyncClient(timeout=httpx.Timeout(20.0), follow_redirects=False)
    try:
        async with http.stream("GET", url) as resp:
            if resp.status_code != 200:
                raise UrlRejected(f"the server answered HTTP {resp.status_code}")
            chunks: list[bytes] = []
            size = 0
            async for part in resp.aiter_bytes():
                size += len(part)
                if size > MAX_BYTES:
                    raise UrlRejected("the file is larger than 20 MB")
                chunks.append(part)
    except httpx.HTTPError as e:
        raise UrlRejected(f"the download failed ({type(e).__name__})") from e
    finally:
        if own:
            await http.aclose()
    data = b"".join(chunks)
    if not data:
        raise UrlRejected("the file is empty")
    return name, data


def _bm25_rank(query: str, docs: list[tuple[str, str]]) -> dict[str, float]:
    """BM25 score per chunk id. docs: (id, text). Plain Okapi BM25 with k1=1.5, b=0.75."""
    q_terms = set(_TOKEN.findall(query.lower()))
    if not q_terms or not docs:
        return {}
    tokenised = {i: _TOKEN.findall(t.lower()) for i, t in docs}
    n = len(tokenised)
    avg_len = sum(len(v) for v in tokenised.values()) / n or 1.0
    df: Counter[str] = Counter()
    for toks in tokenised.values():
        df.update(q_terms & set(toks))
    scores: dict[str, float] = {}
    for i, toks in tokenised.items():
        tf = Counter(toks)
        s = 0.0
        for term in q_terms:
            if not tf[term]:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            norm = tf[term] * 2.5 / (tf[term] + 1.5 * (0.25 + 0.75 * len(toks) / avg_len))
            s += idf * norm
        if s > 0:
            scores[i] = s
    return scores


async def hybrid_search(
    query: str,
    keys: list[str],
    store: QdrantDocStore,
    embedder: DenseEmbedder,
    k: int = 6,
) -> list[dict[str, Any]]:
    """Dense (cosine) and BM25 rankings over one user's chunks, fused with reciprocal rank fusion.

    `keys` is the caller's own document keys (from the DB). Hits from any other key are dropped here too.
    """
    allowed = set(keys)
    if not allowed or not query.strip():
        return []
    vector = await embedder.embed_query(query)
    dense_hits: list[Hit] = [h for h in store.query(vector, max(k * 5, 30)) if h.file in allowed]
    corpus: dict[str, Hit] = {}
    for key in allowed:
        for h in store.chunks_for_file(key):
            corpus[f"{key}#{h.chunk_index}"] = h
    bm25 = _bm25_rank(query, [(cid, h.text) for cid, h in corpus.items()])
    dense_rank = {f"{h.file}#{h.chunk_index}": (r + 1, h) for r, h in enumerate(dense_hits)}
    bm25_order = sorted(bm25, key=lambda cid: -bm25[cid])
    bm25_rank = {cid: r + 1 for r, cid in enumerate(bm25_order)}
    fused: dict[str, float] = {}
    for cid, (rank, _) in dense_rank.items():
        fused[cid] = fused.get(cid, 0.0) + 1 / (RRF_K + rank)
    for cid, rank in bm25_rank.items():
        fused[cid] = fused.get(cid, 0.0) + 1 / (RRF_K + rank)
    out: list[dict[str, Any]] = []
    for cid in sorted(fused, key=lambda c: -fused[c])[:k]:
        hit = dense_rank[cid][1] if cid in dense_rank else corpus[cid]
        out.append(
            {
                "document": display_name(hit.file),
                "page": hit.page,
                "chunk_index": hit.chunk_index,
                "text": hit.text[:600],
                "dense_score": round(hit.score, 4) if cid in dense_rank else None,
                "dense_rank": dense_rank[cid][0] if cid in dense_rank else None,
                "bm25_score": round(bm25[cid], 4) if cid in bm25 else None,
                "bm25_rank": bm25_rank.get(cid),
                "fused_score": round(fused[cid], 6),
            }
        )
    return out

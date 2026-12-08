"""Hybrid retrieval: classify -> rewrite -> dense + BM25 -> RRF -> filter -> dedup -> rerank -> compress -> cite.

Every stage is switchable through RetrievalConfig so strategies can be compared in eval/.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.core.secrets_scan import redact
from backend.integrations.llm.base import LLMProvider
from backend.observability.logging import get_logger
from backend.rag.store import Filters
from backend.services.container import Container

log = get_logger("retrieval")

Mode = Literal["vector", "bm25", "hybrid", "hybrid_rerank"]
STOP = set(
    "a an the is are was were be been of to in on for and or how what why where when which who does do did i we you it this that "
    "with from by as at can could should would please show me tell about my our get use used using code file files repo".split()
)


@dataclass
class RetrievalConfig:
    mode: Mode = "hybrid_rerank"
    top_k: int = 6  # final hits
    candidates: int = 30  # per retriever before fusion
    rerank_pool: int = 12  # fused candidates sent to the cross-encoder
    rrf_k: int = 60
    dense_weight: float = 1.0
    sparse_weight: float = 1.0
    rewrite: bool = False
    compress: bool = True
    dedup: bool = True
    max_context_tokens: int = 4500
    max_chunk_chars: int = 1400  # after compression
    min_rerank_logit: float = -9.0  # evidence gate (cross-encoder logit)
    min_keyword_coverage: float = 0.4  # evidence gate (lexical)
    class_boost: float = 1.25
    symbol_weight: float = 2.0


class RewriteOut(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=4, description="Search queries for code/docs retrieval")
    keywords: list[str] = Field(default_factory=list, description="Identifiers or exact terms likely in the code")


@dataclass
class Hit:
    id: str
    repo: str
    branch: str
    path: str
    symbol: str
    chunk_type: str
    language: str
    start_line: int
    end_line: int
    commit_sha: str
    text: str  # possibly compressed
    full_text: str = field(repr=False, default="")
    score: float = 0.0  # final ordering score (rerank logit or fused RRF)
    relevance: float = 0.0  # 0..1 for display (relative within the result set)
    dense_rank: int | None = None
    sparse_rank: int | None = None
    rerank_logit: float | None = None

    def citation(self, n: int | None = None) -> dict[str, Any]:
        return {
            "n": n,
            "repo": self.repo,
            "branch": self.branch,
            "path": self.path,
            "symbol": self.symbol,
            "chunk_type": self.chunk_type,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "commit_sha": self.commit_sha,
            "score": round(self.relevance, 4),
            "snippet": self.text[:600],
        }


@dataclass
class RetrievalResult:
    query: str
    query_class: str
    queries: list[str]
    hits: list[Hit]
    evidence_ok: bool
    evidence_note: str
    timings_ms: dict[str, int]
    config: dict[str, Any]

    def citations(self) -> list[dict[str, Any]]:
        return [h.citation(i + 1) for i, h in enumerate(self.hits)]


# ---------------------------------------------------------------- classification
def classify_query(q: str) -> str:
    ql = q.lower()
    if re.search(
        r"traceback|exception|stack ?trace|\bat [\w.$]+\([\w.]+:\d+\)|error:|nullpointer|segfault|\bpanic\b", ql
    ):
        return "error"
    if re.search(r"workflow|pipeline|\bci\b|github actions|build (?:fail|broke)|job (?:fail|log)|\bdeploy", ql):
        return "ci"
    if re.search(
        r"readme|document|docs?\b|guide|tutorial|how (?:do|to|can) (?:i|we) (?:install|configure|set ?up|run|use)|getting started|changelog",
        ql,
    ):
        return "doc"
    if re.search(
        r"[a-z]+[A-Z]\w+|\w+_\w+|\w+\(\)|\bclass\b|\bmethod\b|\bfunction\b|\bimplement|\bwhere is\b|\bdefined\b", q
    ):
        return "code"
    return "general"


def _boost(cls: str, h: Hit) -> float:
    if cls == "doc" and h.language == "markdown":
        return 1.0
    if cls == "ci" and (".github/workflows" in h.path or h.language == "yaml"):
        return 1.0
    if cls in ("code", "error") and h.language not in ("markdown", "text", "json"):
        return 1.0
    return 0.0


def identifiers(q: str) -> list[str]:
    """Code-like tokens in the query: CamelCase, snake_case, dotted.names (and their last segment)."""
    out: list[str] = []
    for t in re.findall(r"[A-Za-z_][A-Za-z0-9_.]{3,}", q):
        t = t.strip(".")
        if re.search(r"[a-z][A-Z]|^[A-Z][a-z]+[A-Z]|_", t) or "." in t:
            out.append(t)
            if "." in t:
                out.append(t.rsplit(".", 1)[1])
    return list(dict.fromkeys(out))


def keywords(q: str) -> list[str]:
    toks = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", q)
    out: list[str] = []
    for t in toks:
        if t.lower() in STOP:
            continue
        out.append(t.lower())
        parts = [p.lower() for p in re.split(r"_+|(?<=[a-z0-9])(?=[A-Z])", t) if len(p) > 2]
        if len(parts) > 1:
            out.extend(parts)
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- compression / dedup
def compress_text(text: str, q_terms: list[str], max_chars: int) -> str:
    """Extractive contextual compression: keep the signature + the lines most related to the query (with neighbours)."""
    if len(text) <= max_chars:
        return text
    lines = text.splitlines()
    scores = [sum(1 for t in q_terms if t in ln.lower()) for ln in lines]
    keep: set[int] = {0}
    for i, sc in sorted(enumerate(scores), key=lambda x: -x[1]):
        if sc == 0:
            break
        keep.update({max(0, i - 1), i, min(len(lines) - 1, i + 1)})
        if sum(len(lines[j]) + 1 for j in keep) >= max_chars:
            break
    if len(keep) == 1:
        keep.update(range(min(len(lines), max(3, max_chars // 60))))
    out: list[str] = []
    prev = -1
    budget = max_chars
    for j in sorted(keep):
        if budget <= 0:
            break
        if prev != -1 and j != prev + 1:
            out.append("    # ...")
        out.append(lines[j][:budget])
        budget -= len(lines[j]) + 1
        prev = j
    return "\n".join(out)


def _tokset(t: str) -> set[str]:
    return set(re.findall(r"\w+", t.lower()))


def dedup_hits(hits: list[Hit]) -> list[Hit]:
    seen_hash: set[str] = set()
    kept: list[Hit] = []
    for h in hits:
        digest = hashlib.sha1(re.sub(r"\s+", " ", h.full_text).encode(), usedforsecurity=False).hexdigest()
        if digest in seen_hash:
            continue
        if any(
            k.repo == h.repo and k.path == h.path and k.start_line <= h.start_line and h.end_line <= k.end_line
            for k in kept
        ):
            continue  # contained in a better-ranked chunk of the same file
        ts = _tokset(h.full_text)
        if any(len(ts & (kt := _tokset(k.full_text))) / max(1, len(ts | kt)) > 0.9 for k in kept):
            continue
        seen_hash.add(digest)
        kept.append(h)
    return kept


def _hit_from_payload(pid: str, p: dict[str, Any]) -> Hit:
    return Hit(
        id=str(pid),
        repo=p["repo"],
        branch=p["branch"],
        path=p["path"],
        symbol=p.get("symbol", ""),
        chunk_type=p.get("chunk_type", ""),
        language=p.get("language", ""),
        start_line=p.get("start_line", 0),
        end_line=p.get("end_line", 0),
        commit_sha=p.get("commit_sha", ""),
        text=p["text"],
        full_text=p["text"],
    )


# ---------------------------------------------------------------- retriever
class Retriever:
    def __init__(self, c: Container) -> None:
        self.c = c

    async def rewrite(self, query: str, llm: LLMProvider) -> RewriteOut:
        msgs = [
            {
                "role": "system",
                "content": "You rewrite engineering questions into search queries for a code search engine "
                "(BM25 + embeddings). Return 1-3 short queries (original intent, identifier-focused, doc-focused) and likely "
                "identifier keywords. Do not answer the question.",
            },
            {"role": "user", "content": query[:1500]},
        ]
        return await asyncio.wait_for(
            llm.structured(
                msgs, RewriteOut, model=self.c.settings.llm_fast_model, max_tokens=300, purpose="rewrite", timeout_s=10
            ),
            timeout=12,
        )

    async def _search_one(self, q: str, flt: Filters, cfg: RetrievalConfig) -> tuple[dict[str, Hit], dict[str, float]]:
        hits: dict[str, Hit] = {}
        fused: dict[str, float] = {}
        want_dense = cfg.mode in ("vector", "hybrid", "hybrid_rerank")
        want_sparse = cfg.mode in ("bm25", "hybrid", "hybrid_rerank")
        tasks: list[Any] = []
        if want_dense:
            tasks.append(self._dense(q, flt, cfg))
        if want_sparse:
            tasks.append(self._sparse(q, flt, cfg))
        results = await asyncio.gather(*tasks)
        if cfg.mode in ("hybrid", "hybrid_rerank"):  # exact symbol mentions are strong evidence
            ids = identifiers(q)
            if ids:
                for rank, p in enumerate(await self.c.store.find_symbols(ids, flt)):
                    h = hits.setdefault(str(p.id), _hit_from_payload(str(p.id), p.payload or {}))
                    fused[str(p.id)] = fused.get(str(p.id), 0.0) + cfg.symbol_weight / (cfg.rrf_k + rank + 1)
        idx = 0
        for kind, weight in (("dense", cfg.dense_weight), ("sparse", cfg.sparse_weight)):
            if (kind == "dense" and not want_dense) or (kind == "sparse" and not want_sparse):
                continue
            for rank, p in enumerate(results[idx]):
                h = hits.setdefault(str(p.id), _hit_from_payload(p.id, p.payload))
                if kind == "dense":
                    h.dense_rank = rank + 1 if h.dense_rank is None else min(h.dense_rank, rank + 1)
                else:
                    h.sparse_rank = rank + 1 if h.sparse_rank is None else min(h.sparse_rank, rank + 1)
                fused[str(p.id)] = fused.get(str(p.id), 0.0) + weight / (cfg.rrf_k + rank + 1)
            idx += 1
        return hits, fused

    async def _dense(self, q: str, flt: Filters, cfg: RetrievalConfig) -> list[Any]:
        return await self.c.store.search_dense(await self.c.dense.embed_query(q), flt, cfg.candidates)

    async def _sparse(self, q: str, flt: Filters, cfg: RetrievalConfig) -> list[Any]:
        return await self.c.store.search_sparse(await self.c.sparse.encode_query(q), flt, cfg.candidates)

    async def retrieve(
        self, query: str, flt: Filters, cfg: RetrievalConfig | None = None, llm: LLMProvider | None = None
    ) -> RetrievalResult:
        cfg = cfg or RetrievalConfig()
        timings: dict[str, int] = {}
        t0 = time.monotonic()
        qclass = classify_query(query)
        queries = [query]
        extra_kw: list[str] = []
        if cfg.rewrite and llm is not None:
            try:
                rw = await self.rewrite(query, llm)
                queries = list(dict.fromkeys([query, *rw.queries]))[:4]
                extra_kw = rw.keywords
            except Exception as e:  # rewrite is an optimisation; never block retrieval
                log.warning("rewrite_failed", error=f"{type(e).__name__}: {str(e)[:120]}")
        timings["rewrite"] = int((time.monotonic() - t0) * 1000)

        t1 = time.monotonic()
        per_q = await asyncio.gather(*(self._search_one(q, flt, cfg) for q in queries))
        all_hits: dict[str, Hit] = {}
        fused: dict[str, float] = {}
        for hits, f in per_q:
            for k, h in hits.items():
                all_hits.setdefault(k, h)
            for k, v in f.items():
                fused[k] = fused.get(k, 0.0) + v
        timings["search"] = int((time.monotonic() - t1) * 1000)

        ordered = sorted(all_hits.values(), key=lambda h: -fused[h.id])
        for h in ordered:
            h.score = fused[h.id] * (1 + cfg.class_boost * _boost(qclass, h) * 0.1)
        ordered.sort(key=lambda h: -h.score)

        if cfg.dedup:
            ordered = dedup_hits(ordered)

        q_terms = keywords(" ".join([query, *extra_kw]))
        t2 = time.monotonic()
        if cfg.mode == "hybrid_rerank" and ordered:
            pool = ordered[: cfg.rerank_pool]
            docs = [f"{h.path} {h.symbol}\n{h.full_text[:900]}" for h in pool]
            logits = await self.c.reranker.score(query, docs)
            for h, lg in zip(pool, logits, strict=True):
                h.rerank_logit = lg
                h.score = lg
            pool.sort(key=lambda h: -h.score)
            ordered = pool
        timings["rerank"] = int((time.monotonic() - t2) * 1000)

        top = ordered[: cfg.top_k]
        # relative relevance for display (min-max across the shown set; raw scores kept on the Hit)
        if top:
            lo, hi = min(h.score for h in top), max(h.score for h in top)
            for h in top:
                h.relevance = 1.0 if hi == lo else 0.3 + 0.7 * (h.score - lo) / (hi - lo)
                if cfg.mode == "hybrid_rerank" and h.rerank_logit is not None:
                    h.relevance = round(0.5 * h.relevance + 0.5 / (1 + math.exp(-h.rerank_logit / 3)), 4)

        # context budget + compression + secret redaction
        out: list[Hit] = []
        used = 0
        for h in top:
            h.text = (
                compress_text(h.full_text, q_terms, cfg.max_chunk_chars)
                if cfg.compress
                else h.full_text[: cfg.max_chunk_chars * 2]
            )
            h.text = redact(h.text)
            tok = len(h.text) // 4 + 20
            if used + tok > cfg.max_context_tokens and out:
                break
            used += tok
            out.append(h)

        ok, note = self._evidence(query, out, q_terms, cfg)
        timings["total"] = int((time.monotonic() - t0) * 1000)
        log.info("retrieval", q_class=qclass, hits=len(out), evidence_ok=ok, timings=timings, mode=cfg.mode)
        return RetrievalResult(query, qclass, queries, out, ok, note, timings, asdict(cfg))

    @staticmethod
    def _evidence(query: str, hits: list[Hit], q_terms: list[str], cfg: RetrievalConfig) -> tuple[bool, str]:
        if not hits:
            return False, "No indexed content matched this query within the selected repository/branch."
        corpus = " ".join(h.full_text.lower() + " " + h.path.lower() + " " + h.symbol.lower() for h in hits)
        cov = (sum(1 for t in q_terms if t in corpus) / len(q_terms)) if q_terms else 1.0
        top_logit = max((h.rerank_logit for h in hits if h.rerank_logit is not None), default=None)
        if top_logit is not None and top_logit >= cfg.min_rerank_logit and cov >= cfg.min_keyword_coverage / 2:
            return True, f"rerank_top={top_logit:.2f}, keyword_coverage={cov:.2f}"
        if cov >= cfg.min_keyword_coverage and (top_logit is None or top_logit >= cfg.min_rerank_logit - 3):
            return True, f"keyword_coverage={cov:.2f}"
        return False, f"Retrieved chunks look weakly related (keyword_coverage={cov:.2f}, rerank_top={top_logit})."

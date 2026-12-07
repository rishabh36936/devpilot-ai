from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SearchIn(BaseModel):
    repo: str = Field(pattern=r"^[A-Za-z0-9_.\-]{1,100}/[A-Za-z0-9_.\-]{1,100}$")
    branch: str = Field(default="", max_length=200)
    query: str = Field(min_length=2, max_length=2000)
    mode: Literal["vector", "bm25", "hybrid", "hybrid_rerank"] = "hybrid_rerank"
    top_k: int = Field(default=6, ge=1, le=20)
    rewrite: bool = False
    compress: bool = True
    languages: list[str] | None = None
    path_prefix: str | None = Field(default=None, max_length=300)


class HitOut(BaseModel):
    n: int
    repo: str
    branch: str
    path: str
    symbol: str
    chunk_type: str
    start_line: int
    end_line: int
    commit_sha: str
    score: float
    snippet: str
    text: str = ""
    dense_rank: int | None = None
    sparse_rank: int | None = None
    rerank_logit: float | None = None


class SearchOut(BaseModel):
    query_class: str
    queries: list[str]
    evidence_ok: bool
    evidence_note: str
    timings_ms: dict[str, int]
    config: dict[str, Any]
    hits: list[HitOut]


class VectorStats(BaseModel):
    points: int
    collection: str
    mode: str

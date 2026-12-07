"""Retrieval evaluation: precision@k, recall@k, MRR, hit-rate per strategy, plus latency. No LLM needed."""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.rag.retrieval import RetrievalConfig, Retriever
from backend.rag.store import Filters
from backend.services.container import Container


@dataclass
class Case:
    id: str
    question: str
    expected_files: list[str]
    answerable: bool
    key_facts: list[str]


def load_dataset(path: str | Path) -> list[Case]:
    return [
        Case(d["id"], d["question"], d["expected_files"], d["answerable"], d.get("key_facts", []))
        for d in map(json.loads, Path(path).read_text().splitlines())
        if d
    ]


async def evaluate(
    c: Container, cases: list[Case], repo: str, branch: str, cfg: RetrievalConfig, llm: Any = None
) -> dict[str, Any]:
    r = Retriever(c)
    flt = Filters(repo=repo, branch=branch)
    p_at_k: list[float] = []
    rec: list[float] = []
    mrr: list[float] = []
    hit: list[float] = []
    lat: list[int] = []
    gate_correct: list[float] = []
    per_case: list[dict[str, Any]] = []
    for case in cases:
        res = await r.retrieve(case.question, flt, cfg, llm=llm)
        lat.append(res.timings_ms["total"])
        files = [h.path for h in res.hits]
        gate_correct.append(1.0 if res.evidence_ok == case.answerable else 0.0)
        if case.answerable:
            exp = set(case.expected_files)
            rel = [f in exp for f in files]
            p_at_k.append(sum(rel) / max(1, len(files)))
            rec.append(len(exp & set(files)) / len(exp))
            mrr.append(next((1 / (i + 1) for i, x in enumerate(rel) if x), 0.0))
            hit.append(1.0 if any(rel) else 0.0)
        per_case.append(
            {"id": case.id, "files": files[:5], "evidence_ok": res.evidence_ok, "answerable": case.answerable}
        )
    return {
        "mode": cfg.mode,
        "rewrite": cfg.rewrite,
        "n": len(cases),
        "precision@k": round(statistics.mean(p_at_k), 3),
        "recall@k": round(statistics.mean(rec), 3),
        "mrr": round(statistics.mean(mrr), 3),
        "hit_rate": round(statistics.mean(hit), 3),
        "evidence_gate_accuracy": round(statistics.mean(gate_correct), 3),
        "latency_ms_p50": int(statistics.median(lat)),
        "latency_ms_max": max(lat),
        "cases": per_case,
    }

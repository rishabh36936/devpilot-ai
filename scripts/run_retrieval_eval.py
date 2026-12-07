"""Compare retrieval strategies on the real indexed repo:  python scripts/run_retrieval_eval.py"""

import asyncio
import json
import os
import sys
from pathlib import Path

STATE = Path(os.environ.get("DEVPILOT_DEV_STATE", ".devpilot_dev")).resolve()
os.environ.setdefault("DEVPILOT_ENV", "development")
os.environ.setdefault("AUTH_MODE", "dev")
os.environ.setdefault("DEV_AUTH_SECRET", "dev-only-secret-0123456789-abcdefghijkl")
os.environ.setdefault("QDRANT_LOCAL_PATH", str(STATE / "qdrant"))


async def main(repo: str, dataset: str) -> None:
    from backend.core.config import get_settings
    from backend.rag.retrieval import RetrievalConfig
    from backend.services.container import Container
    from eval.retrieval_eval import evaluate, load_dataset

    c = Container(get_settings())
    cases = load_dataset(dataset)
    rows = []
    for mode in ("vector", "bm25", "hybrid", "hybrid_rerank"):
        rows.append(await evaluate(c, cases, repo, os.environ.get("EVAL_BRANCH", "main"), RetrievalConfig(mode=mode)))
    keys = ["mode", "precision@k", "recall@k", "mrr", "hit_rate", "evidence_gate_accuracy", "latency_ms_p50"]
    print(" | ".join(f"{k:>22}" for k in keys))
    for r in rows:
        print(" | ".join(f"{r[k]!s:>22}" for k in keys))
    Path("eval/results").mkdir(exist_ok=True)
    Path("eval/results/retrieval_latest.json").write_text(json.dumps(rows, indent=2))
    await c.store.aclose()


if __name__ == "__main__":
    asyncio.run(
        main(
            sys.argv[1] if len(sys.argv) > 1 else "pallets/itsdangerous",
            sys.argv[2] if len(sys.argv) > 2 else "eval/datasets/itsdangerous.jsonl",
        )
    )

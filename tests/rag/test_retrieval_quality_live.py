"""Quality gate on the REAL indexed repo (run scripts/index_repo.py first). Fails if retrieval regresses."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from backend.rag.retrieval import RetrievalConfig

STATE = Path(os.environ.get("DEVPILOT_DEV_STATE", ".devpilot_dev")).resolve()
pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not (STATE / "qdrant").exists(), reason="run scripts/index_repo.py pallets/itsdangerous first"),
]


@pytest.fixture
async def real_container():
    from backend.core.config import get_settings
    from backend.services.container import Container

    s = get_settings().model_copy(update={"qdrant_local_path": str(STATE / "qdrant"), "qdrant_url": ""})
    c = Container(s)
    yield c
    await c.store.aclose()


@pytest.mark.parametrize(
    "mode,min_hit,min_recall", [("hybrid", 0.9, 0.85), ("hybrid_rerank", 0.9, 0.85), ("vector", 0.9, 0.85)]
)
async def test_retrieval_quality_thresholds(real_container, mode, min_hit, min_recall):
    from eval.retrieval_eval import evaluate, load_dataset

    res = await evaluate(
        real_container,
        load_dataset("eval/datasets/itsdangerous.jsonl"),
        "pallets/itsdangerous",
        "main",
        RetrievalConfig(mode=mode),
    )
    assert res["hit_rate"] >= min_hit and res["recall@k"] >= min_recall, res
    assert res["mrr"] >= 0.8, res


async def test_unanswerable_question_triggers_insufficient_evidence(real_container):
    from backend.rag.retrieval import Retriever
    from backend.rag.store import Filters

    rr = await Retriever(real_container).retrieve(
        "Where is the Stripe payment webhook handler implemented?", Filters(repo="pallets/itsdangerous", branch="main")
    )
    assert rr.evidence_ok is False


async def test_metadata_filter_scopes_to_repo(real_container):
    from backend.rag.retrieval import Retriever
    from backend.rag.store import Filters

    rr = await Retriever(real_container).retrieve("signer", Filters(repo="someone/else", branch="main"))
    assert rr.hits == [] and rr.evidence_ok is False
    rr2 = await Retriever(real_container).retrieve(
        "signer", Filters(repo="pallets/itsdangerous", branch="main", path_prefix="docs")
    )
    assert rr2.hits and all(h.path.startswith("docs/") for h in rr2.hits)

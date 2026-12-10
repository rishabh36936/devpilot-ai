"""Integration: retrieval returns the right source for known questions and gates out-of-scope ones.

Uses the real fastembed model (BAAI/bge-small-en-v1.5). Fixture documents: tests/fixtures/kb (synthetic samples).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from backend.core.config import Settings
from backend.docstore.qdrant_store import QdrantDocStore
from backend.ingest.pipeline import ingest_directory
from backend.rag.embeddings import build_dense
from backend.retrieve.search import retrieve

KB = Path(__file__).resolve().parents[1] / "fixtures" / "kb"

# (question, expected file, expected page; 0 = format without pages)
KNOWN = [
    ("What error code means motor overheating?", "pump_x200_manual.pdf", 4),
    ("How often should the inlet filter be cleaned?", "pump_x200_manual.pdf", 3),
    ("What is the pump's installation clearance?", "pump_x200_manual.pdf", 2),
    ("How do I cancel an order through the API?", "orders_api_spec.md", 0),
]

OUT_OF_SCOPE = [
    "What is the capital of France?",
    "How do I bake sourdough bread?",
    "What is the weather in Paris today?",
    "Who won the 2018 football world cup?",
    "Explain quantum chromodynamics in one sentence.",
]


@pytest.fixture(scope="module")
def indexed(tmp_path_factory):
    settings = Settings()
    embedder = build_dense(settings)
    store = QdrantDocStore(tmp_path_factory.mktemp("chroma"), collection="test_retrieval")
    results = asyncio.run(ingest_directory(KB, store, embedder))
    assert all(r.status == "indexed" for r in results), results
    return store, embedder


@pytest.mark.parametrize(("question", "file", "page"), KNOWN)
async def test_known_question_cites_the_right_source(indexed, question, file, page):
    store, embedder = indexed
    result = await retrieve(question, store, embedder)
    assert result.grounded, f"no hit passed the gate (best score {result.best_score:.3f})"
    top = result.hits[0]
    assert top.file == file
    assert top.page == page


@pytest.mark.parametrize("question", OUT_OF_SCOPE)
async def test_out_of_scope_question_is_not_grounded(indexed, question):
    store, embedder = indexed
    result = await retrieve(question, store, embedder)
    assert not result.grounded, f"out-of-scope question passed the gate (score {result.best_score:.3f})"
    assert result.hits == []

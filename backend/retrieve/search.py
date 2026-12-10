"""Top-k retrieval with a relevance gate.

The gate is a cosine-similarity threshold, calibrated on the sample documents with BAAI/bge-small-en-v1.5:
in-scope questions scored 0.63 to 0.81, out-of-scope questions 0.44 to 0.53. The threshold sits between them.
Limitation: a near-miss question that shares topic words with a document can pass the gate. The answer
step therefore also requires the model to report "not found" when the passages do not answer the question.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.docstore.qdrant_store import Hit, QdrantDocStore
from backend.rag.embeddings import DenseEmbedder

TOP_K = 5
MIN_SCORE = 0.58


@dataclass(frozen=True)
class Retrieval:
    hits: list[Hit]  # only hits at or above MIN_SCORE, best first
    best_score: float  # 0.0 when the store is empty
    grounded: bool  # True when at least one hit passed the gate


async def retrieve(
    question: str,
    store: QdrantDocStore,
    embedder: DenseEmbedder,
    *,
    top_k: int = TOP_K,
    min_score: float = MIN_SCORE,
) -> Retrieval:
    vector = await embedder.embed_query(question)
    hits = store.query(vector, top_k)
    best = hits[0].score if hits else 0.0
    kept = [h for h in hits if h.score >= min_score]
    return Retrieval(hits=kept, best_score=best, grounded=bool(kept))

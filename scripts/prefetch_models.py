"""Download ONNX models at image build time (embedder, sparse BM25, reranker)."""

from backend.core.config import Settings
from backend.rag.embeddings import prefetch

prefetch(Settings())

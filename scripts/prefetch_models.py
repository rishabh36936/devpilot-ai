"""Download ONNX models at image build time (embedder, sparse BM25, reranker)."""

from backend.rag.embeddings import prefetch

from backend.core.config import Settings

prefetch(Settings())

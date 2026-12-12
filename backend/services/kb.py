"""Knowledge-base service: owns the document store, embedder, tools, and LLM.

Built lazily on first use. Question history is an append-only JSONL file next to the Chroma folder, so it
survives restarts. Nothing is seeded: every count comes from the store or from that file.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.core.config import Settings, get_settings
from backend.docstore.qdrant_store import QdrantDocStore
from backend.rag.embeddings import DenseEmbedder, build_dense
from backend.tools.calculator import calculate
from backend.tools.documents import build_document_tools
from backend.tools.registry import ToolRegistry, ToolSpec
from backend.tools.weather import WEATHER_TOOL

_lock = threading.Lock()
_instance: KnowledgeBase | None = None


def _calculator_spec() -> ToolSpec:
    return ToolSpec(
        name="calculator",
        description="Evaluate an arithmetic expression exactly. Supports + - * / // % ** and parentheses.",
        parameters={
            "type": "object",
            "properties": {"expression": {"type": "string", "description": "for example (1500 * 0.15) + 20"}},
            "required": ["expression"],
        },
        fn=lambda expression: calculate(expression),
    )


@dataclass
class KnowledgeBase:
    settings: Settings
    store: QdrantDocStore
    registry: ToolRegistry
    _embedder: DenseEmbedder | None = field(default=None, repr=False)
    _llm: Any = field(default=None, repr=False)

    @property
    def docs_dir(self) -> Path:
        path = Path(self.settings.docs_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def history_path(self) -> Path:
        path = Path(self.settings.qdrant_docs_path).parent / "kb_history.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def embedder(self) -> DenseEmbedder:
        if self._embedder is None:
            self._embedder = build_dense(self.settings)
        return self._embedder

    @property
    def llm(self) -> Any:
        if self._llm is None:
            from backend.integrations.llm.openrouter import OpenRouterProvider

            self._llm = OpenRouterProvider(self.settings)
        return self._llm

    def append_history(self, record: dict[str, Any]) -> None:
        row = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), **record}
        with self.history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, default=str) + "\n")

    def read_history(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.history_path.exists():
            return []
        lines = self.history_path.read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines if line.strip()]
        return list(reversed(rows[-limit:]))


def build_kb(settings: Settings) -> KnowledgeBase:
    """Wire the store and the tool registry for these settings. Embedder and LLM stay lazy."""
    # Same Qdrant server as the main index when one is configured; embedded path only as a fallback.
    url = settings.qdrant_docs_url or settings.qdrant_url
    api_key = settings.qdrant_api_key.get_secret_value() or None
    store = QdrantDocStore(settings.qdrant_docs_path, settings.docs_collection, url, api_key=api_key)
    registry = ToolRegistry()
    for spec in build_document_tools(store):
        registry.register(spec)
    registry.register(_calculator_spec())
    registry.register(WEATHER_TOOL)
    return KnowledgeBase(settings=settings, store=store, registry=registry)


def get_kb() -> KnowledgeBase:
    global _instance
    with _lock:
        if _instance is None:
            _instance = build_kb(get_settings())
        return _instance


def set_kb(kb: KnowledgeBase | None) -> None:
    """Replace the singleton. Used by tests to point at temp folders and fake models."""
    global _instance
    with _lock:
        _instance = kb

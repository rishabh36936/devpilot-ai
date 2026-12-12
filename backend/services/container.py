"""Lazy service container: owns long-lived clients. Tests can inject fakes via `set_container`."""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from backend.core.config import Settings, get_settings
from backend.integrations.github.client import GitHubClient
from backend.integrations.llm.base import LLMProvider, UsageRecord
from backend.integrations.llm.openrouter import OpenRouterProvider
from backend.rag.embeddings import CrossEncoderReranker, DenseEmbedder, SparseEncoder, build_dense
from backend.rag.store import VectorStore


async def _usage_sink(rec: UsageRecord) -> None:
    from backend.database.session import session_scope
    from backend.models.tables import LLMUsage
    from backend.observability.context import current_user_id
    from backend.observability.logging import trace_id_var

    async with session_scope() as db:
        db.add(
            LLMUsage(
                user_id=current_user_id.get(),
                model=rec.model,
                purpose=rec.purpose,
                prompt_tokens=rec.prompt_tokens,
                completion_tokens=rec.completion_tokens,
                latency_ms=rec.latency_ms,
                ok=rec.ok,
                retries=rec.retries,
                trace_id=trace_id_var.get(),
                provider=rec.provider,
                fallback=rec.fallback,
                rate_limited=rec.rate_limited,
            )
        )


@dataclass
class Container:
    settings: Settings
    _llm: LLMProvider | None = None
    _github: GitHubClient | None = None
    _dense: DenseEmbedder | None = None
    _sparse: SparseEncoder | None = None
    _rerank: CrossEncoderReranker | None = None
    _store: VectorStore | None = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    index_tasks: dict[str, asyncio.Task[Any]] = field(default_factory=dict)
    _checkpointer: Any = None
    _cp_stack: AsyncExitStack | None = None

    async def checkpointer(self) -> Any:
        """LangGraph checkpoint saver: PostgreSQL in production, SQLite file in dev, in-memory in tests."""
        async with self._lock:
            if self._checkpointer is not None:
                return self._checkpointer
            url = self.settings.database_url
            stack = AsyncExitStack()
            cp: Any
            try:
                if url.startswith("postgresql"):
                    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

                    conn = url.replace("postgresql+asyncpg://", "postgresql://").replace(
                        "postgresql+psycopg://", "postgresql://"
                    )
                    cp = await stack.enter_async_context(AsyncPostgresSaver.from_conn_string(conn))
                    await cp.setup()
                elif url.startswith("sqlite") and self.settings.devpilot_env != "test":
                    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

                    path = url.split("///", 1)[-1] + ".checkpoints"
                    cp = await stack.enter_async_context(AsyncSqliteSaver.from_conn_string(path))
                else:
                    from langgraph.checkpoint.memory import InMemorySaver

                    cp = InMemorySaver()
            except Exception:
                await stack.aclose()
                raise
            self._checkpointer, self._cp_stack = cp, stack
            return cp

    @property
    def llm(self) -> LLMProvider:
        if self._llm is None:
            self._llm = OpenRouterProvider(self.settings, usage_sink=_usage_sink)
        return self._llm

    @property
    def github(self) -> GitHubClient:
        if self._github is None:
            self._github = GitHubClient(self.settings)
        return self._github

    @property
    def store(self) -> VectorStore:
        if self._store is None:
            self._store = VectorStore(self.settings)
        return self._store

    @property
    def dense(self) -> DenseEmbedder:
        if self._dense is None:
            self._dense = build_dense(self.settings)
        return self._dense

    @property
    def sparse(self) -> SparseEncoder:
        if self._sparse is None:
            self._sparse = SparseEncoder(self.settings)
        return self._sparse

    @property
    def reranker(self) -> CrossEncoderReranker:
        if self._rerank is None:
            self._rerank = CrossEncoderReranker(self.settings)
        return self._rerank


_container: Container | None = None


def get_container() -> Container:
    global _container
    if _container is None:
        _container = Container(get_settings())
    return _container


def set_container(c: Container | None) -> None:
    global _container
    _container = c


async def component_health() -> dict[str, str]:
    out: dict[str, str] = {}
    c = get_container()
    try:
        await c.store.ensure()
        out["vector_db"] = "ok"
    except Exception as e:
        out["vector_db"] = f"error: {type(e).__name__}"
    return out


async def shutdown_container() -> None:
    global _container
    if _container is None:
        return
    for t in _container.index_tasks.values():
        t.cancel()
    if _container._cp_stack is not None:
        try:
            await _container._cp_stack.aclose()
        except Exception:  # noqa: S110
            pass
    for obj in (_container._llm, _container._github, _container._store):
        if obj is not None:
            try:
                await obj.aclose()
            except Exception:  # noqa: S110
                pass
    _container = None

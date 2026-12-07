from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from backend.core.config import get_settings

_engine: AsyncEngine | None = None
_maker: async_sessionmaker[AsyncSession] | None = None


def _normalise_url(url: str) -> str:
    # Neon/Supabase hand out postgres:// or postgresql:// URLs with sslmode=; asyncpg wants ssl=
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    url = url.replace("sslmode=require", "ssl=require").replace("&channel_binding=require", "")
    url = url.replace("?channel_binding=require&", "?").replace("?channel_binding=require", "")
    return url


def init_engine(url: str | None = None) -> AsyncEngine:
    global _engine, _maker
    s = get_settings()
    _engine = create_async_engine(_normalise_url(url or s.database_url), pool_pre_ping=True)
    _maker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_engine() -> AsyncEngine:
    return _engine or init_engine()


def session_maker() -> async_sessionmaker[AsyncSession]:
    if _maker is None:
        init_engine()
    assert _maker is not None
    return _maker


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    async with session_maker()() as s:
        try:
            yield s
            await s.commit()
        except Exception:
            await s.rollback()
            raise


async def create_all() -> None:
    """Dev/test convenience. Production uses Alembic migrations."""
    from backend.database.base import Base
    from backend.models import tables  # noqa: F401

    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def dispose_engine() -> None:
    global _engine, _maker
    if _engine is not None:
        await _engine.dispose()
    _engine, _maker = None, None

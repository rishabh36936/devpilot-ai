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
    norm = _normalise_url(url or s.database_url)
    if norm.startswith("sqlite"):
        # concurrent writers (request path + usage/audit sinks) otherwise fail with "database is locked"
        _engine = create_async_engine(norm, pool_pre_ping=True, connect_args={"timeout": 30})
        from sqlalchemy import event

        @event.listens_for(_engine.sync_engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _rec) -> None:  # type: ignore[no-untyped-def]
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()
    else:
        _engine = create_async_engine(norm, pool_pre_ping=True)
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
        if conn.dialect.name == "sqlite":  # create_all never alters existing dev tables
            await conn.run_sync(_sqlite_add_missing_columns)


def _sqlite_add_missing_columns(sync_conn) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import inspect, text

    from backend.database.base import Base

    insp = inspect(sync_conn)
    for table in Base.metadata.sorted_tables:
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name not in have and not col.primary_key:
                default = "''" if col.type.python_type is str else "0"
                sync_conn.execute(
                    text(
                        f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(sync_conn.dialect)} DEFAULT {default}'
                    )
                )
                if col.index:
                    sync_conn.execute(
                        text(
                            f'CREATE INDEX IF NOT EXISTS "ix_{table.name}_{col.name}" ON "{table.name}" ("{col.name}")'
                        )
                    )


async def dispose_engine() -> None:
    global _engine, _maker
    if _engine is not None:
        await _engine.dispose()
    _engine, _maker = None, None

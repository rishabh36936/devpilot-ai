from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio

_TMP = tempfile.mkdtemp(prefix="devpilot-test-")
os.environ.update(
    {
        "DEVPILOT_ENV": "test",
        "AUTH_MODE": "dev",
        "DEV_AUTH_SECRET": "test-dev-secret-0123456789-abcdefghij",
        "INTERNAL_SIGNING_KEY": "test-internal-signing-key-0123456789abcdef",
        "DATABASE_URL": f"sqlite+aiosqlite:///{_TMP}/test.db",
        "QDRANT_URL": "",
        "QDRANT_LOCAL_PATH": f"{_TMP}/qdrant",
        "OPENROUTER_API_KEY": os.environ.get("LIVE_OPENROUTER_KEY", ""),
        "GITHUB_TOKEN": os.environ.get("LIVE_GITHUB_TOKEN", ""),
        "ADMIN_EMAILS": "admin@example.com",
        "RATE_LIMIT_PER_MINUTE": "10000",
    }
)

from backend.core.config import get_settings, reset_settings_cache  # noqa: E402
from backend.database.session import create_all, dispose_engine, init_engine  # noqa: E402
from backend.main import create_app  # noqa: E402


@pytest_asyncio.fixture
async def app():
    reset_settings_cache()
    await dispose_engine()
    init_engine(get_settings().database_url)
    await create_all()
    a = create_app(get_settings())
    yield a
    await dispose_engine()


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def login(client: httpx.AsyncClient, email: str, role: str = "DEVELOPER") -> dict[str, str]:
    r = await client.post("/api/v1/auth/dev-login", json={"email": email, "role": role})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def login_as():
    return login


@pytest_asyncio.fixture
async def container(app):
    """Fresh service container per test (real clients unless a test swaps them)."""
    from backend.services.container import Container, set_container

    c = Container(get_settings())
    set_container(c)
    yield c
    for obj in (c._github, c._store, c._llm):
        if obj is not None:
            await obj.aclose()
    set_container(None)

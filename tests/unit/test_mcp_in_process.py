"""MCP can be served inside the API process (needed for embedded Qdrant, which allows one process)."""

from __future__ import annotations

import httpx
import pytest

from backend.core.config import get_settings, reset_settings_cache
from backend.database.session import create_all, dispose_engine, init_engine
from backend.main import create_app


@pytest.fixture
def mounted_app(monkeypatch):
    monkeypatch.setenv("MCP_MOUNT_IN_PROCESS", "true")
    reset_settings_cache()
    yield create_app(get_settings())
    reset_settings_cache()


def test_default_does_not_mount_mcp() -> None:
    reset_settings_cache()
    app = create_app(get_settings())
    assert "mcp" not in {getattr(r, "name", "") for r in app.routes}


@pytest.mark.asyncio
async def test_mounted_mcp_requires_signed_context_and_api_still_works(mounted_app) -> None:
    await dispose_engine()
    init_engine(get_settings().database_url)
    await create_all()
    app = mounted_app
    assert "mcp" in {getattr(r, "name", "") for r in app.routes}
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as c:
            r = await c.post("/mcp", json={})
            assert r.status_code == 401  # reaches the MCP app, which rejects unsigned callers
            h = await c.get("/health")
            assert h.status_code in (200, 503)  # API routes are not shadowed by the mount
    await dispose_engine()

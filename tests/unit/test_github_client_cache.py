"""GitHub client: works without a token (public repos), caches GETs, serves stale data when rate-limited."""

from __future__ import annotations

import httpx
import pytest

from backend.core.config import Settings
from backend.core.errors import GitHubRateLimited
from backend.integrations.github.client import GitHubClient


def _client(handler: httpx.MockTransport) -> GitHubClient:
    s = Settings(devpilot_env="test", auth_mode="dev", dev_auth_secret="x" * 40, github_token="")
    return GitHubClient(s, httpx.AsyncClient(base_url="https://api.github.com", transport=handler), max_retries=1)


@pytest.mark.asyncio
async def test_no_token_sends_no_authorization_header() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=[{"name": "main"}])

    c = _client(httpx.MockTransport(handler))
    await c._json("/repos/o/n/branches")
    assert "authorization" not in seen[0].headers


@pytest.mark.asyncio
async def test_get_is_cached_and_stale_served_when_rate_limited() -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, json=[{"name": "main"}])
        return httpx.Response(403, json={"message": "API rate limit exceeded"}, headers={"x-ratelimit-remaining": "0"})

    c = _client(httpx.MockTransport(handler))
    assert await c._json("/repos/o/n/branches") == [{"name": "main"}]
    assert await c._json("/repos/o/n/branches") == [{"name": "main"}]  # cache hit, no second call
    assert calls["n"] == 1
    c._cache.clear()  # force a miss -> hits the limited API, nothing stale left -> raises
    with pytest.raises(GitHubRateLimited):
        await c._json("/repos/o/n/branches")


@pytest.mark.asyncio
async def test_stale_entry_returned_on_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    state = {"limited": False}

    def handler(req: httpx.Request) -> httpx.Response:
        if state["limited"]:
            return httpx.Response(429, json={"message": "rate limit"})
        return httpx.Response(200, json={"ok": True})

    c = _client(httpx.MockTransport(handler))
    await c._json("/repos/o/n")
    state["limited"] = True
    monkeypatch.setattr("backend.integrations.github.client.CACHE_TTL_S", 0.0)  # entry now expired
    assert await c._json("/repos/o/n") == {"ok": True}  # stale copy instead of an error

"""A configured but rejected GitHub token must not break public repositories: requests fall back to anonymous."""

from __future__ import annotations

import httpx
import pytest

from backend.core.config import Settings
from backend.core.errors import GitHubError
from backend.integrations.github.client import GitHubClient


def _client(handler: httpx.MockTransport, token: str) -> GitHubClient:
    s = Settings(devpilot_env="test", auth_mode="dev", dev_auth_secret="x" * 40, github_token=token)
    return GitHubClient(s, httpx.AsyncClient(base_url="https://api.github.com", transport=handler), max_retries=2)


@pytest.mark.asyncio
async def test_rejected_token_falls_back_to_anonymous_for_public_repo() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if "authorization" in req.headers:
            return httpx.Response(401, json={"message": "Bad credentials"})
        return httpx.Response(200, json=[{"name": "main"}])

    c = _client(httpx.MockTransport(handler), token="ghp_expired_example")
    data = await c._json("/repos/pallets/itsdangerous/branches")
    assert data == [{"name": "main"}]
    assert "authorization" in seen[0].headers
    assert "authorization" not in seen[1].headers
    # Later requests skip the rejected token entirely.
    await c._json("/repos/pallets/itsdangerous/tags")
    assert "authorization" not in seen[-1].headers


@pytest.mark.asyncio
async def test_anonymous_401_still_raises() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Requires authentication"})

    c = _client(httpx.MockTransport(handler), token="")
    with pytest.raises(GitHubError, match="401"):
        await c._json("/repos/o/n/branches")

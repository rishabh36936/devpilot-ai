"""LIVE: real GitHub API + real local ONNX embeddings + local Qdrant. Needs LIVE_GITHUB_TOKEN.

Run:  LIVE_GITHUB_TOKEN=$(gh auth token) pytest -m live tests/integration/test_live_github_index.py
"""

from __future__ import annotations

import asyncio
import os

import pytest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("LIVE_GITHUB_TOKEN"), reason="LIVE_GITHUB_TOKEN not set"),
]

REPO = "pallets/itsdangerous"


async def _wait_run(client, h, name, timeout=300):
    for _ in range(timeout):
        runs = (await client.get(f"/api/v1/repos/{name}/index-runs", headers=h)).json()
        if runs and runs[0]["status"] != "running":
            return runs[0]
        await asyncio.sleep(1)
    raise TimeoutError("index run did not finish")


async def test_connect_browse_index_incremental(client, container, login_as):
    dev = await login_as(client, "dev@example.com", "DEVELOPER")
    other = await login_as(client, "other@example.com", "DEVELOPER")
    viewer = await login_as(client, "viewer@example.com", "VIEWER")

    # viewer cannot connect; unauthenticated cannot list
    assert (await client.post("/api/v1/repos/connect", headers=viewer, json={"full_name": REPO})).status_code == 403
    assert (await client.get("/api/v1/repos")).status_code == 401

    r = await client.post("/api/v1/repos/connect", headers=dev, json={"full_name": REPO})
    assert r.status_code == 200, r.text
    assert r.json()["language"] == "Python"

    # repo ACL: until another developer connects it, they cannot use it; PUBLIC repos can then be self-connected
    assert (await client.get(f"/api/v1/repos/{REPO}/branches", headers=other)).status_code == 403
    assert (await client.get("/api/v1/repos", headers=other)).json() == []
    url = f"https://github.com/{REPO}.git"
    assert (await client.post("/api/v1/repos/connect", headers=other, json={"full_name": url})).status_code == 200
    assert [x["full_name"] for x in (await client.get("/api/v1/repos", headers=other)).json()] == [REPO]

    br = (await client.get(f"/api/v1/repos/{REPO}/branches", headers=dev)).json()
    assert any(b["name"] == "main" for b in br)

    tree = (await client.get(f"/api/v1/repos/{REPO}/tree", headers=dev, params={"ref": "main", "path": "src"})).json()
    assert any(e["path"].endswith("serializer.py") for e in tree["entries"])
    f = (
        await client.get(
            f"/api/v1/repos/{REPO}/file", headers=dev, params={"path": "src/itsdangerous/serializer.py", "ref": "main"}
        )
    ).json()
    assert f["language"] == "python" and any("Serializer" in s["name"] for s in f["symbols"])

    # path traversal rejected on the backend
    bad = await client.get(
        f"/api/v1/repos/{REPO}/file", headers=dev, params={"path": "../../etc/passwd", "ref": "main"}
    )
    assert bad.status_code == 422

    start = await client.post(f"/api/v1/repos/{REPO}/index", headers=dev, json={"branch": "main"})
    assert start.status_code == 202
    run = await _wait_run(client, dev, REPO)
    assert run["status"] == "done", run
    assert run["files_indexed"] > 10 and run["chunks_added"] > 50 and len(run["commit_sha"]) == 40

    st = (await client.get(f"/api/v1/repos/{REPO}/index-status", headers=dev, params={"branch": "main"})).json()
    assert st["indexed_commit"] == run["commit_sha"] and st["chunks"] == run["chunks_added"]
    assert await container.store.count() == run["chunks_added"]

    # incremental: nothing changed -> zero files re-indexed, chunk count stable
    await client.post(f"/api/v1/repos/{REPO}/index", headers=dev, json={"branch": "main"})
    await asyncio.sleep(0.5)
    run2 = await _wait_run(client, dev, REPO)
    assert run2["status"] == "done" and run2["files_indexed"] == 0
    assert await container.store.count() == run["chunks_added"]

    # admin grant -> other can now read
    admin = await login_as(client, "admin@example.com")
    assert (
        await client.post(f"/api/v1/repos/{REPO}/access", headers=admin, json={"email": "other@example.com"})
    ).status_code == 204
    assert (await client.get(f"/api/v1/repos/{REPO}/branches", headers=other)).status_code == 200

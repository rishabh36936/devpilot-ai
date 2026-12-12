"""CI routes: unconnected public repos are readable (read-only, via GitHub); private repos without a grant are not."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.api import ops


class FakeGitHub:
    def __init__(self, private: bool) -> None:
        self.private = private

    async def get_repository(self, full_name: str) -> dict:
        if full_name == "ghost/missing":
            from backend.core.errors import NotFound

            raise NotFound("gone")
        return {"full_name": full_name, "default_branch": "main", "private": self.private}

    async def get_workflow_runs(self, full_name: str, **_: object) -> list[dict]:
        return [{"id": 1, "name": None, "status": "completed", "conclusion": None, "created_at": None}]

    async def get_workflow_run(self, full_name: str, run_id: int) -> dict:
        return {"id": run_id, "name": "ci", "status": "completed", "conclusion": "success"}

    async def get_run_jobs(self, full_name: str, run_id: int) -> list[dict]:
        return []


@pytest.fixture
def fake_github(monkeypatch):
    holder = SimpleNamespace(gh=FakeGitHub(private=False))
    monkeypatch.setattr(ops, "get_container", lambda: SimpleNamespace(github=holder.gh))
    return holder


async def test_unconnected_public_repo_runs_readable(client, login_as, fake_github):
    h = await login_as(client, "viewer@example.com", "VIEWER")
    r = await client.get("/api/v1/ci/octo/public-thing/runs", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()[0]["id"] == 1
    r = await client.get("/api/v1/ci/octo/public-thing/runs/5", headers=h)
    assert r.status_code == 200, r.text
    r = await client.get("/api/v1/ci/octo/public-thing/incidents", headers=h)
    assert r.status_code == 200 and r.json() == []


async def test_unconnected_private_repo_denied(client, login_as, fake_github):
    fake_github.gh = FakeGitHub(private=True)
    h = await login_as(client, "viewer2@example.com", "VIEWER")
    r = await client.get("/api/v1/ci/octo/secret/runs", headers=h)
    assert r.status_code == 403, r.text


async def test_unknown_repo_denied(client, login_as, fake_github):
    h = await login_as(client, "viewer3@example.com", "VIEWER")
    r = await client.get("/api/v1/ci/ghost/missing/runs", headers=h)
    assert r.status_code == 403, r.text

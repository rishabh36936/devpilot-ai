"""Browsing an UNCONNECTED repo: public repos are readable through GitHub (no DB row, no grant written);
private repos and repos the token cannot see stay forbidden."""

from __future__ import annotations

from sqlalchemy import func, select

from backend.core.errors import NotFound
from backend.database.session import session_scope
from backend.models.tables import Repository
from backend.services.container import get_container

PUBLIC = "octo-org/public-tools"
PRIVATE = "octo-org/private-tools"


def _meta(full_name: str, private: bool) -> dict:
    return {
        "full_name": full_name,
        "default_branch": "main",
        "description": "",
        "language": "Python",
        "private": private,
        "html_url": f"https://github.com/{full_name}",
        "pushed_at": None,
        "stars": 0,
        "size_kb": 1,
        "archived": False,
    }


async def _fake_get_repository(full_name: str) -> dict:
    if full_name == PUBLIC:
        return _meta(PUBLIC, False)
    if full_name == PRIVATE:
        return _meta(PRIVATE, True)
    raise NotFound("GitHub resource not found or not visible to the configured token")


async def _fake_get_tree(full_name: str, ref: str, *, path: str = "") -> dict:
    return {"commit_sha": "a" * 40, "truncated": False, "entries": []}


async def _fake_get_branches(full_name: str, *, max_items: int = 100) -> list[dict]:
    return [{"name": "main", "sha": "a" * 40, "protected": False}]


async def _count_rows(full_name: str) -> int:
    async with session_scope() as db:
        return (await db.execute(select(func.count()).where(Repository.full_name == full_name))).scalar_one()


async def test_unconnected_public_repo_is_browsable_without_a_grant(client, login_as, monkeypatch):
    gh = get_container().github
    monkeypatch.setattr(gh, "get_repository", _fake_get_repository)
    monkeypatch.setattr(gh, "get_tree", _fake_get_tree)
    monkeypatch.setattr(gh, "get_branches", _fake_get_branches)
    dev = await login_as(client, "browse-dev@example.com", "DEVELOPER")
    base = f"/api/v1/repos/{PUBLIC}"
    assert (await client.get(f"{base}/branches", headers=dev)).status_code == 200
    assert (await client.get(f"{base}/metadata", headers=dev)).json()["full_name"] == PUBLIC
    r = await client.get(f"{base}/tree", headers=dev, params={"ref": "main"})
    assert r.status_code == 200
    assert await _count_rows(PUBLIC) == 0  # browsing must not connect the repo


async def test_unconnected_private_repo_stays_forbidden(client, login_as, monkeypatch):
    gh = get_container().github
    monkeypatch.setattr(gh, "get_repository", _fake_get_repository)
    dev = await login_as(client, "browse-dev2@example.com", "DEVELOPER")
    r = await client.get(f"/api/v1/repos/{PRIVATE}/branches", headers=dev)
    assert r.status_code == 403


async def test_repo_invisible_to_token_is_forbidden(client, login_as, monkeypatch):
    gh = get_container().github
    monkeypatch.setattr(gh, "get_repository", _fake_get_repository)
    dev = await login_as(client, "browse-dev3@example.com", "DEVELOPER")
    r = await client.get("/api/v1/repos/nobody/missing/metadata", headers=dev)
    assert r.status_code == 403


async def test_unconnected_public_repo_index_reads_are_clean_and_empty(client, login_as, monkeypatch):
    gh = get_container().github
    monkeypatch.setattr(gh, "get_repository", _fake_get_repository)

    async def _fake_resolve_ref(full_name: str, ref: str) -> str:
        return "b" * 40

    monkeypatch.setattr(gh, "resolve_ref", _fake_resolve_ref)
    dev = await login_as(client, "browse-dev4@example.com", "DEVELOPER")
    base = f"/api/v1/repos/{PUBLIC}"
    st = await client.get(f"{base}/index-status", headers=dev)
    assert st.status_code == 200
    body = st.json()
    assert (body["files"], body["chunks"], body["indexed_commit"], body["last_run"]) == (0, 0, "", None)
    assert body["head_commit"] == "b" * 40 and body["branch"] == "main"
    files = await client.get(f"{base}/indexed-files", headers=dev)
    assert files.status_code == 200 and files.json() == []
    assert await _count_rows(PUBLIC) == 0
    # private repos keep the 403 on the index read routes too
    priv = await client.get(f"/api/v1/repos/{PRIVATE}/index-status", headers=dev)
    assert priv.status_code == 403

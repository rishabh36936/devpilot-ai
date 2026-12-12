"""Multi-user access: a default VIEWER can read, a public repo connected by one user is usable by others,
and a private repo stays limited to users with an explicit grant."""

from __future__ import annotations

import pytest_asyncio
from sqlalchemy import delete, select

from backend.database.session import session_scope
from backend.models.tables import RepoAccess, Repository, User

SEEDED = ("acme/public-lib", "acme/secret-svc")


@pytest_asyncio.fixture(autouse=True)
async def _remove_seeded_repos(app):  # depends on `app` so the DB engine is still live at teardown
    """The test DB persists across tests in this session, so remove only the repos this module creates."""
    yield
    async with session_scope() as db:
        ids = (await db.execute(select(Repository.id).where(Repository.full_name.in_(SEEDED)))).scalars().all()
        if ids:
            await db.execute(delete(RepoAccess).where(RepoAccess.repo_id.in_(ids)))
            await db.execute(delete(Repository).where(Repository.id.in_(ids)))


async def _seed_repo(connector_email: str, name: str, *, private: bool) -> None:
    async with session_scope() as db:
        connector = (await db.execute(select(User).where(User.email == connector_email))).scalar_one()
        repo = Repository(
            full_name=name,
            default_branch="main",
            description="",
            language="Python",
            private=private,
            html_url=f"https://github.com/{name}",
            connected_by=connector.id,
        )
        db.add(repo)
        await db.flush()
        db.add(RepoAccess(repo_id=repo.id, user_id=connector.id, granted_by=connector.id))


async def test_default_viewer_can_use_read_and_chat_paths(client, login_as):
    viewer = await login_as(client, "new-viewer@example.com", "VIEWER")
    assert (await client.get("/api/v1/me", headers=viewer)).json()["role"] == "VIEWER"
    assert (await client.get("/api/v1/chat/conversations", headers=viewer)).status_code == 200
    assert (await client.get("/api/v1/memory", headers=viewer)).status_code == 200
    assert (await client.get("/api/v1/repos", headers=viewer)).status_code == 200


async def test_viewer_cannot_connect_or_index(client, login_as):
    # Connect and index require DEVELOPER, so a VIEWER default role blocks both (owner must set DEFAULT_ROLE).
    viewer = await login_as(client, "viewer-noconnect@example.com", "VIEWER")
    r = await client.post("/api/v1/repos/connect", headers=viewer, json={"full_name": "octocat/hello-world"})
    assert r.status_code == 403
    r = await client.post("/api/v1/repos/octocat/hello-world/index", headers=viewer, json={})
    assert r.status_code == 403


async def test_public_repo_connected_by_one_developer_is_usable_by_another(client, login_as):
    first = await login_as(client, "dev-one@example.com", "DEVELOPER")
    second = await login_as(client, "dev-two@example.com", "DEVELOPER")
    await client.get("/api/v1/me", headers=first)
    await client.get("/api/v1/me", headers=second)
    await _seed_repo("dev-one@example.com", "acme/public-lib", private=False)
    r = await client.post("/api/v1/repos/connect", headers=second, json={"full_name": "acme/public-lib"})
    assert r.status_code == 200
    names = [x["full_name"] for x in (await client.get("/api/v1/repos", headers=second)).json()]
    assert "acme/public-lib" in names


async def test_private_repo_connected_by_one_developer_is_hidden_from_another(client, login_as):
    owner = await login_as(client, "priv-owner@example.com", "DEVELOPER")
    other = await login_as(client, "priv-other@example.com", "DEVELOPER")
    await client.get("/api/v1/me", headers=owner)
    await client.get("/api/v1/me", headers=other)
    await _seed_repo("priv-owner@example.com", "acme/secret-svc", private=True)
    assert (await client.get("/api/v1/repos", headers=other)).json() == []
    r = await client.get("/api/v1/repos/acme/secret-svc/branches", headers=other)
    assert r.status_code == 403

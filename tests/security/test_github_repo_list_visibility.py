"""GET /repos/github lists only what the caller may see: DEVELOPERs get their grants, ADMINs get the full token list."""

from __future__ import annotations

import pytest_asyncio
from sqlalchemy import delete, select

from backend.database.session import session_scope
from backend.models.tables import RepoAccess, Repository, User

GRANTED = "acme/granted-svc"
SECRET = "acme/secret-svc"
SEEDED = (GRANTED, SECRET)


def _repo(full_name: str, *, private: bool) -> dict:
    return {
        "full_name": full_name,
        "default_branch": "main",
        "description": "",
        "language": "Python",
        "private": private,
        "html_url": f"https://github.com/{full_name}",
    }


@pytest_asyncio.fixture(autouse=True)
async def _token_repos(app, container, monkeypatch):
    async def fake_list(*_, **__):
        return [_repo(GRANTED, private=True), _repo(SECRET, private=True)]

    monkeypatch.setattr(container.github, "list_repositories", fake_list)
    yield
    async with session_scope() as db:
        ids = (await db.execute(select(Repository.id).where(Repository.full_name.in_(SEEDED)))).scalars().all()
        if ids:
            await db.execute(delete(RepoAccess).where(RepoAccess.repo_id.in_(ids)))
            await db.execute(delete(Repository).where(Repository.id.in_(ids)))


async def _connect(full_name: str, connector_email: str, granted_email: str | None) -> None:
    async with session_scope() as db:
        connector = (await db.execute(select(User).where(User.email == connector_email))).scalar_one()
        repo = Repository(
            full_name=full_name,
            default_branch="main",
            description="",
            language="Python",
            private=True,
            html_url=f"https://github.com/{full_name}",
            connected_by=connector.id,
        )
        db.add(repo)
        await db.flush()
        db.add(RepoAccess(repo_id=repo.id, user_id=connector.id, granted_by=connector.id))
        if granted_email:
            grantee = (await db.execute(select(User).where(User.email == granted_email))).scalar_one()
            db.add(RepoAccess(repo_id=repo.id, user_id=grantee.id, granted_by=connector.id))


async def test_developer_cannot_see_private_repo_name_not_granted(client, login_as):
    owner = await login_as(client, "gh-owner@example.com", "DEVELOPER")
    dev = await login_as(client, "gh-dev-ungranted@example.com", "DEVELOPER")
    await client.get("/api/v1/me", headers=owner)
    await client.get("/api/v1/me", headers=dev)
    await _connect(GRANTED, "gh-owner@example.com", "gh-dev-ungranted@example.com")
    await _connect(SECRET, "gh-owner@example.com", None)

    names = [r["full_name"] for r in (await client.get("/api/v1/repos/github", headers=dev)).json()]
    assert GRANTED in names
    assert SECRET not in names


async def test_admin_still_sees_full_token_list(client, login_as):
    admin = await login_as(client, "admin@example.com", "ADMIN")
    r = await client.get("/api/v1/repos/github", headers=admin)
    assert r.status_code == 200
    names = [x["full_name"] for x in r.json()]
    assert GRANTED in names
    assert SECRET in names

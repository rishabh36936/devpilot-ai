"""Regressions: spoofed identity in request bodies, and repo permission revoked mid-session."""

from __future__ import annotations

from sqlalchemy import select

from backend.database.session import session_scope
from backend.models.tables import RepoAccess, Repository, User


async def _seed_repo(owner_email: str, grantee_email: str, name: str = "acme/private-svc") -> None:
    async with session_scope() as db:
        repo = Repository(
            full_name=name,
            default_branch="main",
            description="",
            language="Java",
            private=True,
            html_url=f"https://github.com/{name}",
        )
        g = (await db.execute(select(User).where(User.email == grantee_email))).scalar_one()
        repo.connected_by = g.id
        db.add(repo)
        await db.flush()
        db.add(RepoAccess(repo_id=repo.id, user_id=g.id, granted_by=g.id))


async def test_user_id_in_chat_body_is_rejected(client, login_as):
    h = await login_as(client, "mallory@example.com", "DEVELOPER")
    victim = await client.get("/api/v1/me", headers=await login_as(client, "victim@example.com", "DEVELOPER"))
    r = await client.post(
        "/api/v1/chat/stream", headers=h, json={"message": "hi", "user_id": victim.json()["id"], "role": "ADMIN"}
    )
    assert r.status_code == 422


async def test_user_id_in_memory_body_is_rejected_and_memory_is_scoped_to_token_identity(client, login_as):
    mal = await login_as(client, "mal2@example.com", "DEVELOPER")
    vic = await login_as(client, "vic2@example.com", "DEVELOPER")
    vid = (await client.get("/api/v1/me", headers=vic)).json()["id"]
    r = await client.post("/api/v1/memory", headers=mal, json={"title": "t", "content": "c", "user_id": vid})
    assert r.status_code == 422
    ok = await client.post("/api/v1/memory", headers=mal, json={"title": "t", "content": "c"})
    assert ok.status_code == 200
    assert (await client.get("/api/v1/memory", headers=vic)).json() == []


async def test_cannot_read_another_users_conversation(client, login_as):
    a = await login_as(client, "ca@example.com", "DEVELOPER")
    b = await login_as(client, "cb@example.com", "DEVELOPER")
    assert (await client.get("/api/v1/chat/conversations/doesnotexist", headers=a)).status_code in (403, 404)
    assert (await client.get("/api/v1/chat/conversations", headers=b)).json() == []


async def test_repo_permission_revoked_mid_session_is_enforced_on_next_request(client, login_as, container):
    dev = await login_as(client, "dev-rev@example.com", "DEVELOPER")
    await client.get("/api/v1/me", headers=dev)  # creates the user row
    await _seed_repo("x", "dev-rev@example.com")
    # still allowed (grant exists): chat prepare passes repo access -> a mode that needs no network
    ok = await client.get("/api/v1/repos", headers=dev)
    assert [r["full_name"] for r in ok.json()] == ["acme/private-svc"]
    async with session_scope() as db:  # admin revokes while the user's token is still valid
        for g in (await db.execute(select(RepoAccess))).scalars():
            await db.delete(g)
    assert (await client.get("/api/v1/repos", headers=dev)).json() == []
    for path in ("index-status", "branches", "index-runs"):
        r = await client.get(f"/api/v1/repos/acme/private-svc/{path}", headers=dev)
        assert r.status_code == 403, path
    r = await client.post("/api/v1/chat/stream", headers=dev, json={"message": "hi", "repo": "acme/private-svc"})
    assert r.status_code == 403


async def test_private_repo_cannot_be_self_connected_by_another_developer(client, login_as):
    owner = await login_as(client, "own@example.com", "DEVELOPER")
    other = await login_as(client, "oth@example.com", "DEVELOPER")
    await client.get("/api/v1/me", headers=owner)
    await client.get("/api/v1/me", headers=other)
    await _seed_repo("x", "own@example.com", "acme/other-private")
    r = await client.post("/api/v1/repos/connect", headers=other, json={"full_name": "acme/other-private"})
    assert r.status_code == 403
    assert (await client.get("/api/v1/repos", headers=other)).json() == []

"""RBAC and owner isolation for settings, history, data export/delete and backups.

A second user must never read or change the first user's conversations; only ADMIN may use backups.
"""

from __future__ import annotations

import uuid

from backend.database.session import session_scope
from backend.models.tables import Conversation, Message


def _email(tag: str) -> str:
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


async def _me_id(client, headers) -> str:
    r = await client.get("/api/v1/me", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _seed_conversation(user_id: str, title: str, repo: str = "acme/web") -> str:
    async with session_scope() as db:
        c = Conversation(user_id=user_id, title=title, repo_full_name=repo, branch="main", kind="chat")
        db.add(c)
        await db.flush()
        db.add(Message(conversation_id=c.id, role="user", content=f"question about {title}"))
        db.add(Message(conversation_id=c.id, role="assistant", content=f"answer about {title}", citations=[]))
        await db.flush()
        return c.id


async def test_anonymous_cannot_read_history_or_settings(client) -> None:
    assert (await client.get("/api/v1/history")).status_code == 401
    assert (await client.get("/api/v1/settings/me")).status_code == 401


async def test_second_user_cannot_read_change_or_export_foreign_conversation(client, login_as) -> None:
    alice = await login_as(client, _email("alice"), "DEVELOPER")
    bob = await login_as(client, _email("bob"), "DEVELOPER")
    cid = await _seed_conversation(await _me_id(client, alice), "alice-private-topic")
    base = f"/api/v1/history/{cid}"

    assert (await client.get(base, headers=alice)).status_code == 200  # owner can read
    assert (await client.get(base, headers=bob)).status_code == 404
    assert (await client.patch(base, headers=bob, json={"title": "pwned"})).status_code == 404
    assert (await client.patch(base, headers=bob, json={"pinned": True})).status_code == 404
    assert (await client.get(f"{base}/export", headers=bob)).status_code == 404
    assert (await client.delete(base, headers=bob)).status_code == 404

    # the conversation is untouched after Bob's attempts
    still = (await client.get(base, headers=alice)).json()
    assert still["title"] == "alice-private-topic"
    assert still["pinned"] is False


async def test_second_user_history_list_is_empty_for_foreign_rows(client, login_as) -> None:
    alice = await login_as(client, _email("alice2"), "VIEWER")
    bob = await login_as(client, _email("bob2"), "VIEWER")
    await _seed_conversation(await _me_id(client, alice), "alice-only-marker")
    bob_items = (await client.get("/api/v1/history", headers=bob)).json()
    assert all("alice-only-marker" not in i["title"] for i in bob_items)
    alice_items = (await client.get("/api/v1/history", headers=alice)).json()
    assert any(i["title"] == "alice-only-marker" for i in alice_items)


async def test_backups_are_admin_only(client, login_as) -> None:
    dev = await login_as(client, _email("dev-bk"), "DEVELOPER")
    admin = await login_as(client, _email("adm-bk"), "ADMIN")
    assert (await client.get("/api/v1/admin/backups", headers=dev)).status_code == 403
    assert (await client.post("/api/v1/admin/backups", headers=dev)).status_code == 403
    assert (
        await client.post(
            "/api/v1/admin/backups/restore",
            headers=dev,
            json={"name": "devpilot-20260101-000000.db", "confirm": "RESTORE"},
        )
    ).status_code == 403
    assert (await client.get("/api/v1/admin/backups", headers=admin)).status_code == 200


async def test_restore_requires_confirmation_and_valid_name(client, login_as) -> None:
    admin = await login_as(client, _email("adm-rs"), "ADMIN")
    no_confirm = await client.post(
        "/api/v1/admin/backups/restore", headers=admin, json={"name": "devpilot-20260101-000000.db", "confirm": "yes"}
    )
    assert no_confirm.status_code == 422
    bad_name = await client.post(
        "/api/v1/admin/backups/restore", headers=admin, json={"name": "../../etc/passwd", "confirm": "RESTORE"}
    )
    assert bad_name.status_code == 422


async def test_data_export_and_delete_are_owner_scoped(client, login_as) -> None:
    alice = await login_as(client, _email("alice-d"), "VIEWER")
    bob = await login_as(client, _email("bob-d"), "VIEWER")
    cid = await _seed_conversation(await _me_id(client, alice), "export-marker-topic")
    exported = await client.get("/api/v1/settings/data/export", headers=bob)
    assert exported.status_code == 200
    assert "export-marker-topic" not in exported.text  # Bob's export never contains Alice's data
    # delete without the explicit confirmation is refused
    assert (await client.request("DELETE", "/api/v1/settings/data", headers=bob, json={})).status_code == 422
    ok = await client.request("DELETE", "/api/v1/settings/data", headers=bob, json={"confirm": "DELETE"})
    assert ok.status_code == 200
    assert (await client.get(f"/api/v1/history/{cid}", headers=alice)).status_code == 200  # Alice's data survives

"""RBAC and ownership for user-connected MCP servers, and admin-only workspace usage."""

from __future__ import annotations

from sqlalchemy import select

from backend.database.session import session_scope
from backend.models.tables import McpServer, User


async def _user_id(email: str) -> str:
    """The id of a user created by dev-login (looked up by the email the token was minted for)."""
    async with session_scope() as db:
        return (await db.execute(select(User.id).where(User.email == email))).scalar_one()


async def test_viewer_cannot_connect_a_server(client, login_as):
    viewer = await login_as(client, "viewer-mcp@example.com", role="VIEWER")
    r = await client.post(
        "/api/v1/mcp/servers", headers=viewer, json={"name": "x", "url": "https://mcp.example.com/mcp"}
    )
    assert r.status_code == 403


async def test_private_and_local_addresses_are_refused(client, login_as):
    dev = await login_as(client, "dev-mcp-private@example.com", role="DEVELOPER")
    for url in ["http://127.0.0.1:9/mcp", "http://169.254.169.254/latest", "ftp://example.com/mcp"]:
        r = await client.post("/api/v1/mcp/servers", headers=dev, json={"name": "x", "url": url})
        assert r.status_code == 400, (url, r.text)


async def test_another_users_server_is_invisible_and_immutable(client, login_as):
    await login_as(client, "alice-mcp@example.com", role="DEVELOPER")
    bob = await login_as(client, "bob-mcp@example.com", role="DEVELOPER")
    alice_id = await _user_id("alice-mcp@example.com")
    async with session_scope() as db:
        row = McpServer(owner_id=alice_id, name="alice-server", url="https://alice.example.com/mcp")
        db.add(row)
        await db.flush()
        server_id = row.id

    listed = (await client.get("/api/v1/mcp/servers", headers=bob)).json()["servers"]
    assert all(s["id"] != server_id for s in listed)
    assert (await client.get(f"/api/v1/mcp/servers/{server_id}/tools", headers=bob)).status_code == 404
    assert (await client.delete(f"/api/v1/mcp/servers/{server_id}", headers=bob)).status_code == 404
    call = await client.post(f"/api/v1/mcp/servers/{server_id}/call", headers=bob, json={"tool": "t", "arguments": {}})
    assert call.status_code == 404


async def test_workspace_usage_scope_needs_admin(client, login_as):
    dev = await login_as(client, "dev-usage-scope@example.com", role="DEVELOPER")
    r = await client.get("/api/v1/usage/dashboard?scope=all", headers=dev)
    assert r.status_code == 403
    mine = await client.get("/api/v1/usage/dashboard", headers=dev)
    assert mine.status_code == 200
    assert mine.json()["scope"] == "user"

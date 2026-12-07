from __future__ import annotations

import time

import jwt

from backend.core.config import get_settings


async def test_health_open(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"
    assert "sk-" not in r.text


async def test_unauthenticated_401(client):
    r = await client.get("/api/v1/me")
    assert r.status_code == 401
    assert r.json()["error"] == "unauthenticated"


async def test_garbage_and_wrong_secret_tokens_401(client):
    assert (await client.get("/api/v1/me", headers={"Authorization": "Bearer nonsense"})).status_code == 401
    forged = jwt.encode(
        {"iss": "devpilot-dev-auth", "sub": "x", "email": "a@b.co", "exp": int(time.time()) + 99},
        "wrong-secret-wrong-secret",
        algorithm="HS256",
    )
    assert (await client.get("/api/v1/me", headers={"Authorization": f"Bearer {forged}"})).status_code == 401


async def test_alg_none_rejected(client):
    tok = jwt.encode(
        {"iss": "devpilot-dev-auth", "sub": "x", "email": "a@b.co", "exp": int(time.time()) + 99},
        None,
        algorithm="none",
    )
    assert (await client.get("/api/v1/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 401


async def test_expired_token_401(client):
    s = get_settings()
    tok = jwt.encode(
        {"iss": "devpilot-dev-auth", "sub": "x", "email": "a@b.co", "exp": int(time.time()) - 10},
        s.dev_auth_secret.get_secret_value(),
        algorithm="HS256",
    )
    assert (await client.get("/api/v1/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 401


async def test_me_ok(client, login_as):
    h = await login_as(client, "dev@example.com", "DEVELOPER")
    r = await client.get("/api/v1/me", headers=h)
    assert r.status_code == 200 and r.json()["role"] == "DEVELOPER"


async def test_rbac_enforced_on_backend(client, login_as):
    viewer = await login_as(client, "v@example.com", "VIEWER")
    dev = await login_as(client, "d2@example.com", "DEVELOPER")
    admin = await login_as(client, "admin@example.com", "VIEWER")  # ADMIN_EMAILS bootstrap wins
    assert (await client.get("/api/v1/admin/users", headers=viewer)).status_code == 403
    assert (await client.get("/api/v1/admin/users", headers=dev)).status_code == 403
    r = await client.get("/api/v1/admin/users", headers=admin)
    assert r.status_code == 200 and len(r.json()) >= 3
    assert any(a["action"] == "rbac.denied" for a in (await client.get("/api/v1/admin/audit", headers=admin)).json())


async def test_role_change_by_admin(client, login_as):
    admin = await login_as(client, "admin@example.com")
    await login_as(client, "promote@example.com", "VIEWER")
    users = (await client.get("/api/v1/admin/users", headers=admin)).json()
    uid = next(u["id"] for u in users if u["email"] == "promote@example.com")
    r = await client.put(f"/api/v1/admin/users/{uid}/role", headers=admin, json={"role": "DEVELOPER"})
    assert r.status_code == 200 and r.json()["role"] == "DEVELOPER"
    bad = await client.put(f"/api/v1/admin/users/{uid}/role", headers=admin, json={"role": "ROOT"})
    assert bad.status_code == 422


async def test_dev_login_not_mounted_outside_dev_mode(monkeypatch):
    import httpx

    from backend.core.config import Settings
    from backend.main import create_app

    s = Settings(devpilot_env="production", auth_mode="oidc", oidc_client_id="cid", internal_signing_key="k" * 40)
    app = create_app(s)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/v1/auth/dev-login", json={"email": "a@b.co", "role": "ADMIN"})
        assert r.status_code == 404
        assert (await c.get("/docs")).status_code == 404  # docs hidden in production


async def test_forged_token_signed_with_internal_key_rejected(client):
    """A context token (MCP) must not be usable as a user token."""
    from backend.core.tokens import mint_context_token

    tok = mint_context_token(get_settings(), user_id="u", email="a@b.co", role="ADMIN", repos=[], trace_id="t")
    assert (await client.get("/api/v1/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 401

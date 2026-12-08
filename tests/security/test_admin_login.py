"""Admin username/password login alongside Google SSO."""

from __future__ import annotations

import time

import httpx
import jwt
import pytest
import pytest_asyncio
from argon2 import PasswordHasher

from backend.core.config import get_settings, reset_settings_cache
from backend.database.session import create_all, dispose_engine, init_engine
from backend.main import create_app
from tests.security.test_google_oidc import CLIENT_ID, KEY, _FakeJWKClient, _id_token

API = "/api/v1"
PW = "correct-horse-battery-staple"


@pytest_asyncio.fixture
async def client(monkeypatch):
    for k, v in {
        "AUTH_MODE": "oidc",
        "OIDC_CLIENT_ID": CLIENT_ID,
        "OIDC_JWKS_URL": "https://example.test/jwks",
        "ADMIN_USERNAME": "root",
        "ADMIN_PASSWORD_HASH": PasswordHasher().hash(PW),
        "INTERNAL_SIGNING_KEY": "test-internal-signing-key-0123456789abcdef",
        "DEFAULT_ROLE": "DEVELOPER",
        "ADMIN_EMAILS": "",
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr("backend.core.tokens.PyJWKClient", _FakeJWKClient)
    import backend.core.tokens as t

    t._jwks_clients.clear()
    reset_settings_cache()
    await dispose_engine()
    init_engine(get_settings().database_url)
    await create_all()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(get_settings())), base_url="http://test"
    ) as c:
        yield c
    await dispose_engine()
    reset_settings_cache()


def _h(t):
    return {"Authorization": f"Bearer {t}"}


async def _login(c, u="root", p=PW):
    return await c.post(f"{API}/auth/admin-login", json={"username": u, "password": p})


async def test_admin_login_gives_admin_role_and_admin_endpoints(client):
    r = await _login(client)
    assert r.status_code == 200 and r.json()["user"]["role"] == "ADMIN"
    tok = r.json()["access_token"]
    assert (await client.get(f"{API}/me", headers=_h(tok))).json()["role"] == "ADMIN"
    assert (await client.get(f"{API}/admin/users", headers=_h(tok))).status_code == 200


async def test_wrong_password_and_unknown_user_same_error(client):
    a, b = await _login(client, p="nope-nope-nope-nope"), await _login(client, u="ghost")
    assert a.status_code == b.status_code == 401 and a.json()["message"] == b.json()["message"]


async def test_brute_force_throttled(client):
    codes = [(await _login(client, p=f"wrong-password-{i}")).status_code for i in range(8)]
    assert 429 in codes
    assert (await _login(client)).status_code == 429  # even the right password is locked out for the window


async def test_google_user_gets_default_role_not_admin_and_cannot_use_admin_api(client):
    g = _id_token("someone@gmail.com", sub="admin-test-sub-9")
    assert (await client.get(f"{API}/me", headers=_h(g))).json()["role"] == "DEVELOPER"
    assert (await client.get(f"{API}/admin/users", headers=_h(g))).status_code == 403


async def test_forged_admin_token_rejected(client):
    now = int(time.time())
    claims = {"iss": "devpilot-admin", "sub": "admin:root", "username": "root", "iat": now, "exp": now + 99}
    assert (
        await client.get(f"{API}/me", headers=_h(jwt.encode(claims, "x" * 40, algorithm="HS256")))
    ).status_code == 401
    assert (await client.get(f"{API}/me", headers=_h(jwt.encode(claims, KEY, algorithm="RS256")))).status_code == 401


async def test_admin_login_not_mounted_when_unconfigured(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "")
    reset_settings_cache()
    app = create_app(get_settings())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await _login(c)).status_code == 404
    reset_settings_cache()


def test_config_requires_hash_and_pairing():
    from backend.core.config import Settings

    with pytest.raises(ValueError, match="together"):
        Settings(admin_username="root")
    with pytest.raises(ValueError, match="argon2"):
        Settings(admin_username="root", admin_password_hash="plaintext-password")

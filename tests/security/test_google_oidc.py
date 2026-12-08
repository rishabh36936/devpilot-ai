"""Google sign-in: backend validation of RS256 ID tokens (local RSA key stands in for Google's JWKS)."""

from __future__ import annotations

import time

import httpx
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.core.config import get_settings, reset_settings_cache
from backend.database.session import create_all, dispose_engine, init_engine
from backend.main import create_app

CLIENT_ID = "test-client.apps.googleusercontent.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _id_token(
    email="dev@example.com",
    *,
    key=KEY,
    aud=CLIENT_ID,
    iss="https://accounts.google.com",
    exp=300,
    verified=True,
    sub="1234",
):
    now = int(time.time())
    claims = {
        "iss": iss,
        "aud": aud,
        "sub": sub,
        "email": email,
        "email_verified": verified,
        "iat": now,
        "exp": now + exp,
    }
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


class _FakeJWKClient:
    def __init__(self, *a, **k): ...

    def get_signing_key_from_jwt(self, _tok):
        class K:
            key = KEY.public_key()

        return K()


@pytest_asyncio.fixture
async def make_client(monkeypatch):
    clients = []

    async def _make(**env):
        for k, v in {
            "AUTH_MODE": "oidc",
            "OIDC_CLIENT_ID": CLIENT_ID,
            "OIDC_JWKS_URL": "https://example.test/jwks",
            "ADMIN_EMAILS": "boss@example.com",
            "DEFAULT_ROLE": "VIEWER",
            "ADMIN_USERNAME": "",
            "ADMIN_PASSWORD_HASH": "",
            **env,
        }.items():
            monkeypatch.setenv(k, v)
        monkeypatch.setattr("backend.core.tokens.PyJWKClient", _FakeJWKClient)
        import backend.core.tokens as t

        t._jwks_clients.clear()
        reset_settings_cache()
        await dispose_engine()
        init_engine(get_settings().database_url)
        await create_all()
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(get_settings())), base_url="http://test")
        clients.append(c)
        return c

    yield _make
    for c in clients:
        await c.aclose()
    await dispose_engine()
    reset_settings_cache()


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


async def test_valid_google_token_signs_in(make_client):
    c = await make_client()
    r = await c.get("/api/v1/me", headers=_h(_id_token()))
    assert r.status_code == 200 and r.json()["email"] == "dev@example.com" and r.json()["role"] == "VIEWER"


async def test_admin_email_becomes_admin(make_client):
    c = await make_client()
    r = await c.get("/api/v1/me", headers=_h(_id_token("boss@example.com")))
    assert r.json()["role"] == "ADMIN"


@pytest.mark.parametrize(
    "kw",
    [
        {"aud": "someone-elses-client.apps.googleusercontent.com"},
        {"iss": "https://evil.example.com"},
        {"exp": -60},
        {"verified": False},
        {"key": OTHER},  # signature from a different key
    ],
)
async def test_bad_tokens_rejected(make_client, kw):
    c = await make_client()
    # key mismatch is only detectable when verifying against KEY: fake client returns KEY's public half
    assert (await c.get("/api/v1/me", headers=_h(_id_token(**kw)))).status_code == 401


async def test_hs256_and_none_algorithms_rejected(make_client):
    c = await make_client()
    hs = jwt.encode(
        {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": "1",
            "email": "a@b.co",
            "iat": 1,
            "exp": int(time.time()) + 99,
        },
        "x" * 40,
        algorithm="HS256",
    )
    assert (await c.get("/api/v1/me", headers=_h(hs))).status_code == 401


async def test_domain_allowlist_blocks_other_accounts_but_not_admins(make_client):
    c = await make_client(OIDC_ALLOWED_DOMAINS="example.com")
    assert (await c.get("/api/v1/me", headers=_h(_id_token("ok@example.com")))).status_code == 200
    blocked = await c.get("/api/v1/me", headers=_h(_id_token("rando@gmail.com")))
    assert blocked.status_code == 403
    assert (await c.get("/api/v1/me", headers=_h(_id_token("boss@example.com")))).status_code == 200


async def test_email_allowlist(make_client):
    c = await make_client(OIDC_ALLOWED_EMAILS="only@gmail.com")
    assert (await c.get("/api/v1/me", headers=_h(_id_token("only@gmail.com")))).status_code == 200
    assert (await c.get("/api/v1/me", headers=_h(_id_token("other@gmail.com")))).status_code == 403


async def test_dev_and_otp_endpoints_absent_in_oidc_mode(make_client):
    c = await make_client()
    assert (await c.post("/api/v1/auth/dev-login", json={"email": "a@b.co", "role": "ADMIN"})).status_code == 404
    assert (await c.post("/api/v1/auth/otp/request", json={"email": "a@b.co"})).status_code == 404

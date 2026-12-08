"""Email one-time-code login (AUTH_MODE=otp): happy path, abuse limits, enumeration resistance."""

from __future__ import annotations

import httpx
import pytest
import pytest_asyncio

from backend.core.config import get_settings, reset_settings_cache
from backend.database.session import create_all, dispose_engine, init_engine
from backend.main import create_app

API = "/api/v1"


@pytest_asyncio.fixture
async def otp_client(monkeypatch):
    for k, v in {
        "AUTH_MODE": "otp",
        "OTP_SESSION_SECRET": "otp-test-secret-0123456789-abcdefghijklmnop",
        "OTP_ALLOWED_DOMAINS": "example.com",
        "OTP_RESEND_COOLDOWN_S": "0",
        "OTP_REQUESTS_PER_HOUR": "50",
        "ADMIN_EMAILS": "boss@example.com",
    }.items():
        monkeypatch.setenv(k, v)
    import backend.services.otp as otp_mod

    otp_mod._email_limiter = otp_mod._ip_limiter = None
    sent: list[tuple[str, str]] = []

    async def fake_send(_s, to, code):
        sent.append((to, code))

    monkeypatch.setattr("backend.services.mailer.send_login_code", fake_send)
    reset_settings_cache()
    await dispose_engine()
    init_engine(get_settings().database_url)
    await create_all()
    app = create_app(get_settings())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.sent = sent  # type: ignore[attr-defined]
        yield c
    await dispose_engine()
    reset_settings_cache()


async def _request(c, email):
    return await c.post(f"{API}/auth/otp/request", json={"email": email})


async def test_happy_path_code_grants_access(otp_client):
    c = otp_client
    assert (await c.get(f"{API}/me")).status_code == 401
    assert (await _request(c, "Dev@Example.com")).status_code == 200
    ((to, code),) = c.sent
    assert to == "dev@example.com" and len(code) == 6 and code.isdigit()
    r = await c.post(f"{API}/auth/otp/verify", json={"email": "dev@example.com", "code": code})
    assert r.status_code == 200
    me = await c.get(f"{API}/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "dev@example.com" and me.json()["role"] == "VIEWER"


async def test_admin_email_gets_admin_role(otp_client):
    c = otp_client
    await _request(c, "boss@example.com")
    r = await c.post(f"{API}/auth/otp/verify", json={"email": "boss@example.com", "code": c.sent[0][1]})
    assert r.json()["user"]["role"] == "ADMIN"


async def test_code_is_single_use(otp_client):
    c = otp_client
    await _request(c, "a@example.com")
    code = c.sent[0][1]
    body = {"email": "a@example.com", "code": code}
    assert (await c.post(f"{API}/auth/otp/verify", json=body)).status_code == 200
    assert (await c.post(f"{API}/auth/otp/verify", json=body)).status_code == 401


async def test_wrong_code_rejected_and_attempts_lock_the_code(otp_client):
    c = otp_client
    await _request(c, "a@example.com")
    good = c.sent[0][1]
    wrong = "000000" if good != "000000" else "111111"
    for _ in range(5):
        assert (
            await c.post(f"{API}/auth/otp/verify", json={"email": "a@example.com", "code": wrong})
        ).status_code == 401
    # even the correct code is now dead: the attacker cannot brute-force 10^6 codes
    assert (await c.post(f"{API}/auth/otp/verify", json={"email": "a@example.com", "code": good})).status_code == 401


async def test_new_code_invalidates_previous(otp_client):
    c = otp_client
    await _request(c, "a@example.com")
    await _request(c, "a@example.com")
    first, second = c.sent[0][1], c.sent[1][1]
    if first != second:
        assert (
            await c.post(f"{API}/auth/otp/verify", json={"email": "a@example.com", "code": first})
        ).status_code == 401
    assert (await c.post(f"{API}/auth/otp/verify", json={"email": "a@example.com", "code": second})).status_code == 200


async def test_disallowed_domain_gets_same_response_but_no_mail(otp_client):
    c = otp_client
    ok = await _request(c, "x@example.com")
    no = await _request(c, "x@evil.org")
    assert ok.status_code == no.status_code == 200 and ok.json() == no.json()
    assert [t for t, _ in c.sent] == ["x@example.com"]
    assert (await c.post(f"{API}/auth/otp/verify", json={"email": "x@evil.org", "code": "123456"})).status_code == 401


async def test_expired_code_rejected(otp_client, monkeypatch):
    c = otp_client
    await _request(c, "a@example.com")
    monkeypatch.setenv("OTP_TTL_S", "-1")  # not used for existing row; expire via DB instead
    from datetime import timedelta

    from sqlalchemy import update

    from backend.database.base import utcnow
    from backend.database.session import session_scope
    from backend.models.tables import OtpCode

    async with session_scope() as db:
        await db.execute(update(OtpCode).values(expires_at=utcnow() - timedelta(seconds=1)))
    assert (
        await c.post(f"{API}/auth/otp/verify", json={"email": "a@example.com", "code": c.sent[0][1]})
    ).status_code == 401


async def test_request_rate_limited(otp_client, monkeypatch):
    import backend.services.otp as otp_mod

    monkeypatch.setenv("OTP_REQUESTS_PER_HOUR", "2")
    reset_settings_cache()
    otp_mod._email_limiter = otp_mod._ip_limiter = None
    c = otp_client
    codes = [(await _request(c, "r@example.com")).status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and codes[-1] == 429


async def test_malformed_input_rejected(otp_client):
    c = otp_client
    assert (await _request(c, "not-an-email")).status_code == 422
    assert (
        await c.post(f"{API}/auth/otp/verify", json={"email": "a@example.com", "code": "12ab56"})
    ).status_code == 422


async def test_dev_login_not_mounted_in_otp_mode(otp_client):
    r = await otp_client.post(f"{API}/auth/dev-login", json={"email": "a@example.com", "role": "ADMIN"})
    assert r.status_code == 404


def test_production_otp_requires_smtp(monkeypatch):
    from backend.core.config import Settings

    with pytest.raises(ValueError, match="SMTP"):
        Settings(devpilot_env="production", auth_mode="otp", otp_session_secret="x" * 40)

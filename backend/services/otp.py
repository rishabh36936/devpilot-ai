"""Email one-time-code login: issue + verify. Codes are HMAC-hashed, single use, expiring, attempt-limited."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings
from backend.core.errors import AuthenticationError, RateLimited
from backend.core.ratelimit import RateLimiter
from backend.database.base import utcnow
from backend.models.tables import OtpCode

_email_limiter: RateLimiter | None = None
_ip_limiter: RateLimiter | None = None


def _limiters(s: Settings) -> tuple[RateLimiter, RateLimiter]:
    global _email_limiter, _ip_limiter
    if _email_limiter is None or _email_limiter.limit != s.otp_requests_per_hour:
        _email_limiter = RateLimiter(s.otp_requests_per_hour, 3600)
        _ip_limiter = RateLimiter(s.otp_requests_per_hour * 5, 3600)
    assert _ip_limiter is not None
    return _email_limiter, _ip_limiter


def _hash(s: Settings, email: str, code: str) -> str:
    return hmac.new(s.otp_secret.encode(), f"{email}|{code}".encode(), hashlib.sha256).hexdigest()


def _aware(dt):  # sqlite returns naive datetimes
    return dt if dt.tzinfo else dt.replace(tzinfo=utcnow().tzinfo)


async def issue_code(db: AsyncSession, s: Settings, email: str, ip: str) -> str | None:
    """Create a code for an allowed address. Returns the plaintext code (to email) or None when not allowed.

    Rate-limit failures raise RateLimited (same for allowed and disallowed addresses, so it leaks nothing)."""
    email = email.strip().lower()
    by_email, by_ip = _limiters(s)
    ok_e, wait_e = by_email.check(email)
    ok_i, wait_i = by_ip.check(ip or "anon")
    if not (ok_e and ok_i):
        raise RateLimited("too many code requests; try again later", detail={"retry_after_s": max(wait_e, wait_i)})
    if not s.otp_email_allowed(email):
        return None
    now = utcnow()
    last = (
        await db.execute(select(OtpCode).where(OtpCode.email == email).order_by(OtpCode.created_at.desc()).limit(1))
    ).scalar_one_or_none()
    if last and (now - _aware(last.created_at)).total_seconds() < s.otp_resend_cooldown_s:
        raise RateLimited(
            "please wait before requesting another code", detail={"retry_after_s": s.otp_resend_cooldown_s}
        )
    await db.execute(update(OtpCode).where(OtpCode.email == email, OtpCode.consumed.is_(False)).values(consumed=True))
    code = f"{secrets.randbelow(10**6):06d}"
    db.add(OtpCode(email=email, code_hash=_hash(s, email, code), expires_at=now + timedelta(seconds=s.otp_ttl_s)))
    await db.flush()
    return code


async def verify_code(db: AsyncSession, s: Settings, email: str, code: str) -> str:
    """Consume a valid code and return the normalised email; raise AuthenticationError (generic) otherwise."""
    email = email.strip().lower()
    bad = AuthenticationError("invalid or expired code")
    row = (
        await db.execute(
            select(OtpCode)
            .where(OtpCode.email == email, OtpCode.consumed.is_(False))
            .order_by(OtpCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None or _aware(row.expires_at) < utcnow() or row.attempts >= s.otp_max_attempts:
        raise bad
    row.attempts += 1
    if not hmac.compare_digest(row.code_hash, _hash(s, email, code)):
        if row.attempts >= s.otp_max_attempts:
            row.consumed = True
        await db.commit()  # persist the attempt even though we raise
        raise bad
    row.consumed = True
    await db.flush()
    return email

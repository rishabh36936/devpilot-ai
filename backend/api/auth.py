from __future__ import annotations

from fastapi import APIRouter, Request
from sqlalchemy import select

from backend.api.deps import DB, Admin, CurrentUser, SettingsDep
from backend.core.errors import AuthenticationError, NotFound
from backend.core.tokens import (
    ADMIN_ISSUER,
    OTP_ISSUER,
    Identity,
    admin_email,
    mint_admin_token,
    mint_dev_token,
    mint_otp_token,
)
from backend.models.tables import AuditLog, User
from backend.observability.logging import trace_id_var
from backend.repositories.users import audit, upsert_user
from backend.schemas.common import (
    AdminLoginIn,
    AuditOut,
    DevLoginIn,
    DevLoginOut,
    OtpRequestIn,
    OtpRequestOut,
    OtpVerifyIn,
    RoleUpdate,
    UserOut,
)

router = APIRouter(tags=["auth"])


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user


@router.get("/admin/users", response_model=list[UserOut])
async def list_users(_: Admin, db: DB) -> list[User]:
    return list((await db.execute(select(User).order_by(User.email))).scalars())


@router.put("/admin/users/{user_id}/role", response_model=UserOut)
async def set_role(user_id: str, body: RoleUpdate, admin: Admin, db: DB) -> User:
    u = await db.get(User, user_id)
    if not u:
        raise NotFound("user not found")
    old, u.role = u.role, body.role
    await audit(
        db,
        action="user.role_change",
        user=admin,
        resource=u.email,
        trace_id=trace_id_var.get(),
        detail={"from": old, "to": body.role},
    )
    return u


@router.get("/admin/audit", response_model=list[AuditOut])
async def audit_log(_: Admin, db: DB, limit: int = 200) -> list[AuditLog]:
    limit = max(1, min(limit, 1000))
    return list((await db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))).scalars())


def build_dev_router() -> APIRouter:
    """Only mounted when AUTH_MODE=dev (which Settings refuses outside development/test)."""
    r = APIRouter(tags=["dev-auth"])

    @r.post("/auth/dev-login", response_model=DevLoginOut)
    async def dev_login(body: DevLoginIn, db: DB, settings: SettingsDep) -> DevLoginOut:
        ident = Identity("devpilot-dev-auth", f"dev:{body.email.lower()}", body.email.lower(), body.name or body.email)
        user = await upsert_user(db, ident, settings, dev_role=body.role)
        await audit(db, action="auth.dev_login", user=user, trace_id=trace_id_var.get(), detail={"role": user.role})
        token = mint_dev_token(settings, email=user.email, name=user.name)
        return DevLoginOut(access_token=token, user=UserOut.model_validate(user))

    return r


def build_otp_router() -> APIRouter:
    """Mounted when AUTH_MODE=otp: request an emailed 6-digit code, then exchange it for a session token."""
    from backend.services import mailer, otp

    r = APIRouter(tags=["otp-auth"])

    @r.post("/auth/otp/request", response_model=OtpRequestOut)
    async def otp_request(body: OtpRequestIn, request: Request, db: DB, settings: SettingsDep) -> OtpRequestOut:
        ip = request.client.host if request.client else ""
        email = body.email.strip().lower()
        code = await otp.issue_code(db, settings, email, ip)
        if code:
            await db.commit()  # the code must exist before the mail can be used
            await mailer.send_login_code(settings, email, code)
            await audit(db, action="auth.otp_requested", resource=email, trace_id=trace_id_var.get(), ip=ip)
        else:
            await audit(
                db, action="auth.otp_requested", resource=email, outcome="denied", trace_id=trace_id_var.get(), ip=ip
            )
        return OtpRequestOut(resend_after_s=settings.otp_resend_cooldown_s)  # identical response either way

    @r.post("/auth/otp/verify", response_model=DevLoginOut)
    async def otp_verify(body: OtpVerifyIn, request: Request, db: DB, settings: SettingsDep) -> DevLoginOut:
        ip = request.client.host if request.client else ""
        try:
            email = await otp.verify_code(db, settings, body.email, body.code)
        except AuthenticationError:
            await audit(
                db,
                action="auth.otp_verify",
                resource=body.email.lower(),
                outcome="denied",
                trace_id=trace_id_var.get(),
                ip=ip,
            )
            await db.commit()
            raise
        ident = Identity(OTP_ISSUER, f"otp:{email}", email, email)
        user = await upsert_user(db, ident, settings)
        await audit(
            db, action="auth.otp_login", user=user, trace_id=trace_id_var.get(), ip=ip, detail={"role": user.role}
        )
        return DevLoginOut(access_token=mint_otp_token(settings, email=email), user=UserOut.model_validate(user))

    return r


def build_admin_router() -> APIRouter:
    """Mounted only when ADMIN_USERNAME + ADMIN_PASSWORD_HASH are set. Username/password -> ADMIN session token."""
    import hmac

    from argon2 import PasswordHasher
    from argon2.exceptions import InvalidHashError, VerificationError

    from backend.core.errors import RateLimited
    from backend.core.ratelimit import RateLimiter

    ph = PasswordHasher()
    decoy = ph.hash("decoy-password-for-constant-time")
    by_ip, by_user = RateLimiter(10, 300), RateLimiter(5, 300)
    r = APIRouter(tags=["admin-auth"])

    @r.post("/auth/admin-login", response_model=DevLoginOut)
    async def admin_login(body: AdminLoginIn, request: Request, db: DB, settings: SettingsDep) -> DevLoginOut:
        ip = request.client.host if request.client else ""
        ok_i, wait_i = by_ip.check(ip or "anon")
        ok_u, wait_u = by_user.check(body.username.lower())
        if not (ok_i and ok_u):
            raise RateLimited(
                "too many sign-in attempts; try again later", detail={"retry_after_s": max(wait_i, wait_u)}
            )
        user_ok = hmac.compare_digest(body.username.encode(), settings.admin_username.encode())
        stored = settings.admin_password_hash.get_secret_value() if user_ok else decoy  # same work either way
        try:
            ph.verify(stored, body.password)
            pw_ok = user_ok
        except (VerificationError, InvalidHashError):
            pw_ok = False
        if not pw_ok:
            await audit(
                db,
                action="auth.admin_login",
                resource=body.username[:100],
                outcome="denied",
                trace_id=trace_id_var.get(),
                ip=ip,
            )
            await db.commit()
            raise AuthenticationError("invalid username or password")
        ident = Identity(
            ADMIN_ISSUER,
            f"admin:{settings.admin_username}",
            admin_email(settings.admin_username),
            settings.admin_username,
        )
        user = await upsert_user(db, ident, settings, force_role="ADMIN")
        await audit(db, action="auth.admin_login", user=user, trace_id=trace_id_var.get(), ip=ip)
        return DevLoginOut(
            access_token=mint_admin_token(settings, username=settings.admin_username), user=UserOut.model_validate(user)
        )

    return r

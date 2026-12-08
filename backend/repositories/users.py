from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings
from backend.core.tokens import Identity
from backend.database.base import utcnow
from backend.models.tables import AuditLog, User


async def upsert_user(
    db: AsyncSession, ident: Identity, settings: Settings, *, dev_role: str | None = None, force_role: str | None = None
) -> User:
    u = (
        await db.execute(select(User).where(User.issuer == ident.issuer, User.subject == ident.subject))
    ).scalar_one_or_none()
    if u is None:
        if force_role:
            role = force_role
        elif ident.email in settings.admin_email_set:
            role = "ADMIN"
        elif dev_role and settings.auth_mode == "dev":
            role = dev_role
        else:
            role = settings.default_role
        u = User(issuer=ident.issuer, subject=ident.subject, email=ident.email, name=ident.name, role=role)
        db.add(u)
    else:
        u.email, u.name = ident.email, ident.name or u.name
        if ident.email in settings.admin_email_set and u.role != "ADMIN":
            u.role = "ADMIN"
        elif dev_role and settings.auth_mode == "dev":  # dev login may switch roles to test RBAC
            u.role = dev_role
    if force_role:
        u.role = force_role
    now = utcnow()
    if u.last_login_at is None or (now - u.last_login_at.replace(tzinfo=now.tzinfo)).total_seconds() > 300:
        u.last_login_at = now  # throttled: avoid a write on every authenticated request
    await db.flush()
    return u


async def audit(
    db: AsyncSession,
    *,
    action: str,
    user: User | None = None,
    resource: str = "",
    outcome: str = "ok",
    trace_id: str = "",
    detail: dict | None = None,
    ip: str = "",
) -> None:
    db.add(
        AuditLog(
            user_id=user.id if user else "",
            email=user.email if user else "",
            action=action,
            resource=resource[:500],
            outcome=outcome,
            trace_id=trace_id,
            detail=detail or {},
            ip=ip,
        )
    )
    await db.flush()

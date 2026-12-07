from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from backend.api.deps import DB, Admin, CurrentUser, SettingsDep
from backend.core.errors import NotFound
from backend.core.tokens import Identity, mint_dev_token
from backend.models.tables import AuditLog, User
from backend.observability.logging import trace_id_var
from backend.repositories.users import audit, upsert_user
from backend.schemas.common import AuditOut, DevLoginIn, DevLoginOut, RoleUpdate, UserOut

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

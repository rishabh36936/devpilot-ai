"""FastAPI dependencies: authentication, RBAC, request context."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings, get_settings
from backend.core.errors import AuthenticationError, PermissionDenied
from backend.core.roles import Role
from backend.core.tokens import verify_bearer
from backend.database.session import session_maker
from backend.models.tables import User
from backend.observability.logging import trace_id_var
from backend.repositories.users import audit, upsert_user


async def get_db() -> AsyncIterator[AsyncSession]:
    async with session_maker()() as s:
        try:
            yield s
            await s.commit()
        except Exception:
            await s.rollback()
            raise


DB = Annotated[AsyncSession, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


async def current_user(request: Request, db: DB, settings: SettingsDep) -> User:
    """Validates the bearer token on EVERY call; the role always comes from the DB, never the token."""
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AuthenticationError("missing bearer token")
    ident = await verify_bearer(token.strip(), settings)
    user = await upsert_user(db, ident, settings)
    if not user.is_active:
        await audit(db, action="auth.inactive", user=user, outcome="denied", trace_id=trace_id_var.get())
        await db.commit()
        raise PermissionDenied("account disabled")
    request.state.user = user
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(minimum: Role) -> Callable[..., Awaitable[User]]:
    async def dep(request: Request, user: CurrentUser, db: DB) -> User:
        if not Role(user.role).at_least(minimum):
            await audit(
                db,
                action="rbac.denied",
                user=user,
                resource=f"{request.method} {request.url.path}",
                outcome="denied",
                trace_id=trace_id_var.get(),
                detail={"need": minimum.value, "have": user.role},
            )
            await db.commit()  # persist the audit row even though we raise
            raise PermissionDenied(f"requires role {minimum.value}")
        return user

    return dep


Viewer = Annotated[User, Depends(require_role(Role.VIEWER))]
Developer = Annotated[User, Depends(require_role(Role.DEVELOPER))]
Admin = Annotated[User, Depends(require_role(Role.ADMIN))]

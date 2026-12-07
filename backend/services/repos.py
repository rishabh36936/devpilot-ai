"""Repository connection + per-repo access control (enforced here and re-checked in MCP tools)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.errors import NotFound, PermissionDenied
from backend.core.roles import Role
from backend.core.safety import parse_repo_full_name
from backend.models.tables import RepoAccess, Repository, User
from backend.repositories.users import audit
from backend.services.container import get_container


async def accessible_repos(db: AsyncSession, user: User) -> list[Repository]:
    q = select(Repository).order_by(Repository.full_name)
    if user.role != Role.ADMIN.value:
        q = q.join(RepoAccess, RepoAccess.repo_id == Repository.id).where(RepoAccess.user_id == user.id)
    return list((await db.execute(q)).scalars())


async def accessible_repo_names(db: AsyncSession, user: User) -> list[str]:
    return [r.full_name for r in await accessible_repos(db, user)]


async def assert_repo_access(db: AsyncSession, user: User, full_name: str) -> Repository:
    """403 for both unknown and unauthorised repos (no enumeration of what is connected)."""
    parse_repo_full_name(full_name)
    repo = (await db.execute(select(Repository).where(Repository.full_name == full_name))).scalar_one_or_none()
    if repo is None:
        raise PermissionDenied("no access to this repository (connect it first or ask an admin)")
    if user.role == Role.ADMIN.value:
        return repo
    grant = (
        await db.execute(select(RepoAccess).where(RepoAccess.repo_id == repo.id, RepoAccess.user_id == user.id))
    ).scalar_one_or_none()
    if grant is None:
        await audit(db, action="repo.access_denied", user=user, resource=full_name, outcome="denied")
        await db.commit()
        raise PermissionDenied("no access to this repository (connect it first or ask an admin)")
    return repo


async def connect_repo(db: AsyncSession, user: User, full_name: str) -> Repository:
    parse_repo_full_name(full_name)
    existing = (await db.execute(select(Repository).where(Repository.full_name == full_name))).scalar_one_or_none()
    if existing is not None:
        return await assert_repo_access(
            db, user, full_name
        )  # already connected: access must be granted, not self-served
    meta = await get_container().github.get_repository(full_name)  # validates PAT visibility + owner allowlist
    repo = Repository(
        full_name=meta["full_name"],
        default_branch=meta["default_branch"],
        description=meta["description"],
        language=meta["language"],
        private=meta["private"],
        html_url=meta["html_url"],
        connected_by=user.id,
    )
    db.add(repo)
    await db.flush()
    db.add(RepoAccess(repo_id=repo.id, user_id=user.id, granted_by=user.id))
    await audit(db, action="repo.connect", user=user, resource=full_name)
    return repo


async def grant_access(db: AsyncSession, admin: User, full_name: str, email: str) -> None:
    repo = (await db.execute(select(Repository).where(Repository.full_name == full_name))).scalar_one_or_none()
    if repo is None:
        raise NotFound("repository not connected")
    target = (await db.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
    if target is None:
        raise NotFound("user has not signed in yet")
    have = (
        await db.execute(select(RepoAccess).where(RepoAccess.repo_id == repo.id, RepoAccess.user_id == target.id))
    ).scalar_one_or_none()
    if have is None:
        db.add(RepoAccess(repo_id=repo.id, user_id=target.id, granted_by=admin.id))
    await audit(db, action="repo.grant", user=admin, resource=full_name, detail={"to": email})


async def revoke_access(db: AsyncSession, admin: User, full_name: str, email: str) -> None:
    repo = (await db.execute(select(Repository).where(Repository.full_name == full_name))).scalar_one_or_none()
    target = (await db.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
    if repo is None or target is None:
        raise NotFound("repository or user not found")
    row = (
        await db.execute(select(RepoAccess).where(RepoAccess.repo_id == repo.id, RepoAccess.user_id == target.id))
    ).scalar_one_or_none()
    if row is not None:
        await db.delete(row)
    await audit(db, action="repo.revoke", user=admin, resource=full_name, detail={"from": email})

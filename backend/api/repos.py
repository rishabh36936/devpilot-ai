from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from backend.api.deps import DB, Admin, Developer, Viewer
from backend.core.errors import NotFound, PermissionDenied, ValidationFailed
from backend.core.roles import Role
from backend.core.safety import safe_repo_path, validate_ref
from backend.models.tables import IndexedFile, IndexRun, Repository
from backend.rag.filters import detect_language
from backend.rag.parsing import parse_file
from backend.rag.store import Filters
from backend.repositories.users import audit
from backend.schemas.repos import ConnectIn, FileOut, GrantIn, IndexIn, IndexRunOut, IndexStatusOut, RepoOut, TreeOut
from backend.services import indexing
from backend.services import repos as repo_svc
from backend.services.container import get_container

router = APIRouter(prefix="/repos", tags=["repos"])


async def _browse_repo(db: DB, user: Any, owner: str, name: str) -> Any:
    """Repo for the read-only browse routes (tree/file/branches/metadata) and the public index read routes.

    Connected repos go through the normal grant check. An unconnected PUBLIC repo is read straight through the
    GitHub API: no grant is created and nothing is written to the DB. Private repos still require a grant.
    The fallback's `id` is the DB row id when the repo was connected by someone, otherwise None (no index data)."""
    full_name = f"{owner}/{name}"
    try:
        return await repo_svc.assert_repo_access(db, user, full_name)
    except PermissionDenied:
        row = (
            await db.execute(select(Repository).where(Repository.full_name == full_name))
        ).scalar_one_or_none()
        if row is not None and row.private:
            raise PermissionDenied("no access to this repository") from None
        try:
            meta = await get_container().github.get_repository(full_name)  # owner allowlist + token visibility
        except NotFound:
            raise PermissionDenied("no access to this repository (connect it first or ask an admin)") from None
        if meta["private"]:
            raise
        row = (
            await db.execute(select(Repository).where(Repository.full_name == meta["full_name"]))
        ).scalar_one_or_none()
        return SimpleNamespace(
            id=row.id if row is not None else None,
            full_name=meta["full_name"],
            default_branch=meta["default_branch"],
        )


@router.get("/github", response_model=list[dict[str, Any]])
async def list_github_repos(user: Developer, db: DB) -> list[dict[str, Any]]:
    """Repos visible to the configured GitHub token, limited to the caller's grants (admins see all)."""
    repos = await get_container().github.list_repositories()
    if user.role == Role.ADMIN.value:
        return repos
    visible = {n.lower() for n in await repo_svc.accessible_repo_names(db, user)}
    return [r for r in repos if r["full_name"].lower() in visible]


@router.post("/connect", response_model=RepoOut)
async def connect(body: ConnectIn, user: Developer, db: DB) -> Repository:
    return await repo_svc.connect_repo(db, user, body.full_name)


@router.get("", response_model=list[RepoOut])
async def my_repos(user: Viewer, db: DB) -> list[Repository]:
    return await repo_svc.accessible_repos(db, user)


@router.post("/{owner}/{name}/access", status_code=204)
async def grant(owner: str, name: str, body: GrantIn, admin: Admin, db: DB) -> None:
    await repo_svc.grant_access(db, admin, f"{owner}/{name}", body.email)


@router.delete("/{owner}/{name}/access", status_code=204)
async def revoke(owner: str, name: str, body: GrantIn, admin: Admin, db: DB) -> None:
    await repo_svc.revoke_access(db, admin, f"{owner}/{name}", body.email)


@router.get("/{owner}/{name}/branches", response_model=list[dict[str, Any]])
async def branches(owner: str, name: str, user: Viewer, db: DB) -> list[dict[str, Any]]:
    repo = await _browse_repo(db, user, owner, name)
    return await get_container().github.get_branches(repo.full_name)


@router.get("/{owner}/{name}/metadata", response_model=dict[str, Any])
async def metadata(owner: str, name: str, user: Viewer, db: DB) -> dict[str, Any]:
    repo = await _browse_repo(db, user, owner, name)
    return await get_container().github.get_repository(repo.full_name)


@router.get("/{owner}/{name}/tree", response_model=TreeOut)
async def tree(owner: str, name: str, user: Viewer, db: DB, ref: str = Query(...), path: str = "") -> dict[str, Any]:
    repo = await _browse_repo(db, user, owner, name)
    return await get_container().github.get_tree(repo.full_name, validate_ref(ref), path=path)


@router.get("/{owner}/{name}/file", response_model=FileOut)
async def read_file(
    owner: str, name: str, user: Viewer, db: DB, path: str = Query(...), ref: str = Query(...)
) -> FileOut:
    repo = await _browse_repo(db, user, owner, name)
    f = await get_container().github.read_file(repo.full_name, safe_repo_path(path), validate_ref(ref))
    lang = detect_language(f["path"])
    syms: list[dict[str, Any]] = []
    imps: list[str] = []
    if f["content"] and lang:
        pf = parse_file(f["path"], lang, f["content"])
        syms = [
            {
                "name": s.name,
                "kind": s.kind,
                "start_line": s.start_line,
                "end_line": s.end_line,
                "signature": s.signature,
            }
            for s in pf.symbols[:300]
        ]
        imps = pf.imports[:200]
    from backend.core.secrets_scan import redact

    return FileOut(
        path=f["path"],
        sha=f["sha"],
        size=f["size"],
        content=redact(f["content"]),
        skipped=f["skipped"],
        language=lang,
        symbols=syms,
        imports=imps,
    )


@router.post("/{owner}/{name}/index", response_model=IndexRunOut, status_code=202)
async def start_index(owner: str, name: str, user: Developer, db: DB, body: IndexIn | None = None) -> IndexRun:
    body = body or IndexIn()
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    branch = body.branch or repo.default_branch
    validate_ref(branch)
    running = (
        (
            await db.execute(
                select(IndexRun).where(
                    IndexRun.repo_id == repo.id, IndexRun.branch == branch, IndexRun.status == "running"
                )
            )
        )
        .scalars()
        .first()
    )
    if running is not None:
        raise ValidationFailed("an index run for this branch is already in progress", detail={"run_id": running.id})
    await audit(db, action="index.start", user=user, resource=f"{repo.full_name}@{branch}", detail={"mode": body.mode})
    await db.commit()
    run_id = await indexing.start_index(get_container(), repo.id, branch, user.id, mode=body.mode)
    return (await db.execute(select(IndexRun).where(IndexRun.id == run_id))).scalar_one()


@router.get("/{owner}/{name}/index-runs", response_model=list[IndexRunOut])
async def index_runs(owner: str, name: str, user: Viewer, db: DB) -> list[IndexRun]:
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    return list(
        (
            await db.execute(
                select(IndexRun).where(IndexRun.repo_id == repo.id).order_by(IndexRun.created_at.desc()).limit(20)
            )
        ).scalars()
    )


@router.get("/{owner}/{name}/index-status", response_model=IndexStatusOut)
async def index_status(owner: str, name: str, user: Viewer, db: DB, branch: str = "") -> IndexStatusOut:
    repo = await _browse_repo(db, user, owner, name)
    branch = branch or repo.default_branch
    validate_ref(branch)
    last = None
    files = (0, 0)
    if repo.id is not None:  # unconnected public repos have no index rows: report an empty index, not an error
        last = (
            (
                await db.execute(
                    select(IndexRun)
                    .where(IndexRun.repo_id == repo.id, IndexRun.branch == branch, IndexRun.status == "done")
                    .order_by(IndexRun.created_at.desc())
                )
            )
            .scalars()
            .first()
        )
        files = (
            await db.execute(
                select(func.count(), func.coalesce(func.sum(IndexedFile.chunk_count), 0)).where(
                    IndexedFile.repo_id == repo.id, IndexedFile.branch == branch
                )
            )
        ).one()
    head = ""
    try:
        head = await get_container().github.resolve_ref(repo.full_name, branch)
    except Exception:  # noqa: S110  (status must still render when GitHub is unreachable)
        pass
    return IndexStatusOut(
        branch=branch,
        indexed_commit=last.commit_sha if last else "",
        head_commit=head,
        stale=bool(last and head and last.commit_sha != head),
        files=int(files[0]),
        chunks=int(files[1]),
        last_run=IndexRunOut.model_validate(last) if last else None,
    )


@router.get("/{owner}/{name}/indexed-files", response_model=list[dict[str, Any]])
async def indexed_files(owner: str, name: str, user: Viewer, db: DB, branch: str = "") -> list[dict[str, Any]]:
    repo = await _browse_repo(db, user, owner, name)
    if repo.id is None:  # unconnected public repo: nothing indexed yet
        return []
    rows = (
        await db.execute(
            select(IndexedFile)
            .where(IndexedFile.repo_id == repo.id, IndexedFile.branch == (branch or repo.default_branch))
            .order_by(IndexedFile.path)
            .limit(5000)
        )
    ).scalars()
    return [
        {
            "path": r.path,
            "language": r.language,
            "chunks": r.chunk_count,
            "size": r.size,
            "commit_sha": r.commit_sha,
            "symbols": r.symbols[:50],
            "imports": r.imports[:30],
        }
        for r in rows
    ]


@router.get("/{owner}/{name}/graph", response_model=dict[str, Any])
async def dependency_graph(
    owner: str,
    name: str,
    user: Viewer,
    db: DB,
    branch: str = "",
    level: str = Query("file", pattern="^(file|package)$"),
    max_nodes: int = Query(150, ge=10, le=500),
    include_tests: bool = True,
) -> dict[str, Any]:
    """File- or package-level dependency graph derived from the index (no extra GitHub calls)."""
    from backend.services.codegraph import build_graph

    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    rows = (
        (
            await db.execute(
                select(IndexedFile).where(
                    IndexedFile.repo_id == repo.id, IndexedFile.branch == (branch or repo.default_branch)
                )
            )
        )
        .scalars()
        .all()
    )
    files = [{"path": r.path, "language": r.language, "symbols": r.symbols, "imports": r.imports} for r in rows]
    return {"repo": repo.full_name, **build_graph(files, level=level, max_nodes=max_nodes, include_tests=include_tests)}


@router.delete("/{owner}/{name}/index", status_code=204)
async def delete_index(owner: str, name: str, user: Admin, db: DB) -> None:
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    await get_container().store.delete_repo(repo.full_name)
    from sqlalchemy import delete as sa_delete

    await db.execute(sa_delete(IndexedFile).where(IndexedFile.repo_id == repo.id))
    await audit(db, action="index.delete", user=user, resource=repo.full_name)


_ = (NotFound, Filters)

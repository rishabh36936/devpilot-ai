"""Operational endpoints: overview stats, MCP introspection/invocation, approvals, CI REST views."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter
from sqlalchemy import Integer, cast, func, select

from backend.agents.mcp_client import Toolbox
from backend.agents.specs import SPECS
from backend.api.deps import DB, Admin, Developer, Viewer
from backend.core.config import get_settings
from backend.core.errors import NotFound, PermissionDenied, ValidationFailed
from backend.core.secrets_scan import redact
from backend.database.base import utcnow
from backend.models.tables import AgentRun, Approval, Incident, IndexedFile, LLMUsage, ToolCall
from backend.repositories.users import audit
from backend.schemas.chat import ApprovalOut, McpCallIn
from backend.services.container import get_container
from backend.services.repos import accessible_repo_names, accessible_repos, assert_repo_access

router = APIRouter(tags=["ops"])

READ_ONLY_TOOLS = {n for s in SPECS.values() for n in s.tools}


async def _toolbox(db: DB, user: Any) -> Toolbox:
    names = await accessible_repo_names(db, user)
    return await Toolbox.open(get_settings(), user_id=user.id, email=user.email, role=user.role, repos=names)


@router.get("/overview")
async def overview(user: Viewer, db: DB) -> dict[str, Any]:
    repos = await accessible_repos(db, user)
    ids = [r.id for r in repos]
    names = [r.full_name for r in repos]
    files = chunks = 0
    if ids:
        row = (
            await db.execute(
                select(func.count(), func.coalesce(func.sum(IndexedFile.chunk_count), 0)).where(
                    IndexedFile.repo_id.in_(ids)
                )
            )
        ).one()
        files, chunks = int(row[0]), int(row[1])
    runs = (
        (
            await db.execute(
                select(AgentRun).where(AgentRun.user_id == user.id).order_by(AgentRun.created_at.desc()).limit(8)
            )
        )
        .scalars()
        .all()
    )
    agg = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(LLMUsage.prompt_tokens), 0),
                func.coalesce(func.sum(LLMUsage.completion_tokens), 0),
                func.coalesce(func.avg(LLMUsage.latency_ms), 0),
            ).where(LLMUsage.user_id == user.id)
        )
    ).one()
    tc = (
        await db.execute(
            select(
                ToolCall.tool,
                func.count(),
                func.sum(cast(ToolCall.ok, Integer)),
                func.avg(ToolCall.duration_ms),
            )
            .where(ToolCall.user_id == user.id, ToolCall.run_id != "")
            .group_by(ToolCall.tool)
        )
    ).all()
    agent_stats = (
        await db.execute(
            select(ToolCall.agent, func.count())
            .where(ToolCall.user_id == user.id, ToolCall.run_id != "")
            .group_by(ToolCall.agent)
        )
    ).all()
    fails = (
        (
            await db.execute(
                select(Incident)
                .where(Incident.repo_full_name.in_(names or ["-"]), Incident.kind == "ci")
                .order_by(Incident.created_at.desc())
                .limit(6)
            )
        )
        .scalars()
        .all()
    )
    store: dict[str, Any] = {}
    try:
        store = await get_container().store.stats()
    except Exception as e:
        store = {"error": type(e).__name__}
    return {
        "repos": [
            {"full_name": r.full_name, "default_branch": r.default_branch, "language": r.language} for r in repos
        ],
        "indexed_files": files,
        "indexed_chunks": chunks,
        "vector": store,
        "recent_runs": [
            {
                "id": r.id,
                "task": r.task[:120],
                "status": r.status,
                "agents": r.agents,
                "duration_ms": r.duration_ms,
                "repo": r.repo_full_name,
                "at": r.created_at.isoformat(),
            }
            for r in runs
        ],
        "recent_failures": [
            {
                "repo": i.repo_full_name,
                "signature": i.signature[:120],
                "run_id": i.run_id,
                "at": i.created_at.isoformat(),
            }
            for i in fails
        ],
        "llm_usage": {
            "calls": int(agg[0]),
            "prompt_tokens": int(agg[1]),
            "completion_tokens": int(agg[2]),
            "avg_latency_ms": int(agg[3]),
        },
        "tool_stats": [
            {"tool": t, "calls": int(n), "success": int(ok or 0), "avg_ms": int(ms or 0)} for t, n, ok, ms in tc
        ],
        "agent_stats": [{"agent": a, "tool_calls": int(n)} for a, n in agent_stats],
    }


@router.get("/usage/summary")
async def usage_summary(user: Viewer, db: DB, days: int = 14, scope: str = "me") -> dict[str, Any]:
    """Token utilisation. Everyone sees their own; ADMIN may pass scope=all for the whole workspace."""
    from backend.services import usage as usage_svc

    all_users = scope == "all" and user.role == "ADMIN"
    return await usage_svc.summary(db, get_settings(), user_id=None if all_users else user.id, days=days)


@router.get("/mcp/health")
async def mcp_health(_: Viewer) -> dict[str, Any]:
    base = get_settings().mcp_server_url.rsplit("/mcp", 1)[0]
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(f"{base}/health")
            return {"status": "ok" if r.status_code == 200 else "error", **(r.json() if r.status_code == 200 else {})}
    except httpx.HTTPError as e:
        return {"status": "unreachable", "error": type(e).__name__}


@router.get("/mcp/tools")
async def mcp_tools(user: Viewer, db: DB) -> list[dict[str, Any]]:
    """Dynamic discovery through the real MCP client (not a static list)."""
    box = await _toolbox(db, user)
    return [
        {
            "name": s["function"]["name"],
            "description": s["function"]["description"],
            "input_schema": s["function"]["parameters"],
            "used_by": sorted(a for a, sp in SPECS.items() if s["function"]["name"] in sp.tools),
        }
        for s in box.openai_specs()
    ]


@router.post("/mcp/call")
async def mcp_call(body: McpCallIn, user: Developer, db: DB) -> dict[str, Any]:
    if body.tool not in READ_ONLY_TOOLS:
        raise ValidationFailed("only read-only tools can be invoked directly; write actions go through approvals")
    await assert_repo_access(db, user, body.repo)
    box = await _toolbox(db, user)
    res = await box.call(body.tool, {**body.arguments, "repo": body.repo})
    await audit(
        db, action="mcp.call", user=user, resource=f"{body.tool}@{body.repo}", outcome="ok" if res.ok else "error"
    )
    return {"ok": res.ok, "data": res.data, "error": redact(res.error), "duration_ms": res.duration_ms}


@router.get("/approvals", response_model=list[ApprovalOut])
async def my_approvals(user: Viewer, db: DB) -> list[Approval]:
    return list(
        (
            await db.execute(
                select(Approval).where(Approval.user_id == user.id).order_by(Approval.created_at.desc()).limit(50)
            )
        ).scalars()
    )


async def _own_pending(db: DB, user: Any, aid: str) -> Approval:
    a = await db.get(Approval, aid)
    if a is None or a.user_id != user.id:
        raise NotFound("approval not found")
    return a


@router.post("/approvals/{aid}/approve", response_model=ApprovalOut)
async def approve(aid: str, user: Developer, db: DB) -> Approval:
    a = await _own_pending(db, user, aid)
    if a.status != "pending":
        raise ValidationFailed(f"approval is {a.status}")
    await assert_repo_access(db, user, a.repo_full_name)
    a.status, a.decided_by, a.decided_at = "approved", user.id, utcnow()
    await audit(db, action="approval.approve", user=user, resource=a.repo_full_name, detail={"action": a.action})
    return a


@router.post("/approvals/{aid}/reject", response_model=ApprovalOut)
async def reject(aid: str, user: Developer, db: DB) -> Approval:
    a = await _own_pending(db, user, aid)
    if a.status != "pending":
        raise ValidationFailed(f"approval is {a.status}")
    a.status, a.decided_by, a.decided_at = "rejected", user.id, utcnow()
    await audit(db, action="approval.reject", user=user, resource=a.repo_full_name)
    return a


@router.post("/approvals/{aid}/execute")
async def execute(aid: str, user: Developer, db: DB) -> dict[str, Any]:
    a = await _own_pending(db, user, aid)
    if not get_settings().enable_write_tools:
        raise PermissionDenied("write tools are disabled on this server (ENABLE_WRITE_TOOLS=false)")
    if a.status != "approved":
        raise ValidationFailed("approval must be approved before it can be executed")
    await assert_repo_access(db, user, a.repo_full_name)
    box = await _toolbox(db, user)
    res = await box.call("post_issue_comment", {"repo": a.repo_full_name, **a.params, "approval_id": a.id})
    await audit(
        db,
        action="approval.execute",
        user=user,
        resource=a.repo_full_name,
        outcome="ok" if res.ok else "error",
        detail={"action": a.action},
    )
    return {"ok": res.ok, "data": res.data, "error": redact(res.error)}


async def _ci_repo(db: DB, user: Any, owner: str, name: str) -> tuple[str, bool]:
    """(full_name, connected) for the CI routes. Connected repos need a grant. An unconnected PUBLIC repo is read
    through GitHub (read-only, nothing written), the same rule the repo browse routes use. Private repos without a
    grant stay denied."""
    full_name = f"{owner}/{name}"
    try:
        repo = await assert_repo_access(db, user, full_name)
        return repo.full_name, True
    except PermissionDenied:
        try:
            meta = await get_container().github.get_repository(full_name)
        except NotFound:
            raise PermissionDenied("no access to this repository (connect it first or ask an admin)") from None
        if meta["private"]:
            raise
        return meta["full_name"], False


@router.get("/ci/{owner}/{name}/runs", response_model=list[dict[str, Any]])
async def ci_runs(
    owner: str, name: str, user: Viewer, db: DB, branch: str = "", status: str = "", limit: int = 30
) -> list[dict[str, Any]]:
    full_name, _ = await _ci_repo(db, user, owner, name)
    return await get_container().github.get_workflow_runs(
        full_name, branch=branch, status=status, max_items=max(1, min(limit, 100))
    )


@router.get("/ci/{owner}/{name}/runs/{run_id}")
async def ci_run(owner: str, name: str, run_id: int, user: Viewer, db: DB) -> dict[str, Any]:
    full_name, _ = await _ci_repo(db, user, owner, name)
    gh = get_container().github
    run = await gh.get_workflow_run(full_name, run_id)
    jobs = await gh.get_run_jobs(full_name, run_id)
    return {"run": run, "jobs": jobs}


@router.get("/ci/{owner}/{name}/incidents", response_model=list[dict[str, Any]])
async def incidents(owner: str, name: str, user: Viewer, db: DB) -> list[dict[str, Any]]:
    full_name, connected = await _ci_repo(db, user, owner, name)
    if not connected:  # incident memory only exists for connected repos
        return []
    rows = (
        await db.execute(
            select(Incident).where(Incident.repo_full_name == full_name).order_by(Incident.created_at.desc()).limit(50)
        )
    ).scalars()
    return [
        {
            "id": i.id,
            "signature": i.signature,
            "summary": i.summary[:300],
            "root_cause": i.root_cause[:600],
            "run_id": i.run_id,
            "commit_sha": i.commit_sha,
            "at": i.created_at.isoformat(),
        }
        for i in rows
    ]


@router.get("/admin/runs", response_model=list[dict[str, Any]])
async def all_runs(_: Admin, db: DB) -> list[dict[str, Any]]:
    rows = (await db.execute(select(AgentRun).order_by(AgentRun.created_at.desc()).limit(100))).scalars()
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "task": r.task[:100],
            "status": r.status,
            "agents": r.agents,
            "ms": r.duration_ms,
            "trace_id": r.trace_id,
        }
        for r in rows
    ]

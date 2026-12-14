"""Chat/agent run orchestration: auth'd context -> MCP toolbox -> LangGraph -> SSE events -> persistence."""

from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents.graph import build_graph
from backend.agents.mcp_client import Toolbox
from backend.agents.state import AgentState, RunContext
from backend.core.errors import NotFound, ValidationFailed
from backend.core.safety import validate_ref
from backend.core.secrets_scan import redact
from backend.database.session import session_scope
from backend.memory import long_term, short_term
from backend.models.tables import AgentRun, Conversation, Incident, Message, ToolCall, User
from backend.observability.context import current_user_id
from backend.observability.logging import get_logger, trace_id_var
from backend.schemas.chat import ChatIn
from backend.services.container import get_container
from backend.services.repos import accessible_repo_names, assert_repo_access, index_info
from backend.services.stacktrace import normalise_signature, parse_stack_trace

log = get_logger("chat")
_active: dict[str, int] = defaultdict(int)
MAX_CONCURRENT_RUNS_PER_USER = 2
RUN_DEADLINE_S = 240.0  # whole-run bound; per-agent bound is 240s in runtime.run_agent_by_name


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def build_task(req: ChatIn) -> str:
    msg = redact(req.message)
    if req.mode == "bug":
        t = f"Investigate this defect and propose a fix (do not modify code).\nDescription: {msg}"
        if req.stack_trace:
            t += f"\nStack trace (analyse it with analyse_stack_trace):\n```\n{redact(req.stack_trace)[:8000]}\n```"
        return t
    if req.mode == "ci":
        which = (
            f"workflow run id {req.run_id}"
            if req.run_id
            else "the most recent FAILED workflow run (find it with get_workflow_runs status=failure)"
        )
        return f"Analyse {which}: failing job/step, root cause, commit/PR correlation, similar past failures, suggested fix.\nUser note: {msg}"
    if req.mode == "review":
        which = f"pull request #{req.pr_number}" if req.pr_number else "the most relevant open pull request"
        return f"Perform a code review of {which}.\nUser note: {msg}"
    return msg


async def _structure(db: AsyncSession, repo: Any, branch: str) -> str:
    """Best-effort repo structure summary from the index; never blocks a chat answer."""
    try:
        from sqlalchemy import select

        from backend.models.tables import IndexedFile
        from backend.services.codegraph import build_graph, structure_summary

        rows = (
            (await db.execute(select(IndexedFile).where(IndexedFile.repo_id == repo.id, IndexedFile.branch == branch)))
            .scalars()
            .all()
        )
        files = [{"path": r.path, "language": r.language, "symbols": r.symbols, "imports": r.imports} for r in rows]
        return structure_summary(build_graph(files, max_nodes=10))
    except Exception as e:
        log.warning("structure_summary_failed", error=type(e).__name__)
        return ""


async def prepare(db: AsyncSession, user: User, req: ChatIn) -> dict[str, Any]:
    """Validate everything that needs the request-scoped session. Returns plain data for the stream."""
    repo_name, branch, idx, structure = req.repo or "", "", {}, ""
    if repo_name:
        repo = await assert_repo_access(db, user, repo_name)
        branch = validate_ref(req.branch or repo.default_branch)
        idx = await index_info(db, repo, branch)
        structure = await _structure(db, repo, branch)
    if req.mode != "chat" and not repo_name:
        raise ValidationFailed(f"mode '{req.mode}' requires a repository")
    if req.conversation_id:
        conv = await short_term.get_owned_conversation(db, user.id, req.conversation_id)
    else:
        conv = Conversation(
            user_id=user.id, title=redact(req.message)[:60], repo_full_name=repo_name, branch=branch, kind=req.mode
        )
        db.add(conv)
        await db.flush()
    hist = await short_term.history(db, conv.id)
    mem = (
        await long_term.recall_context(db, user.id, repo_name)
        if repo_name
        else await long_term.recall_context(db, user.id, "")
    )
    repos = await accessible_repo_names(db, user)
    if repo_name and repo_name not in repos:
        raise NotFound("repository not accessible")
    return {
        "conv_id": conv.id,
        "history": hist,
        "memory": mem,
        "repos": repos,
        "repo": repo_name,
        "branch": branch,
        "index_info": idx,
        "structure": structure,
        "user": {"id": user.id, "email": user.email, "role": user.role},
    }


async def stream_run(req: ChatIn, prep: dict[str, Any], *, is_disconnected: Any = None) -> AsyncIterator[str]:
    uid = prep["user"]["id"]
    if _active[uid] >= MAX_CONCURRENT_RUNS_PER_USER:
        yield sse("error", {"message": "Too many concurrent runs; wait for the current one to finish.", "retry": True})
        yield sse("done", {"ok": False})
        return
    _active[uid] += 1
    try:
        async for chunk in _stream_inner(req, prep, is_disconnected):
            yield chunk
    finally:
        _active[uid] -= 1


async def _stream_inner(req: ChatIn, prep: dict[str, Any], is_disconnected: Any) -> AsyncIterator[str]:
    c = get_container()
    user = prep["user"]
    uid = user["id"]
    current_user_id.set(uid)
    trace_id = trace_id_var.get()
    t0 = time.monotonic()
    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def emit(ev: str, data: dict[str, Any]) -> None:
        await queue.put((ev, data))

    async with session_scope() as db:
        run = AgentRun(
            trace_id=trace_id,
            user_id=uid,
            conversation_id=prep["conv_id"],
            repo_full_name=prep["repo"],
            task=redact(req.message)[:2000],
            status="running",
        )
        db.add(run)
        await db.flush()
        run_id = run.id
    await emit(
        "run_start",
        {
            "run_id": run_id,
            "trace_id": trace_id,
            "conversation_id": prep["conv_id"],
            "repo": prep["repo"],
            "branch": prep["branch"],
        },
    )

    toolbox = Toolbox(c.settings)
    mcp_error = ""
    if not prep["repo"]:
        # No repo: no MCP server is opened, but the general_knowledge agent still needs web_search.
        from backend.tools.websearch import WEB_SEARCH_TOOL

        toolbox.add_local(WEB_SEARCH_TOOL)
    if prep["repo"]:
        try:
            toolbox = await Toolbox.open(
                c.settings, user_id=uid, email=user["email"], role=user["role"], repos=prep["repos"]
            )
            await emit("mcp_ready", {"tools": toolbox.names()})
        except Exception as e:
            log.warning("mcp_unavailable", error=f"{type(e).__name__}: {redact(str(e))[:200]}")
            mcp_error = "Repository tool server unavailable; repository-specific claims are not grounded."

    ctx = RunContext(
        llm=c.llm,
        toolbox=toolbox,
        emit=emit,
        run_id=run_id,
        trace_id=trace_id,
        fast_model=c.settings.llm_fast_model,
    )
    try:
        cp = await c.checkpointer()
    except Exception as e:  # checkpointing is durability, not correctness: degrade, never fail the answer
        log.warning("checkpointer_unavailable", error=type(e).__name__)
        cp = None
    graph = build_graph(ctx, cp)
    init: AgentState = {
        "task": build_task(req),
        "mode": req.mode,
        "user": user,
        "repo": prep["repo"],
        "branch": prep["branch"],
        "history": prep["history"],
        "memory_context": prep["memory"],
        "index_info": prep.get("index_info", {}),
        "structure_context": prep.get("structure", ""),
        "done": [],
        "notes": [],
        "evidence": [],
        "tool_trace": [],
        "errors": [mcp_error] if mcp_error else [],
        "approvals": [],
    }

    async def runner() -> AgentState:
        try:
            return await graph.ainvoke(init, config={"recursion_limit": 30, "configurable": {"thread_id": run_id}})  # type: ignore[no-any-return]
        finally:
            await queue.put(None)

    task = asyncio.create_task(runner())
    try:
        while True:
            remaining = RUN_DEADLINE_S - (time.monotonic() - t0)
            if remaining <= 0:
                # hard wall-clock bound: LLM retries/fallbacks can otherwise keep a run open for many minutes
                task.cancel()
                await _persist_failure(run_id, "run deadline exceeded", t0)
                yield sse("error", {"message": "The answer took too long and was stopped. Please try again.", "retry": True})
                yield sse("done", {"ok": False, "run_id": run_id})
                return
            try:
                item = await asyncio.wait_for(queue.get(), timeout=min(15, remaining))
            except TimeoutError:
                yield ": keepalive\n\n"
                if is_disconnected and await is_disconnected():
                    task.cancel()
                    break
                continue
            if item is None:
                break
            yield sse(item[0], item[1])
        final: AgentState = await task
    except asyncio.CancelledError:
        task.cancel()
        await _persist_failure(run_id, "client disconnected", t0)
        raise
    except Exception as e:
        log.error("run_failed", error=f"{type(e).__name__}: {str(e)[:200]}")
        await _persist_failure(run_id, f"{type(e).__name__}", t0)
        yield sse("error", {"message": "The run failed unexpectedly. Please try again.", "retry": True})
        yield sse("done", {"ok": False, "run_id": run_id})
        return

    answer = final.get("final_answer", "")
    if mcp_error and answer:
        answer = (
            answer.rstrip()
            + "\n\n**Evidence status:** The repository tool server was unavailable for this run, so repository-specific "
            "claims should be verified from the indexed source before relying on them."
        )
    cites = final.get("citations", [])
    ms = int((time.monotonic() - t0) * 1000)
    meta = {
        "plan": final.get("plan", []),
        "route_reason": final.get("route_reason", ""),
        "route_source": final.get("route_source", ""),
        "agents": [{"agent": n["agent"], "tool_calls": n["tool_calls"], "ok": n["ok"]} for n in final.get("notes", [])],
        "tool_trace": final.get("tool_trace", []),
        "timings_ms": {**ctx.timings, "total": ms},
        "models": sorted(m for m in ctx.models_used if m),
        "errors": final.get("errors", []),
        "security_findings": final.get("security_findings", []),
        "answer": final.get("answer_meta", {}),
        "run_id": run_id,
        "trace_id": trace_id,
    }
    try:
        async with session_scope() as db:
            from backend.services.usage import run_usage

            meta["usage"] = await run_usage(db, c.settings, trace_id)
    except Exception as e:  # accounting must never break an answer
        log.warning("run_usage_failed", error=type(e).__name__)
    meta["complexity"] = final.get("complexity", "")
    meta["complexity_reason"] = final.get("complexity_reason", "")
    approvals = final.get("approvals", [])
    await _persist_success(req, prep, run_id, answer, cites, meta, final, approvals, ms)
    yield sse("citations", {"citations": cites})
    if meta["security_findings"]:
        yield sse("security", {"findings": meta["security_findings"]})
    for a in approvals:
        yield sse("approval_request", a)
    yield sse("done", {"ok": True, "run_id": run_id, "conversation_id": prep["conv_id"], "meta": meta})


async def _persist_failure(run_id: str, why: str, t0: float) -> None:
    try:
        async with session_scope() as db:
            r = await db.get(AgentRun, run_id)
            if r:
                r.status, r.error, r.duration_ms = "failed", why[:300], int((time.monotonic() - t0) * 1000)
    except Exception:  # noqa: S110
        pass


async def _persist_success(
    req: ChatIn,
    prep: dict[str, Any],
    run_id: str,
    answer: str,
    cites: list[dict[str, Any]],
    meta: dict[str, Any],
    final: AgentState,
    approvals: list[dict[str, Any]],
    ms: int,
) -> None:
    uid, repo = prep["user"]["id"], prep["repo"]
    async with session_scope() as db:
        db.add(Message(conversation_id=prep["conv_id"], role="user", content=redact(req.message)))
        db.add(Message(conversation_id=prep["conv_id"], role="assistant", content=answer, citations=cites, meta=meta))
        conv = await db.get(Conversation, prep["conv_id"])
        if conv:
            short_term.merge_state(
                conv,
                repo=repo,
                branch=prep["branch"],
                last_plan=meta["plan"],
                last_paths=[c["path"] for c in cites][:10],
                last_run_id=run_id,
            )
        r = await db.get(AgentRun, run_id)
        if r:
            r.status = "awaiting_approval" if approvals else ("done" if answer else "failed")
            r.duration_ms, r.agents = ms, meta["plan"]
            r.state = {
                "plan": meta["plan"],
                "route": meta["route_source"],
                "agents": meta["agents"],
                "citations": [c["path"] for c in cites],
                "errors": meta["errors"][:10],
            }
        for t in final.get("tool_trace", []):
            db.add(
                ToolCall(
                    run_id=run_id,
                    user_id=uid,
                    trace_id=meta["trace_id"],
                    agent=t["agent"],
                    tool=t["tool"],
                    args=t["args"],
                    ok=t["ok"],
                    duration_ms=t["ms"],
                    error=t["error"],
                )
            )
        if repo and final.get("evidence"):
            await long_term.remember(
                db,
                user_id=uid,
                kind="investigation",
                title=redact(req.message)[:120],
                content=redact(answer)[:1200],
                repo=repo,
                trust="derived",
                data={"run_id": run_id, "paths": [c["path"] for c in cites][:10], "mode": req.mode},
            )
        if req.mode == "ci" and answer and final.get("evidence"):
            ci_logs = [e for e in final["evidence"] if e.get("chunk_type") == "ci_log"]
            if ci_logs:
                sig = " | ".join(sorted({e["symbol"] for e in ci_logs}))[:290]
                pt = parse_stack_trace(ci_logs[0]["text"])
                db.add(
                    Incident(
                        repo_full_name=repo,
                        signature=normalise_signature(pt.exception or sig, pt.message, pt.frames)
                        if pt.exception
                        else sig,
                        kind="ci",
                        summary=redact(ci_logs[0]["text"])[:500],
                        root_cause=redact(answer)[:1500],
                        run_id=str(req.run_id or ""),
                        commit_sha=ci_logs[0].get("commit_sha", ""),
                        user_id=uid,
                    )
                )
        if repo:
            await long_term.remember(
                db,
                user_id=uid,
                kind="frequent_repo",
                title=repo,
                content=f"used {repo}",
                repo=repo,
                trust="derived",
                replace_same_title=True,
            )

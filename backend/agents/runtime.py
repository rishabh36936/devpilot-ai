"""Specialist execution: LLM <-> MCP tool loop with allowlist, bounded iterations, untrusted-content wrapping."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from backend.agents.evidence import extract_evidence, merge_evidence
from backend.agents.specs import COMMON_RULES, SPECS, AgentSpec
from backend.agents.state import AgentNote, AgentState, RunContext
from backend.core.secrets_scan import find_secrets, redact, wrap_untrusted
from backend.integrations.llm.base import ToolCallRequest
from backend.observability.logging import get_logger

log = get_logger("agent")
MAX_TOOL_CHARS = 6000


def friendly_tool_error(err: str) -> str:
    """User-facing wording for a tool failure. Raw exception text (class names, internals) never reaches the stream."""
    e = err or ""
    if "internal_error" in e or "Tool failed" in e:
        return "The repository tool failed on the server; this part of the answer is missing evidence."
    if "timeout" in e:
        return "The repository tool timed out."
    if e.startswith(("forbidden", "Forbidden")) or "not accessible" in e:
        return "Access to this repository was refused for this tool."
    if "circuit open" in e:
        return "The tool is temporarily disabled after repeated failures."
    if "not available" in e:
        return "This tool is not available for this request."
    return "The tool call failed."


def _compact(tool: str, data: Any) -> str:
    """Shrink a tool result for the model context while keeping the citable facts."""
    if isinstance(data, dict):
        d = dict(data)
        for key in ("hits", "chunks"):
            if key in d:
                d[key] = [
                    {
                        k: (v[:1100] if k == "text" and isinstance(v, str) else v)
                        for k, v in h.items()
                        if k not in ("repo", "branch", "n")
                    }
                    for h in d[key]
                ]
        if "entries" in d:
            d["entries"] = [f"{e['type'][0]}:{e['path']}" for e in d["entries"][:300]]
        if "frames" in d:
            d["frames"] = [{k: v for k, v in f.items() if k != "commit_sha"} for f in d["frames"]]
        data = d
    s = json.dumps(data, ensure_ascii=False, default=str)
    return s if len(s) <= MAX_TOOL_CHARS else s[:MAX_TOOL_CHARS] + '..."[truncated]"'


def _assistant_msg(content: str, calls: list[ToolCallRequest]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": content or "",
        "tool_calls": [
            {
                "id": c.id or f"call_{i}",
                "type": "function",
                "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
            }
            for i, c in enumerate(calls)
        ],
    }


BRIEF = (
    "\nWhen you have enough evidence, reply with at most 100 words listing the key classes/methods found. "
    "A separate Answer step writes the full explanation from the sources, so do not write it yourself."
)


def build_context_block(state: AgentState) -> str:
    parts = [f"Repository: {state.get('repo') or '(none selected)'}   Branch: {state.get('branch') or '(default)'}"]
    if state.get("structure_context"):
        parts.append(
            "Repository structure (derived from the index; orientation only, verify with tools):\n"
            + state["structure_context"]
        )
    if state.get("memory_context"):
        parts.append("User memory (unverified, user-scoped; NOT evidence):\n" + state["memory_context"])
    prior = state.get("notes", [])
    if prior:
        parts.append(
            "Findings from earlier agents (summaries, verify before relying):\n"
            + "\n".join(f"- [{n['agent']}] {n['summary'][:900]}" for n in prior)
        )
    return "\n\n".join(parts)


async def _prime_index_evidence(spec: AgentSpec, state: AgentState, ctx: RunContext) -> list[dict[str, Any]]:
    """Overview questions on an indexed repo: fetch index evidence deterministically, not left to the model's first call."""
    if spec.name != "repository_understanding" or not (state.get("index_info") or {}).get("indexed_commit"):
        return []
    repo, branch = state.get("repo", ""), state.get("branch", "")
    res = await ctx.toolbox.call(
        "search_indexed_repository",
        {"repo": repo, "query": state["task"][:500], "branch": branch, "top_k": 8},
        allow=set(spec.tools),
    )
    if not res.ok:
        return []
    return extract_evidence("search_indexed_repository", res.data, repo, branch)


async def run_specialist(spec: AgentSpec, state: AgentState, ctx: RunContext) -> dict[str, Any]:
    t0 = time.monotonic()
    await ctx.emit("agent_start", {"agent": spec.name, "title": spec.title})
    allow = set(spec.tools)
    specs = ctx.toolbox.openai_specs(allow)
    if not specs:
        await ctx.emit("error", {"agent": spec.name, "message": "no MCP tools available for this agent"})
    repo = state.get("repo", "")
    branch = state.get("branch", "")
    primed = await _prime_index_evidence(spec, state, ctx)
    msgs: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": f"You are the {spec.title} agent of DevPilot AI.\n{spec.prompt}\n\n{COMMON_RULES}{BRIEF if spec.brief_final else ''}\nIn every tool call pass repo='{repo}' (and branch/ref='{branch or 'default branch'}' when relevant).",
        },
        *[m for m in state.get("history", [])[-4:] if m["role"] in ("user", "assistant")],
        {"role": "user", "content": f"{build_context_block(state)}\n\nTASK: {state['task']}"},
    ]
    evidence = merge_evidence(list(state.get("evidence", [])), primed)
    trace: list[dict[str, Any]] = []
    errors: list[str] = []
    calls_made, nudged, summary = 0, False, ""
    handoff = ""
    approvals: list[dict[str, Any]] = list(state.get("approvals", []))
    for _ in range(spec.max_iterations):
        try:
            resp = await ctx.llm.chat(
                msgs, tools=specs or None, max_tokens=500 if spec.brief_final else 1400, purpose=f"agent:{spec.name}"
            )
        except Exception as e:
            log.warning("agent_llm_failed", agent=spec.name, error=f"{type(e).__name__}: {str(e)[:160]}")
            errors.append(f"{spec.name}: the language model was unavailable")
            await ctx.emit("error", {"agent": spec.name, "message": errors[-1], "retry": False})
            break
        ctx.models_used.add(resp.model)
        if not resp.tool_calls:
            if spec.must_use_tools and calls_made == 0 and specs and not nudged:
                nudged = True
                msgs += [
                    {"role": "assistant", "content": resp.content or ""},
                    {
                        "role": "user",
                        "content": "You must call at least one tool to gather evidence before answering. Call one now.",
                    },
                ]
                continue
            summary = resp.content.strip()
            break
        msgs.append(_assistant_msg(resp.content, resp.tool_calls))
        for tc in resp.tool_calls[:4]:
            tc_id = tc.id or "call_0"
            args = {k: v for k, v in tc.arguments.items() if not k.startswith("_")}
            if "repo" in {
                p
                for s in specs
                if s["function"]["name"] == tc.name
                for p in s["function"]["parameters"].get("properties", {})
            }:
                args["repo"] = repo  # the repo is bound by the run, never chosen by the model
            await ctx.emit(
                "tool_call", {"agent": spec.name, "tool": tc.name, "args": {k: (str(v)[:120]) for k, v in args.items()}}
            )
            res = await ctx.toolbox.call(tc.name, args, allow=allow)
            calls_made += 1
            ev: list[dict[str, Any]] = []
            if res.ok:
                ev = extract_evidence(tc.name, res.data, repo, branch)
                evidence = merge_evidence(evidence, ev)
                if tc.name == "request_approval" and isinstance(res.data, dict):
                    approvals.append(res.data)
                content = wrap_untrusted(_compact(tc.name, res.data), source=f"tool:{tc.name}")
            else:
                content = f"TOOL ERROR: {redact(res.error)}"
                errors.append(f"{spec.name}.{tc.name}: {friendly_tool_error(res.error)}")
            trace.append(
                {
                    "agent": spec.name,
                    "tool": tc.name,
                    "args": {k: str(v)[:80] for k, v in args.items()},
                    "ok": res.ok,
                    "ms": res.duration_ms,
                    "error": res.error[:200],
                }
            )
            await ctx.emit(
                "tool_result",
                {
                    "agent": spec.name,
                    "tool": tc.name,
                    "ok": res.ok,
                    "ms": res.duration_ms,
                    "evidence": len(ev),
                    "error": friendly_tool_error(res.error) if not res.ok else "",
                },
            )
            if res.ok and ev:
                await ctx.emit(
                    "retrieval",
                    {
                        "agent": spec.name,
                        "tool": tc.name,
                        "hits": [
                            {
                                "path": e["path"],
                                "symbol": e["symbol"],
                                "start_line": e["start_line"],
                                "end_line": e["end_line"],
                                "score": e["score"],
                            }
                            for e in ev
                        ][:10],
                    },
                )
            msgs.append({"role": "tool", "tool_call_id": tc_id, "name": tc.name, "content": content})
    else:
        # iteration budget exhausted while still calling tools: force a final answer without tools
        try:
            msgs.append(
                {
                    "role": "user",
                    "content": "Tool budget exhausted. Write your findings now from the evidence gathered; do not call tools.",
                }
            )
            resp = await ctx.llm.chat(msgs, max_tokens=1200, purpose=f"agent:{spec.name}:final")
            summary = resp.content.strip()
            ctx.models_used.add(resp.model)
        except Exception as e:
            errors.append(f"{spec.name}: final summary failed ({type(e).__name__})")
    if not summary and evidence and not errors:
        summary = "(agent produced no written summary; see gathered evidence)"
    for h in spec.handoffs:  # explicit, whitelisted handoff marker only
        if f"HANDOFF:{h}" in summary:
            handoff = h
            summary = summary.replace(f"HANDOFF:{h}", "").strip()
    ms = int((time.monotonic() - t0) * 1000)
    ctx.timings[spec.name] = ms
    note: AgentNote = {
        "agent": spec.name,
        "summary": redact(summary)[:4000],
        "tool_calls": calls_made,
        "ok": bool(summary) and not (errors and not evidence),
        "handoff": handoff,
    }
    await ctx.emit("agent_done", {"agent": spec.name, "ms": ms, "tool_calls": calls_made, "ok": note["ok"]})
    out: dict[str, Any] = {
        "notes": [note],
        "done": [spec.name],
        "evidence": evidence,
        "tool_trace": trace,
        "errors": errors,
        "approvals": approvals,
    }
    if handoff and handoff not in state.get("plan", []) and len(state.get("plan", [])) < ctx.max_agents:
        out["plan"] = [*state.get("plan", []), handoff]
    return out


def security_scan(evidence: list[dict[str, Any]]) -> list[str]:
    """Deterministic (non-LLM) findings over retrieved content: secrets and prompt-injection markers."""
    from backend.core.secrets_scan import injection_signals

    out: list[str] = []
    for e in evidence:
        loc = f"{e['path']}:{e.get('start_line', 0)}"
        raw = e.get("raw_text", e["text"])
        if find_secrets(raw):
            out.append(f"Possible hard-coded secret at {loc} (value withheld)")
        if injection_signals(raw):
            out.append(f"Prompt-injection-style text in repository content at {loc} (treated as data, ignored)")
    return list(dict.fromkeys(out))[:20]


async def run_agent_by_name(name: str, state: AgentState, ctx: RunContext) -> dict[str, Any]:
    return await asyncio.wait_for(run_specialist(SPECS[name], state, ctx), timeout=240)

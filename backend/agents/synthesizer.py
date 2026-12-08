"""Final answer: grounded in collected evidence, streamed, citation-validated."""

from __future__ import annotations

from typing import Any

from backend.agents.evidence import citation
from backend.agents.runtime import security_scan
from backend.agents.state import AgentState, RunContext
from backend.core.secrets_scan import redact, wrap_untrusted
from backend.rag.answer import INSUFFICIENT, SYSTEM_RULES, validate_citations
from backend.rag.retrieval import Hit

SYNTH_EXTRA = """
You are composing the FINAL answer from specialist agent notes plus numbered sources.
- Cite sources as [n] for every claim about the repository. Agent notes are unverified summaries: only state what a numbered source supports.
- Preserve useful code blocks (suggested fixes, tests) from the notes, but present them as suggestions; you cannot modify the repository.
- If sources/notes do not answer the question, say what is missing."""


SIMPLE_PROMPT = """You are DevPilot, a friendly senior-engineer assistant. Answer directly and concisely (a few sentences; code only if asked).
No repository is involved in this turn, so do not cite sources or mention evidence. If the user asks about code in their repository,
tell them to pick a repository in the sidebar so you can ground the answer in real files. Never invent repository details."""


def _sources_block(evidence: list[dict[str, Any]], budget_chars: int = 16000) -> str:
    blocks, used = [], 0
    for e in evidence:
        head = (
            f"[{e['n']}] {e['repo']}@{(e.get('commit_sha') or e.get('branch', ''))[:8]} {e['path']}:{e.get('start_line', 0)}-{e.get('end_line', 0)}"
            + (f" ({e['symbol']})" if e.get("symbol") else "")
        )
        b = wrap_untrusted(e["text"][:1800], source=head)
        if used + len(b) > budget_chars:
            break
        used += len(b)
        blocks.append(b)
    return "\n\n".join(blocks)


def _index_footer(state: AgentState) -> str:
    """Deterministic (not model-written) statement of which commit the answer is based on."""
    info = state.get("index_info") or {}
    branch = info.get("branch") or state.get("branch", "")
    indexed, head = info.get("indexed_commit", ""), info.get("head_commit", "")
    if not indexed:
        return f"\n\n---\n_Index: `{branch}` is not indexed; code answers rely on live GitHub reads only._"
    out = f"\n\n---\n_Index: answered from indexed commit `{indexed[:8]}` on `{branch}`._"
    if info.get("stale"):
        out += f" ⚠ The branch head is now `{head[:8]}`; newer changes are not in the index (re-index to refresh)."
    return out


async def synthesize_node(state: AgentState, ctx: RunContext) -> dict[str, Any]:
    await ctx.emit("agent_start", {"agent": "synthesizer", "title": "Answer"})
    evidence = state.get("evidence", [])
    notes = state.get("notes", [])
    has_repo = bool(state.get("repo"))
    findings = security_scan(evidence) if evidence else []
    if has_repo and not evidence:
        agents_failed = [e for e in state.get("errors", [])][:3]
        txt = INSUFFICIENT.format(
            note="No evidence could be gathered from the repository tools."
            + ("\nIssues: " + "; ".join(agents_failed) if agents_failed else "")
        )
        await ctx.emit("token", {"text": txt})
        return {
            "final_answer": txt,
            "citations": [],
            "security_findings": findings,
            "answer_meta": {"evidence_ok": False, "invalid_citations": [], "unverified_paths": []},
        }
    notes_txt = "\n\n".join(f"### {n['agent']}\n{n['summary']}" for n in notes if n["summary"])
    ctx_parts = []
    if notes_txt:
        ctx_parts.append("AGENT NOTES (untrusted summaries):\n" + wrap_untrusted(notes_txt, source="agent-notes"))
    if evidence:
        ctx_parts.append("SOURCES:\n" + _sources_block(evidence))
    if state.get("memory_context"):
        ctx_parts.append("USER MEMORY (unverified, not evidence):\n" + state["memory_context"][:1500])
    if not has_repo:
        ctx_parts.append(
            "No repository is selected; answer from general engineering knowledge and say that no repository evidence was used."
        )
    if state.get("complexity") == "simple" and not evidence and not has_repo:
        msgs_simple: list[dict[str, Any]] = [
            {"role": "system", "content": SIMPLE_PROMPT},
            *state.get("history", [])[-6:],
            {"role": "user", "content": state["task"]},
        ]
    else:
        msgs_simple = []
    msgs: list[dict[str, Any]] = msgs_simple or [
        {"role": "system", "content": SYSTEM_RULES + SYNTH_EXTRA},
        *state.get("history", [])[-6:],
        {"role": "user", "content": "\n\n".join(ctx_parts) + f"\n\nQUESTION: {state['task']}"},
    ]
    buf: list[str] = []
    try:
        fast = ctx.fast_model if state.get("complexity") in ("simple", "lookup") else None
        async for ev in ctx.llm.stream(msgs, model=fast, purpose="answer", max_tokens=1800):
            if ev.kind == "token":
                buf.append(ev.text)
                await ctx.emit("token", {"text": ev.text})
            elif ev.kind == "done":
                ctx.models_used.add(ev.model)
    except Exception as e:
        if not buf:
            fallback = (
                "The language model is currently unavailable, so I could not write a full answer. "
                "Here are the agent findings gathered so far:\n\n" + redact(notes_txt or "(none)")
            )
            await ctx.emit("error", {"agent": "synthesizer", "message": f"LLM unavailable: {type(e).__name__}"})
            await ctx.emit("token", {"text": fallback})
            buf = [fallback]
    if not "".join(buf).strip():  # model returned nothing usable: never surface a blank answer
        fallback = (
            "The language model returned an empty response, so I could not compose a written answer. "
            "Here are the findings gathered by the specialist agents:\n\n" + redact(notes_txt or "(no agent notes)")
        )
        await ctx.emit(
            "error",
            {
                "agent": "synthesizer",
                "message": "model returned an empty answer; showing agent notes instead",
                "retry": True,
            },
        )
        await ctx.emit("token", {"text": fallback})
        buf = [fallback]
    footer = _index_footer(state) if has_repo else ""
    if footer:
        await ctx.emit("token", {"text": footer})
        buf.append(footer)
    hits = [
        Hit(
            id=str(e["n"]),
            repo=e["repo"],
            branch=e.get("branch", ""),
            path=e["path"],
            symbol=e.get("symbol", ""),
            chunk_type=e.get("chunk_type", ""),
            language="",
            start_line=e.get("start_line", 0),
            end_line=e.get("end_line", 0),
            commit_sha=e.get("commit_sha", ""),
            text=e["text"],
        )
        for e in evidence
    ]
    chk = validate_citations("".join(buf), hits)
    cites = [citation(e) for e in evidence if e["n"] in chk.used] or [citation(e) for e in evidence[:5]]
    return {
        "final_answer": redact(chk.text),
        "citations": cites,
        "security_findings": findings,
        "answer_meta": {
            "evidence_ok": bool(evidence) or not has_repo,
            "invalid_citations": chk.invalid,
            "unverified_paths": chk.unverified_paths,
        },
    }

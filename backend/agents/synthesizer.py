"""Final answer: grounded in collected evidence, streamed, citation-validated."""

from __future__ import annotations

from typing import Any

from backend.agents.evidence import citation
from backend.agents.markup import MarkupStripper, strip_markup
from backend.agents.runtime import security_scan
from backend.agents.state import AgentState, RunContext
from backend.core.secrets_scan import redact, wrap_untrusted
from backend.rag.answer import SYSTEM_RULES, validate_citations
from backend.rag.retrieval import Hit

strip_reasoning = strip_markup  # kept for existing callers; now also strips tool-call markup


SYNTH_EXTRA = """
You are composing the FINAL answer from specialist agent notes plus numbered sources.
- Cite sources as [n] for every claim that a numbered source supports, whether it is repository code or a web result. Put the [n] marker in the sentence that uses the source. Agent notes are unverified summaries: only state what a numbered source supports.
- Preserve useful code blocks (suggested fixes, tests) from the notes, but present them as suggestions; you cannot modify the repository.
- If sources/notes do not answer the question, say what is missing."""

BEST_EFFORT_SYSTEM = SYSTEM_RULES.replace(
    "1. Answer ONLY from the numbered sources below.",
    "1. Answer from the numbered sources when there are any; when there are none, follow the no-sources rules below.",
)

BEST_EFFORT_EXTRA = """
No sources were found for this question (the search or repository tools returned nothing usable).
- Give a best-effort answer from general engineering knowledge, and label it clearly as unverified and not taken from this repository or any source.
- Do NOT use [n] citation markers and do NOT invent sources, URLs, files, or line numbers.
- End with a short 'Not found:' line stating what the sources could not confirm."""


SIMPLE_PROMPT = """You are DevPilot, a friendly senior-engineer assistant. Answer directly and concisely (a few sentences; code only if asked).
No repository is involved in this turn, so do not cite sources or mention evidence. If the user asks about code in their repository,
tell them to pick a repository in the sidebar so you can ground the answer in real files. Never invent repository details."""


def _sources_block(evidence: list[dict[str, Any]], budget_chars: int = 16000) -> str:
    blocks, used = [], 0
    for e in evidence:
        if e.get("chunk_type") == "web":
            head = f"[{e['n']}] web: {e.get('symbol') or e['path']} <{e['path']}>"
        else:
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


def _extractive_fallback(evidence: list[dict[str, Any]], limit: int = 5, snippet_chars: int = 700) -> str:
    """Model-free answer: the best retrieved passages with their citations, used when the LLM is unavailable."""
    out: list[str] = []
    for e in evidence[:limit]:
        text = redact(strip_markup(str(e.get("text", "")))).strip()[:snippet_chars]
        if not text:
            continue
        if e.get("chunk_type") == "web":
            head = f"**[{e['n']}]** {e.get('symbol') or e['path']} — {e['path']}"
            out.append(f"{head}\n\n> " + text.replace("\n", "\n> "))
        else:
            span = f":{e.get('start_line', 0)}-{e.get('end_line', 0)}" if e.get("start_line") else ""
            sym = f" · `{e['symbol']}`" if e.get("symbol") else ""
            out.append(f"**[{e['n']}]** `{e['path']}{span}`{sym}\n\n```\n{text}\n```")
    return "\n\n".join(out)


REPO_NO_EVIDENCE_EXTRA = """
The repository could not be searched for this question (no indexed passages were retrieved).
- Do NOT name repository files, paths, classes, functions or line numbers, and do NOT use [n] markers.
- Say plainly that the indexed code could not be retrieved for this question, and suggest re-asking or checking the index."""


def _index_footer(state: AgentState, has_evidence: bool = True) -> str:
    """Deterministic (not model-written) statement of which commit the answer is based on."""
    info = state.get("index_info") or {}
    branch = info.get("branch") or state.get("branch", "")
    if state.get("route_source") == "no_index":
        return f"\n\n---\n_Source: web search. `{branch}` is not indexed, so this answer does not use repository code._"
    indexed, head = info.get("indexed_commit", ""), info.get("head_commit", "")
    if not indexed:
        return f"\n\n---\n_Index: `{branch}` is not indexed; code answers rely on live GitHub reads only._"
    if not has_evidence:
        return (
            f"\n\n---\n_Index: `{branch}` is indexed at `{indexed[:8]}`, but no indexed passages matched this question; "
            "the answer is not grounded in repository code._"
        )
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
    no_evidence = not evidence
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
    if no_evidence:
        system = BEST_EFFORT_SYSTEM + BEST_EFFORT_EXTRA + (REPO_NO_EVIDENCE_EXTRA if has_repo else "")
    else:
        system = SYSTEM_RULES + SYNTH_EXTRA
    msgs: list[dict[str, Any]] = msgs_simple or [
        {"role": "system", "content": system},
        *state.get("history", [])[-6:],
        {"role": "user", "content": "\n\n".join(ctx_parts) + f"\n\nQUESTION: {state['task']}"},
    ]
    buf: list[str] = []
    stripper = MarkupStripper()  # tool-call / reasoning markup never reaches the client as tokens
    try:
        fast = ctx.fast_model if state.get("complexity") in ("simple", "lookup") else None
        async for ev in ctx.llm.stream(msgs, model=fast, purpose="answer", max_tokens=1800):
            if ev.kind == "token":
                clean = stripper.feed(ev.text)
                if clean:
                    buf.append(clean)
                    await ctx.emit("token", {"text": clean})
            elif ev.kind == "done":
                ctx.models_used.add(ev.model)
        tail = stripper.flush()
        if tail:
            buf.append(tail)
            await ctx.emit("token", {"text": tail})
    except Exception as e:
        # Never end the stream silently: say what happened, in the stream and as an error event.
        await ctx.emit("error", {"agent": "synthesizer", "message": f"LLM unavailable: {type(e).__name__}"})
        if not buf:
            passages = _extractive_fallback(evidence)
            if passages:
                fallback = (
                    "The language model is temporarily unavailable, so I can't write a summary right now. "
                    "These are the most relevant passages I retrieved for your question:\n\n" + passages
                )
            else:
                fallback = (
                    "The language model is temporarily unavailable, so I could not write a full answer. "
                    "Please try again in a few minutes.\n\n" + redact(strip_markup(notes_txt))
                ).rstrip()
        else:
            fallback = (
                "\n\n_The answer was interrupted because the language model became unavailable; it may be incomplete._"
            )
        await ctx.emit("token", {"text": fallback})
        buf.append(fallback)
    if not "".join(buf).strip():  # model returned nothing usable: never surface a blank answer
        fallback = (
            "The language model returned an empty response, so I could not compose a written answer. "
            "Here are the findings gathered by the specialist agents:\n\n"
            + redact(strip_markup(notes_txt) or "(no agent notes)")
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
    footer = _index_footer(state, has_evidence=bool(evidence)) if has_repo else ""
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
    chk = validate_citations(strip_markup("".join(buf)), hits)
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

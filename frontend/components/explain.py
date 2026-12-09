"""Plain-English explanations of what DevPilot is doing.

Live: step cards while a run streams. After the run: a "How this answer was built" panel.
It only reads fields the backend already sends (route plan/reason/source, agent names, tool trace,
timings, usage). It never shows hidden reasoning, prompts or secrets.
"""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.styles.theme import fmt_tokens

TOOL_PURPOSE: dict[str, str] = {
    "get_repository_metadata": "Checking basic repository facts (language, default branch, description)",
    "get_branches": "Listing branches so the answer targets the right line of development",
    "get_directory_tree": "Mapping the folder structure to find where relevant code lives",
    "read_file": "Opening the actual source file so the answer quotes real code",
    "search_indexed_repository": "Searching the hybrid index (keyword, semantic and symbol match) for relevant code",
    "search_code": "Running a code search across the repository",
    "retrieve_code_context": "Pulling surrounding code for the most relevant matches",
    "retrieve_similar_incidents": "Looking up similar past incidents and failures",
    "analyse_stack_trace": "Parsing the stack trace to find the frames that matter",
    "get_commit_history": "Reading recent commits to see what changed and when",
    "get_pull_requests": "Listing pull requests for review context",
    "get_pull_request_details": "Reading the diff and discussion of a pull request",
    "get_test_coverage_report": "Reading the coverage report to find untested code",
    "search_documentation": "Searching the project documentation",
}

AGENT_PURPOSE: dict[str, str] = {
    "repository_understanding": "Explains how the codebase is structured and how its parts connect",
    "bug_investigation": "Traces the failing path and checks similar past incidents",
    "code_review": "Reviews recent changes and pull requests for risks and quality",
    "testing": "Finds untested code and proposes the tests to write first",
    "ci_cd_analysis": "Reads CI runs and explains failures from logs and history",
    "documentation": "Answers from the project documentation and source comments",
    "security_analysis": "Looks for risky patterns, unsafe dependencies and exposed secrets",
}

AGENT_TITLE: dict[str, str] = {k: k.replace("_", " ").title() for k in AGENT_PURPOSE}

ROUTE_SOURCE_TEXT: dict[str, str] = {
    "llm": "The router model read your question and chose the specialists",
    "forced": "You picked this mode, so its fixed workflow ran",
    "heuristic_fallback": "The router model was unavailable, so keyword rules chose the specialists",
    "rule": "A quick question: answered directly on the fast tier, no specialists needed",
}


def purpose_of_tool(tool: str) -> str:
    return TOOL_PURPOSE.get(tool, "Running a repository tool to gather more context")


def agent_title(agent: str, fallback: str = "") -> str:
    return fallback or AGENT_TITLE.get(agent, agent.replace("_", " ").title())


def step_html(icon: str, headline: str, detail: str = "", tone: str = "") -> str:
    """One step card for the live timeline (HTML, safe-escaped)."""
    detail_html = f"<div class='dp-step-detail'>{html.escape(detail)}</div>" if detail else ""
    return (
        f"<div class='dp-step {tone}'><span class='dp-step-icon'>{icon}</span>"
        f"<div><div class='dp-step-head'>{html.escape(headline)}</div>{detail_html}</div></div>"
    )


def route_step(d: dict[str, Any]) -> str:
    plan = d.get("plan") or []
    source = d.get("source", "")
    who = ", ".join(agent_title(p) for p in plan) or "No specialists (direct answer)"
    why = ROUTE_SOURCE_TEXT.get(source, "")
    reason = d.get("reason", "")
    detail = " · ".join(x for x in (why, reason) if x)
    return step_html("🧭", f"Planned the work: {who}", detail)


def agent_step(agent: str, title: str = "") -> str:
    return step_html("▶️", f"{agent_title(agent, title)} started", AGENT_PURPOSE.get(agent, ""))


def tool_call_step(tool: str, args: dict[str, Any]) -> str:
    shown = ", ".join(f"{k}={v}" for k, v in args.items() if k != "repo")[:140]
    return step_html("🔧", f"{tool}", f"{purpose_of_tool(tool)}" + (f" · {shown}" if shown else ""))


def tool_result_step(tool: str, ok: bool, ms: int, evidence: int = 0, error: str = "") -> str:
    if not ok:
        return step_html("❌", f"{tool} failed after {ms} ms", error or "The tool returned an error", "bad")
    extra = f"{evidence} evidence item{'s' if evidence != 1 else ''} gathered" if evidence else "Completed"
    return step_html("✅", f"{tool} finished in {ms} ms", extra, "ok")


def render_timeline_css() -> None:
    st.markdown(
        "<style>"
        ".dp-step{display:flex;gap:.7rem;align-items:flex-start;padding:.55rem .75rem;margin:.35rem 0;"
        "border:1px solid rgba(148,163,184,.14);border-radius:12px;background:rgba(255,255,255,.02)}"
        ".dp-step.ok{border-color:rgba(52,211,153,.35)}.dp-step.bad{border-color:rgba(248,113,113,.45)}"
        ".dp-step-icon{font-size:1.05rem;line-height:1.3}.dp-step-head{font-weight:600;font-size:.9rem}"
        ".dp-step-detail{color:#93a1b8;font-size:.8rem;margin-top:2px}"
        "</style>",
        unsafe_allow_html=True,
    )


def _agent_tools(trace: list[dict[str, Any]], agent: str) -> list[dict[str, Any]]:
    return [t for t in trace if t.get("agent") == agent]


def render_run_explainer(meta: dict[str, Any] | None) -> None:
    """Post-run 'How this answer was built' panel. Reads only summary fields the backend sends."""
    if not meta:
        return
    plan = list(meta.get("plan") or [])
    trace = list(meta.get("tool_trace") or [])
    timings = meta.get("timings_ms") or {}
    usage = meta.get("usage") or {}
    source = meta.get("route_source", "")

    with st.expander("🧠 How this answer was built", expanded=False):
        st.caption(ROUTE_SOURCE_TEXT.get(source, "Routing decided how to answer this question."))
        if not plan or plan == ["none"]:
            st.markdown("**Direct answer.** No repository specialists were needed for this question.")
        else:
            st.markdown("**Specialists that worked on it, in order:**")
            for i, agent in enumerate(plan, 1):
                tools = _agent_tools(trace, agent)
                ok = sum(1 for t in tools if t.get("ok"))
                st.markdown(
                    f"**{i}. {agent_title(agent)}**: {AGENT_PURPOSE.get(agent, '')}  \n"
                    f"<span class='dp-step-detail'>{len(tools)} tool call(s), {ok} succeeded</span>",
                    unsafe_allow_html=True,
                )
                for t in tools:
                    icon = "✅" if t.get("ok") else "❌"
                    name = html.escape(str(t.get("tool")))
                    st.markdown(
                        f"&nbsp;&nbsp;&nbsp;{icon} `{name}` · {int(t.get('ms') or 0)} ms  \n"
                        f"&nbsp;&nbsp;&nbsp;<span class='dp-step-detail'>{html.escape(purpose_of_tool(str(t.get('tool'))))}</span>",
                        unsafe_allow_html=True,
                    )
        cols = st.columns(4)
        total_ms = timings.get("total")
        cols[0].metric("Total time", f"{total_ms / 1000:.1f}s" if total_ms else "—")
        cols[1].metric("Tokens", fmt_tokens(usage.get("total_tokens", 0)) if usage else "—")
        cols[2].metric("LLM calls", usage.get("calls", 0) if usage else "—")
        cols[3].metric("Tool calls", len(trace))
        models = meta.get("models") or []
        if models:
            st.caption("Models used: " + ", ".join(models))
        for err in meta.get("errors") or []:
            st.warning(str(err)[:300])

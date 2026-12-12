"""Shared streaming renderer used by Chat, Bug Investigation, Code Review and CI/CD pages.

Renders: agent status, tool timeline, retrieved evidence, streamed answer, citations, security findings and
approval prompts. Never shows secrets, hidden reasoning or internal prompts (the backend never sends them).
"""

from __future__ import annotations

import time
from typing import Any

import streamlit as st

from frontend.components.agent_graph import build_dot
from frontend.components.citations import render_citations
from frontend.components.explain import (
    agent_step,
    render_run_explainer,
    render_timeline_css,
    route_step,
    tool_call_step,
    tool_result_step,
)
from frontend.components.run_chips import render_run_chips
from frontend.services.api_client import ApiClient, ApiError


def run_stream(api: ApiClient, body: dict[str, Any], *, container: Any = None) -> dict[str, Any]:
    """Execute one agent run. Returns {text, citations, meta, conversation_id, error, approvals, security}."""
    box = container or st
    out: dict[str, Any] = {
        "text": "",
        "citations": [],
        "meta": {},
        "conversation_id": body.get("conversation_id"),
        "error": "",
        "approvals": [],
        "security": [],
    }
    status = box.status("Starting…", expanded=True)
    render_timeline_css()
    timeline: list[str] = []
    placeholder = box.empty()
    graph_box = status.empty()
    tools_box = status.empty()
    plan: list[str] = []
    titles: dict[str, str] = {}
    states: dict[str, str] = {"supervisor": "active"}
    writing, last_paint = False, 0.0

    last_dot = {"v": ""}

    def draw() -> None:
        # Only hand Streamlit a new graph when the topology or node states actually changed.
        dot = build_dot(plan, states, titles)
        if dot != last_dot["v"]:
            last_dot["v"] = dot
            graph_box.graphviz_chart(dot, width="stretch")

    def activate(name: str) -> None:
        for k, v in states.items():
            if v == "active":
                states[k] = "done"
        states[name] = "active"

    try:
        for ev in api.chat_stream(body):
            d, e = ev.data, ev.event
            if e == "run_start":
                out["conversation_id"] = d.get("conversation_id")
                status.update(label=f"Run {d['run_id'][:8]} · trace {d['trace_id']}")
            elif e == "route":
                src = {
                    "llm": "",
                    "forced": " (workflow)",
                    "heuristic_fallback": " (keyword fallback: router LLM unavailable)",
                    "rule": " ⚡ (fast path, no router call)",
                }.get(d.get("source", ""), "")
                plan[:] = list(d["plan"])
                states["supervisor"] = "done"
                status.update(label=f"Routing → {', '.join(d['plan']) or 'direct answer'}{src}")
                timeline.append(route_step(d))
            elif e == "agent_start" and d["agent"] not in ("supervisor",):
                titles[d["agent"]] = d.get("title", d["agent"])
                activate(d["agent"])
                status.update(label=f"Agent: {d.get('title', d['agent'])}")
                timeline.append(agent_step(d["agent"], d.get("title", "")))
            elif e == "tool_call":
                status.update(label=f"Running {d['tool']}…")
                timeline.append(tool_call_step(d["tool"], d["args"]))
            elif e == "tool_result":
                timeline.append(
                    tool_result_step(
                        d["tool"],
                        bool(d["ok"]),
                        int(d.get("ms") or 0),
                        int(d.get("evidence") or 0),
                        d.get("error") or "",
                    )
                )
            elif e == "retrieval":
                status.update(label=f"Searching code · {len(d['hits'])} matches")
                files = ", ".join(
                    f"<code>{h['path']}</code>" + (f"::{h['symbol']}" if h["symbol"] else "") for h in d["hits"][:4]
                )
                timeline.append(
                    f"<div class='dp-step'><span class='dp-step-icon'>📚</span><div>"
                    f"<div class='dp-step-head'>Found relevant code</div>"
                    f"<div class='dp-step-detail'>{files}</div></div></div>"
                )
            elif e == "error":
                timeline.append(f"⚠️ {d.get('agent', '')}: {d['message']}")
                if d.get("agent") in states:
                    states[d["agent"]] = "failed"
                out["error"] = d["message"]
            elif e == "token":
                # Hot path: one append per token, one markdown repaint at most every 80 ms. Repainting on every
                # token re-parses the whole answer each time (O(n^2)) and makes the stream stutter.
                out["text"] += d["text"]
                if not writing:
                    writing = True
                    status.update(label="Writing answer…")
                if time.monotonic() - last_paint >= 0.08:
                    placeholder.markdown(out["text"] + "▌")
                    last_paint = time.monotonic()
                continue  # no graph/timeline redraw for token events
            elif e == "citations":
                out["citations"] = d["citations"]
            elif e == "security":
                out["security"] = d["findings"]
            elif e == "approval_request":
                out["approvals"].append(d)
            elif e == "done":
                for k, v in states.items():
                    if v == "active":
                        states[k] = "done"
                out["meta"] = d.get("meta", {})
                if not d.get("ok"):
                    out["error"] = out["error"] or "The run did not complete."
            draw()
            tools_box.markdown("\n".join(timeline[-14:]), unsafe_allow_html=True)
        placeholder.markdown(out["text"])
        status.update(
            label="Done" if not out["error"] else "Done with warnings",
            state="complete" if not out["error"] else "error",
            expanded=False,
        )
    except ApiError as e:
        out["error"] = e.user_message()
        status.update(label="Failed", state="error")
        box.error(out["error"])
        return out
    render_citations(out["citations"], scope="live")
    render_run_chips(out["meta"])
    render_run_explainer(out["meta"])
    for f in out["security"]:
        box.warning(f"🛡️ {f}")
    meta = out["meta"]
    if meta:
        with box.expander("Run details (timings, tools, models)"):
            st.json(
                {
                    "plan": meta.get("plan"),
                    "route": meta.get("route_source"),
                    "models": meta.get("models"),
                    "timings_ms": meta.get("timings_ms"),
                    "tool_trace": meta.get("tool_trace"),
                    "errors": meta.get("errors"),
                    "answer_checks": meta.get("answer"),
                    "complexity": meta.get("complexity"),
                    "usage": meta.get("usage"),
                }
            )
    return out


def render_approvals(api: ApiClient, approvals: list[dict[str, Any]], role_ok: bool) -> None:
    for a in approvals:
        with st.container(border=True):
            st.markdown(f"**Approval requested** · `{a['action']}` · id `{a['approval_id'][:8]}`")
            st.caption(a.get("message", ""))
            if role_ok:
                c1, c2 = st.columns(2)
                if c1.button("Approve", key=f"ap_{a['approval_id']}"):
                    try:
                        api.approve(a["approval_id"])
                        st.success("Approved. You can execute it from Settings → Approvals.")
                    except ApiError as e:
                        st.error(e.user_message())
                if c2.button("Reject", key=f"rj_{a['approval_id']}"):
                    try:
                        api.reject(a["approval_id"])
                        st.info("Rejected.")
                    except ApiError as e:
                        st.error(e.user_message())

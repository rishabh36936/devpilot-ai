from __future__ import annotations

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitPageNotFoundError

from frontend.components.layout import bootstrap
from frontend.components.overview_helpers import (
    PAGE_SHORTCUTS,
    QUICK_ACTIONS,
    ci_success_rate,
    health_pills,
    index_state,
    parse_repo_ref,
)
from frontend.services.api_client import ApiError
from frontend.styles.theme import fmt_tokens, hero, icon_svg, kpi_row


def _quick_start(sess) -> None:
    st.subheader("Quick start")
    with st.form("quick_start", border=False):
        url = st.text_input("GitHub repository URL", placeholder="https://github.com/owner/name", key="qs_url")
        c1, c2 = st.columns([3, 2])
        action = c1.selectbox("Action", list(QUICK_ACTIONS), format_func=lambda k: QUICK_ACTIONS[k][0], key="qs_action")
        go = c2.form_submit_button("Go", type="primary", width="stretch")
    if not go:
        return
    repo = parse_repo_ref(url)
    if not repo:
        st.warning("Enter a GitHub URL or owner/name.")
        return
    try:
        known = {r["full_name"] for r in sess.api.list_repos()}
        if repo not in known:
            repo = sess.api.connect_repo(repo)["full_name"]
    except ApiError as e:
        st.error(e.user_message())
        return
    # Same mechanism the other pages use: repo_picker reads st.session_state["repo"]; branch falls back to default.
    st.session_state["repo"] = repo
    st.session_state.pop("branch", None)
    st.session_state.pop("branch_for", None)
    st.switch_page(QUICK_ACTIONS[action][1])


def _recent_repos(ov: dict) -> None:
    st.subheader("Recent repositories")
    repos = ov["repos"]
    if not repos:
        st.info("No repositories connected yet. Use the quick start above or open **Repository Explorer**.")
        return
    df = pd.DataFrame(repos)[["full_name", "language", "default_branch"]]
    st.dataframe(df, width="stretch", hide_index=True)


def _recent_activity(ov: dict) -> None:
    st.subheader("Recent activity")
    if ov["recent_runs"]:
        st.caption("Agent investigations")
        st.dataframe(
            pd.DataFrame(ov["recent_runs"])[["at", "repo", "task", "status", "duration_ms"]],
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption("No agent investigations yet.")
    if ov["recent_failures"]:
        st.caption("CI failures analysed")
        st.dataframe(pd.DataFrame(ov["recent_failures"]), width="stretch", hide_index=True)
    else:
        st.caption("No analysed CI failures yet. Use **CI/CD Intelligence**.")


def _repo_health(sess, ov: dict) -> None:
    st.subheader("Repository health")
    if not ov["repos"]:
        st.caption("Connect a repository to see its health.")
        return
    names = [r["full_name"] for r in ov["repos"]]
    repo = st.selectbox("Repository", names, key="health_repo")
    default = next(r["default_branch"] for r in ov["repos"] if r["full_name"] == repo)
    c1, c2, c3, c4 = st.columns(4)
    try:
        with st.spinner("Loading index status..."):
            stt = sess.api.index_status(repo, default)
        label, kind = index_state(stt)
        c1.markdown(f"**Index**<br><span class='dp-pill {kind}'>{label}</span>", unsafe_allow_html=True)
        last = stt.get("last_run")
        c2.markdown(f"**Last scan**<br>{last['created_at'][:16].replace('T', ' ') if last else 'never'}")
        c3.markdown(f"**Indexed**<br>{stt['files']:,} files · {stt['chunks']:,} chunks")
    except ApiError as e:
        c1.error(e.user_message())
    try:
        with st.spinner("Loading CI runs..."):
            runs = sess.api.ci_runs(repo, "", "", 30)
        ok, completed, rate = ci_success_rate(runs)
        value = "no completed runs" if rate is None else f"{rate:.0%}"
        c4.markdown(f"**CI success**<br>{value} ({ok}/{completed})")
    except ApiError as e:
        c4.warning(f"CI: {e.user_message()}")
    st.caption(
        "Open findings by severity: not available. The backend has no per-repo findings endpoint; "
        "security findings only appear inside chat answers."
    )


def _backend_health(sess) -> None:
    st.subheader("Backend, LLM and database health")
    try:
        with st.spinner("Checking /health..."):
            health = sess.api.health()
    except ApiError as e:
        st.error(f"Health check failed: {e.user_message()}")
        return
    pills = health_pills(health)
    if not pills:
        st.caption("Health endpoint returned no checks.")
        return
    st.markdown(" ".join(f"<span class='dp-pill {k}'>{n}: {v}</span>" for n, v, k in pills), unsafe_allow_html=True)


def _shortcuts() -> None:
    st.subheader("Shortcuts")
    cols = st.columns(4)
    for i, (label, path) in enumerate(PAGE_SHORTCUTS):
        try:
            cols[i % 4].page_link(path, label=label, width="stretch")
        except StreamlitPageNotFoundError:
            # Only raised when this page runs outside st.navigation (for example a standalone test run).
            cols[i % 4].caption(label)


def render() -> None:
    sess = bootstrap("Overview", subtitle="Your engineering copilot at a glance.")
    hero(
        "Ship faster with an AI that reads your code",
        "Ask questions, investigate bugs, review PRs and diagnose CI failures. Every answer cites the exact files it used.",
        eyebrow="DevPilot AI",
    )
    _quick_start(sess)
    try:
        with st.spinner("Loading overview..."):
            ov = sess.api.overview()
    except ApiError as e:
        st.error(f"Could not load the overview: {e.user_message()}")
        ov = None
    mcp: dict = {}
    try:
        mcp = sess.api.mcp_health()
    except ApiError as e:
        st.caption(f"MCP health unavailable: {e.user_message()}")
    if ov is not None:
        u = ov["llm_usage"]
        kpi_row(
            [
                {
                    "label": "Connected repos",
                    "value": str(len(ov["repos"])),
                    "icon": icon_svg("folder"),
                    "sub": "ready to query",
                },
                {
                    "label": "Indexed files",
                    "value": f"{ov['indexed_files']:,}",
                    "icon": icon_svg("files"),
                    "sub": f"{ov['indexed_chunks']:,} chunks",
                },
                {
                    "label": "Vector points",
                    "value": f"{ov['vector'].get('points', 0):,}"
                    if isinstance(ov["vector"].get("points"), int)
                    else "n/a",
                    "icon": icon_svg("database"),
                    "sub": "semantic index",
                },
                {
                    "label": "LLM tokens",
                    "value": fmt_tokens(u["prompt_tokens"] + u["completion_tokens"]),
                    "icon": icon_svg("hash"),
                    "accent": "1",
                    "sub": f"{u['calls']} calls · {u['avg_latency_ms'] / 1000:.1f}s avg",
                },
                {
                    "label": "MCP server",
                    "value": str(mcp.get("status", "unknown")).upper(),
                    "icon": icon_svg("tool"),
                    "sub": "tool gateway",
                    "trend": "up" if mcp.get("status") == "ok" else "down",
                },
            ]
        )
        _recent_repos(ov)
        _recent_activity(ov)
        _repo_health(sess, ov)
    _backend_health(sess)
    _shortcuts()


render()

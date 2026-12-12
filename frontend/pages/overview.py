from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components import charts
from frontend.components.layout import bootstrap
from frontend.services.api_client import ApiError
from frontend.styles.theme import fmt_tokens, hero, icon_svg, kpi_row, section


def _pill(k: str, v: str) -> str:
    kind = "ok" if v in ("ok", "configured") else ("warn" if v == "missing" else "bad")
    return f"<span class='dp-pill {kind}'>{k}: {v}</span>"


def render() -> None:
    sess = bootstrap("Overview", subtitle="Your engineering copilot at a glance.")
    try:
        health = sess.api.health()
        ov = sess.api.overview()
        mcp = sess.api.mcp_health()
    except ApiError as e:
        st.error(e.user_message())
        return
    u = ov["llm_usage"]
    hero(
        "Ship faster with an AI that reads your code",
        "Ask questions, investigate bugs, review PRs and diagnose CI failures — every answer cites the exact files it used.",
        eyebrow="DevPilot AI",
    )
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
                "value": f"{ov['vector'].get('points', 0):,}" if isinstance(ov["vector"].get("points"), int) else "n/a",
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
                "value": mcp.get("status", "unknown").upper(),
                "icon": icon_svg("tool"),
                "sub": "tool gateway",
                "trend": "up" if mcp.get("status") == "ok" else "down",
            },
        ]
    )
    st.markdown(
        " ".join(_pill(k, v) for k, v in {**health["checks"], "mcp": mcp.get("status", "unknown")}.items()),
        unsafe_allow_html=True,
    )
    if not ov["repos"]:
        st.info("Nothing indexed yet. Open **Repository Explorer** to connect a GitHub repository and index it.")
    left, right = st.columns(2)
    with left:
        if ov["tool_stats"]:
            st.plotly_chart(charts.tool_success_chart(ov["tool_stats"]), width="stretch")
        else:
            st.caption("No MCP tool calls yet.")
    with right:
        if ov["agent_stats"]:
            st.plotly_chart(charts.agent_usage_chart(ov["agent_stats"]), width="stretch")
        else:
            st.caption("No agent runs yet.")
    section("Recent investigations")
    if ov["recent_runs"]:
        st.dataframe(
            pd.DataFrame(ov["recent_runs"])[["at", "repo", "task", "status", "agents", "duration_ms"]],
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption("None yet.")
    section("Recent pipeline failures")
    if ov["recent_failures"]:
        st.dataframe(pd.DataFrame(ov["recent_failures"]), width="stretch", hide_index=True)
    else:
        st.caption("No analysed pipeline failures yet. Use **CI/CD Intelligence**.")


render()

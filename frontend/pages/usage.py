from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components import charts
from frontend.components.layout import bootstrap
from frontend.services.api_client import ApiError
from frontend.styles.theme import fmt_tokens, icon_svg, kpi_row, section


def _render(data: dict, *, workspace: bool) -> None:
    t = data["total"]
    fast = data["by_tier"].get("fast", {"total_tokens": 0, "calls": 0})
    std = data["by_tier"].get("standard", {"total_tokens": 0, "calls": 0})
    budget = data["budget"]
    kpi_row(
        [
            {
                "label": "Total tokens",
                "value": fmt_tokens(t["total_tokens"]),
                "icon": icon_svg("hash"),
                "accent": "1",
                "sub": f"{fmt_tokens(t['prompt_tokens'])} in · {fmt_tokens(t['completion_tokens'])} out",
            },
            {
                "label": "LLM calls",
                "value": f"{t['calls']:,}",
                "icon": icon_svg("phone"),
                "sub": f"{data['success_rate'] * 100:.1f}% succeeded · {data['retries']} retries",
            },
            {
                "label": "Fast-tier share",
                "value": f"{data['fast_share'] * 100:.0f}%",
                "icon": icon_svg("zap"),
                "sub": f"{fmt_tokens(fast['total_tokens'])} tokens on the fast model",
                "trend": "up" if fast["total_tokens"] else "",
            },
            {
                "label": "Avg latency",
                "value": f"{data['avg_latency_ms'] / 1000:.1f}s",
                "icon": icon_svg("clock"),
                "sub": "per LLM call",
            },
            {
                "label": "Est. cost",
                "value": f"${data['actual_cost_usd']:.4f}",
                "icon": icon_svg("dollar"),
                "sub": f"vs ${data['reference_cost_usd']:.2f} on a flagship model",
                "trend": "up",
            },
        ]
    )
    if budget["daily_tokens"]:
        used = budget["used_today"]
        pct = min(used / budget["daily_tokens"], 1.0)
        st.progress(
            pct,
            text=f"Daily token budget: {fmt_tokens(used)} / {fmt_tokens(budget['daily_tokens'])} ({pct * 100:.0f}%)",
        )
        if pct >= 0.9:
            st.warning("You are close to today's token budget.")
    if not t["calls"]:
        st.info("No LLM usage in this window yet. Ask a question in **AI Engineering Chat** and come back.")
        return
    a, b = st.columns([3, 2])
    with a:
        st.plotly_chart(charts.usage_by_day_chart(data["by_day"]), width="stretch", key="usage_day")
    with b:
        st.plotly_chart(charts.usage_tier_donut(data["by_tier"]), width="stretch", key="usage_tier")
    c, d = st.columns(2)
    with c:
        st.plotly_chart(charts.usage_model_bar(data["by_model"]), width="stretch", key="usage_model")
    with d:
        st.plotly_chart(charts.usage_purpose_bar(data["by_purpose"]), width="stretch", key="usage_purpose")
    section("Model routing")
    m = data["models"]
    st.markdown(
        f"<div class='dp-card'><b>⚡ Fast tier</b> · <code>{m['fast']}</code> (reasoning off) handles routing, query "
        f"rewriting, greetings and short lookups — <b>{fast['calls']}</b> calls, <b>{fmt_tokens(fast['total_tokens'])}</b> tokens.<br>"
        f"<b>🧠 Standard tier</b> · <code>{m['standard']}</code> handles multi-step agent work and deep answers — "
        f"<b>{std['calls']}</b> calls, <b>{fmt_tokens(std['total_tokens'])}</b> tokens.</div>",
        unsafe_allow_html=True,
    )
    section("Breakdown by model")
    df = pd.DataFrame(data["by_model"])[
        ["model", "tier", "calls", "prompt_tokens", "completion_tokens", "total_tokens", "failed", "cost_usd"]
    ].sort_values("total_tokens", ascending=False)
    st.dataframe(df, width="stretch", hide_index=True)
    st.caption(
        "Costs are estimates from a static price table (`:free` models cost $0). Tokens are exact provider-reported counts."
    )


def render() -> None:
    sess = bootstrap(
        "Usage & Cost", subtitle="Token utilisation by tier, model and purpose — exact counts from the provider."
    )
    days = st.select_slider("Window", options=[1, 3, 7, 14, 30, 90], value=14, format_func=lambda d: f"{d} days")
    tabs = ["My usage"] + (["Workspace"] if sess.is_at_least("ADMIN") else [])
    for tab, name in zip(st.tabs(tabs), tabs, strict=True):
        with tab:
            try:
                _render(
                    sess.api.usage_summary(days, "all" if name == "Workspace" else "me"), workspace=name == "Workspace"
                )
            except ApiError as e:
                st.error(e.user_message())


render()

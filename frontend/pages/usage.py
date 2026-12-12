"""Usage and cost: real requests, tokens, latency, errors, fallbacks and rate-limit hits from the backend.

Every number comes from recorded LLM calls and indexing jobs. Costs are estimates from a static price table, and
`:free` models are shown as $0. Admins also see the workspace scope with a per-user split.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.layout import bootstrap
from frontend.services.api_client import ApiError
from frontend.styles.theme import fmt_tokens, icon_svg, kpi_row, section


def _kpis(data: dict) -> None:
    t = data["total"]
    kpi_row(
        [
            {
                "label": "Requests",
                "value": f"{t['calls']:,}",
                "icon": icon_svg("phone"),
                "sub": f"{data['errors']} failed",
            },
            {
                "label": "Tokens",
                "value": fmt_tokens(t["total_tokens"]),
                "icon": icon_svg("hash"),
                "accent": "1",
                "sub": f"{fmt_tokens(t['prompt_tokens'])} in, {fmt_tokens(t['completion_tokens'])} out",
            },
            {
                "label": "Latency",
                "value": f"{data['latency_ms']['avg'] / 1000:.2f}s",
                "icon": icon_svg("clock"),
                "sub": f"p95 {data['latency_ms']['p95'] / 1000:.2f}s" if t["calls"] else "no calls in window",
            },
            {
                "label": "Fallbacks",
                "value": f"{data['fallbacks']:,}",
                "icon": icon_svg("zap"),
                "sub": "answered by a non-primary model",
            },
            {
                "label": "Rate-limit hits",
                "value": f"{data['rate_limit_hits']:,}",
                "icon": icon_svg("clock"),
                "sub": "HTTP 429 from the provider",
            },
            {
                "label": "Est. cost",
                "value": f"${t['cost_usd']:.4f}",
                "icon": icon_svg("dollar"),
                "sub": "static price table; free models are $0",
            },
        ]
    )


def _free_tier(data: dict) -> None:
    ft = data["free_tier"]
    if ft["daily_token_budget"] is None:
        st.info("No daily token budget is configured, so free-tier headroom is not tracked.")
        return
    share = ft["share_used"] or 0.0
    st.progress(
        min(share, 1.0),
        text=f"Today: {fmt_tokens(ft['used_today'])} of {fmt_tokens(ft['daily_token_budget'])} tokens ({share * 100:.0f}%)",
    )
    if ft["near_limit"]:
        st.warning("Usage today is at or above 80% of the free-tier daily token budget. Requests may start failing.")


def _breakdown(data: dict) -> None:
    section("By model", "Free models cost $0. Paid models show a cost estimate from the static price table.")
    models = pd.DataFrame(data["by_model"])
    if models.empty:
        st.info("No model calls in this window.")
    else:
        cols = ["model", "vendor", "free", "calls", "total_tokens", "failed", "cost_usd"]
        st.dataframe(models[cols], hide_index=True, width="stretch")
    section("By provider")
    providers = pd.DataFrame(data["by_provider"])
    if providers.empty:
        st.info("No provider calls in this window.")
    else:
        st.dataframe(providers[["provider", "calls", "total_tokens", "failed"]], hide_index=True, width="stretch")
    section("By day")
    days = pd.DataFrame(data["by_day"])
    if days.empty:
        st.info("No calls on any day in this window.")
    else:
        st.bar_chart(days.set_index("day")["total_tokens"])


def _jobs(data: dict) -> None:
    section("Indexing jobs", "Repository index runs and document indexing, by status.")
    jobs = data["indexing_jobs"]
    if not jobs["repo_runs"] and not jobs["documents"]:
        st.info("No indexing jobs recorded.")
        return
    st.write("Repository runs: " + (", ".join(f"{k} {v}" for k, v in jobs["repo_runs"].items()) or "none"))
    st.write("Documents: " + (", ".join(f"{k} {v}" for k, v in jobs["documents"].items()) or "none"))


def _workspace_users(data: dict) -> None:
    section("Per user", "Workspace scope only. Users are ranked by tokens in this window.")
    users = pd.DataFrame(data["by_user"])
    if users.empty:
        st.info("No per-user usage in this window.")
        return
    shown = users.assign(email=users["email"].replace("", "(no email on record)"))
    st.dataframe(shown[["email", "calls", "total_tokens", "failed", "cost_usd"]], hide_index=True, width="stretch")


def _render(data: dict, *, workspace: bool) -> None:
    _kpis(data)
    if data["rate_limit_hits"]:
        st.warning(f"The provider rate-limited {data['rate_limit_hits']} request(s) in this window.")
    _free_tier(data)
    if data["total"]["calls"] == 0:
        st.info("No LLM usage in this window yet. Ask a question in AI Engineering Chat and come back.")
    _breakdown(data)
    _jobs(data)
    if workspace:
        _workspace_users(data)
    st.caption(
        "Tokens and latency are recorded per call. Cost is an estimate. 'Rate-limit hits' counts HTTP 429 responses "
        "that reached the model chain; 429s retried inside a single model are not counted."
    )


def render() -> None:
    sess = bootstrap(
        "Usage & Cost", subtitle="Requests, tokens, latency, fallbacks and rate limits from recorded calls."
    )
    days = st.select_slider("Window", options=[1, 3, 7, 14, 30, 90], value=14, format_func=lambda d: f"{d} days")
    tabs = ["My usage"] + (["Workspace"] if sess.is_at_least("ADMIN") else [])
    for tab, name in zip(st.tabs(tabs), tabs, strict=True):
        with tab:
            try:
                data = sess.api.usage_dashboard(days, "all" if name == "Workspace" else "me")
            except ApiError as e:
                st.error(e.user_message())
                continue
            _render(data, workspace=name == "Workspace")


render()

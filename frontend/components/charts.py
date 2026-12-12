from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

PALETTE = ["#fbbf24", "#fb7185", "#f472b6", "#2dd4bf", "#c026d3", "#38bdf8", "#a3e635"]


def _layout(fig: go.Figure, title: str, h: int = 280) -> go.Figure:
    fig.update_layout(
        title=title,
        height=h,
        margin=dict(l=10, r=10, t=40, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#e5e9f0"),
        legend=dict(orientation="h", y=-0.2),
    )
    fig.update_xaxes(gridcolor="#1f2a3d")
    fig.update_yaxes(gridcolor="#1f2a3d")
    return fig


def tool_success_chart(stats: list[dict[str, Any]]) -> go.Figure:
    names = [s["tool"] for s in stats]
    fig = go.Figure(
        [
            go.Bar(name="calls", x=names, y=[s["calls"] for s in stats], marker_color=PALETTE[1]),
            go.Bar(name="succeeded", x=names, y=[s["success"] for s in stats], marker_color=PALETTE[0]),
        ]
    )
    fig.update_layout(barmode="group")
    return _layout(fig, "MCP tool calls")


def agent_usage_chart(stats: list[dict[str, Any]]) -> go.Figure:
    fig = go.Figure(
        go.Pie(
            labels=[s["agent"] for s in stats],
            values=[s["tool_calls"] for s in stats],
            hole=0.55,
            marker=dict(colors=PALETTE),
        )
    )
    return _layout(fig, "Tool calls by agent")


def token_chart(prompt: int, completion: int) -> go.Figure:
    fig = go.Figure(go.Bar(x=["prompt", "completion"], y=[prompt, completion], marker_color=[PALETTE[1], PALETTE[0]]))
    return _layout(fig, "OpenRouter tokens (your usage)", 240)


OUTCOME_COLORS = {
    "success": "#34d399",
    "failure": "#f87171",
    "skipped": "#94a3b8",
    "cancelled": "#fbbf24",
    "other": "#60a5fa",
}
OUTCOME_ORDER = ["success", "failure", "cancelled", "skipped", "other"]


def outcome_bucket(r: dict[str, Any]) -> str:
    """Collapse GitHub conclusions into the five buckets the page and chart both use."""
    c = str(r.get("conclusion") or "").lower()
    if c in ("failure", "timed_out", "startup_failure"):
        return "failure"
    if c in OUTCOME_COLORS:
        return c
    return "other"  # in_progress, queued, neutral, action_required, unknown


def run_outcomes_chart(runs: list[dict[str, Any]]) -> go.Figure:
    """Stacked bars: one bar per day, segments are run outcomes. Runs without a timestamp are left out."""
    dated = [r for r in runs if r.get("created_at")]
    days = sorted({str(r["created_at"])[:10] for r in dated})
    fig = go.Figure()
    for bucket in OUTCOME_ORDER:
        counts = [
            sum(1 for r in dated if str(r["created_at"])[:10] == d and outcome_bucket(r) == bucket) for d in days
        ]
        if not any(counts):
            continue
        fig.add_trace(
            go.Bar(
                name=bucket,
                x=days,
                y=counts,
                marker_color=OUTCOME_COLORS[bucket],
                hovertemplate=f"{bucket}: %{{y}}<extra>%{{x}}</extra>",
            )
        )
    fig.update_layout(barmode="stack", bargap=0.35)
    _layout(fig, "Runs per day by outcome", 260)
    fig.update_layout(
        title=dict(text="Runs per day by outcome", font=dict(color="#f1f5f9", size=15), x=0, xanchor="left"),
        legend=dict(orientation="h", x=1, xanchor="right", y=1.0, yanchor="bottom", font=dict(color="#e2e8f0", size=13)),
        margin=dict(l=10, r=10, t=52, b=10),
    )
    fig.update_xaxes(
        type="category",  # one slot per day; a date axis draws hairline bars when days are sparse
        tickfont=dict(color="#e2e8f0", size=12),
        linecolor="#475569",
        gridcolor="rgba(0,0,0,0)",
    )
    fig.update_yaxes(tickfont=dict(color="#e2e8f0", size=12), dtick=1, gridcolor="#334155", title=None)
    return fig


TIER_COLORS = {"fast": "#fbbf24", "standard": "#fb7185"}


def usage_by_day_chart(by_day: list[dict[str, Any]], tier_by_day: list[dict[str, Any]] | None = None) -> go.Figure:
    days = [d["day"] for d in by_day]
    fig = go.Figure(
        [
            go.Bar(name="prompt", x=days, y=[d["prompt_tokens"] for d in by_day], marker_color=PALETTE[1]),
            go.Bar(name="completion", x=days, y=[d["completion_tokens"] for d in by_day], marker_color=PALETTE[0]),
        ]
    )
    fig.update_layout(barmode="stack", hovermode="x unified")
    return _layout(fig, "Tokens per day", 300)


def usage_tier_donut(by_tier: dict[str, dict[str, Any]]) -> go.Figure:
    labels = list(by_tier) or ["none"]
    fig = go.Figure(
        go.Pie(
            labels=[name.title() for name in labels],
            values=[by_tier[k]["total_tokens"] for k in by_tier] or [1],
            hole=0.62,
            marker=dict(colors=[TIER_COLORS.get(k, "#64748b") for k in labels]),
            textinfo="percent",
            sort=False,
        )
    )
    return _layout(fig, "Tokens by tier", 300)


def usage_model_bar(by_model: list[dict[str, Any]]) -> go.Figure:
    rows = sorted(by_model, key=lambda r: r["total_tokens"])
    fig = go.Figure(
        go.Bar(
            x=[r["total_tokens"] for r in rows],
            y=[r["model"].split("/")[-1].replace(":free", "")[:34] for r in rows],
            orientation="h",
            marker_color=[TIER_COLORS.get(r["tier"], "#64748b") for r in rows],
            hovertemplate="%{y}: %{x:,} tokens<extra></extra>",
        )
    )
    return _layout(fig, "Tokens by model", 300)


def usage_purpose_bar(by_purpose: list[dict[str, Any]]) -> go.Figure:
    rows = sorted(by_purpose, key=lambda r: r["total_tokens"], reverse=True)
    fig = go.Figure(
        go.Bar(
            x=[r["purpose"] for r in rows],
            y=[r["total_tokens"] for r in rows],
            marker_color=PALETTE[2],
            hovertemplate="%{x}: %{y:,} tokens<extra></extra>",
        )
    )
    return _layout(fig, "Where tokens go (by purpose)", 300)

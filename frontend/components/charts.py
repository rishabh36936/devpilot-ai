from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

PALETTE = ["#5eead4", "#818cf8", "#f472b6", "#fbbf24", "#38bdf8", "#a3e635", "#fb7185"]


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


def run_outcomes_chart(runs: list[dict[str, Any]]) -> go.Figure:
    colors = {
        "success": "#34d399",
        "failure": "#f87171",
        "cancelled": "#9ca3af",
        "in_progress": "#fbbf24",
        "skipped": "#6b7280",
    }
    xs = [r["created_at"] for r in runs]
    fig = go.Figure(
        go.Scatter(
            x=xs,
            y=[r["name"][:28] for r in runs],
            mode="markers",
            marker=dict(size=12, color=[colors.get(r["conclusion"] or r["status"], "#818cf8") for r in runs]),
            text=[f"#{r['run_number']} {r['conclusion'] or r['status']} {r['branch']}" for r in runs],
            hoverinfo="text+x",
        )
    )
    return _layout(fig, "Workflow run outcomes", 300)


TIER_COLORS = {"fast": "#5eead4", "standard": "#818cf8"}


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

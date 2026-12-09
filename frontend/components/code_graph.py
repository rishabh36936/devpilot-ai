"""Interactive dependency graph (plotly + numpy force layout; no extra dependencies)."""

from __future__ import annotations

from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from frontend.components.charts import PALETTE
from frontend.services.api_client import ApiError


def _layout(ids: list[str], edges: list[tuple[int, int, float]], iters: int = 220) -> np.ndarray:
    """Fruchterman-Reingold, deterministic seed."""
    n = len(ids)
    rng = np.random.default_rng(7)
    pos = rng.random((n, 2)) * 2 - 1
    if n < 2:
        return pos
    k = 1.0 / np.sqrt(n)
    t = 0.1
    for _ in range(iters):
        d = pos[:, None, :] - pos[None, :, :]
        dist = np.maximum(np.linalg.norm(d, axis=2), 1e-3)
        disp = ((d / dist[..., None]) * (k * k / dist)[..., None]).sum(axis=1)
        for a, b, w in edges:
            v = pos[a] - pos[b]
            dd = max(float(np.linalg.norm(v)), 1e-3)
            f = (v / dd) * (dd * dd / k) * min(w, 3) * 0.5
            disp[a] -= f
            disp[b] += f
        disp -= pos * 0.5 * k  # gentle gravity keeps disconnected pieces on screen
        length = np.maximum(np.linalg.norm(disp, axis=1), 1e-3)
        pos += (disp / length[:, None]) * np.minimum(length, t)[:, None]
        t = max(t * 0.97, 0.002)
    return pos


def graph_figure(g: dict[str, Any], height: int = 620) -> go.Figure:
    nodes, links = g["nodes"], g["edges"]
    ids = [n["id"] for n in nodes]
    idx = {i: k for k, i in enumerate(ids)}
    pairs = [(idx[e["source"]], idx[e["target"]], float(e["weight"])) for e in links]
    pos = _layout(ids, pairs)
    groups = sorted({n["group"] for n in nodes})
    color = {grp: PALETTE[i % len(PALETTE)] for i, grp in enumerate(groups)}

    ex: list[float | None] = []
    ey: list[float | None] = []
    for a, b, _ in pairs:
        ex += [pos[a][0], pos[b][0], None]
        ey += [pos[a][1], pos[b][1], None]
    fig = go.Figure(
        go.Scatter(
            x=ex,
            y=ey,
            mode="lines",
            line=dict(width=0.8, color="rgba(148,163,184,0.35)"),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    is_pkg = g["level"] == "package"
    for grp in groups:
        sel = [k for k, n in enumerate(nodes) if n["group"] == grp]
        size = [
            10 + min(34, 4 * (nodes[k]["weight"] if is_pkg else nodes[k]["in"] + 0.5 * nodes[k]["out"]) ** 0.7)
            for k in sel
        ]
        hover = [
            (
                f"<b>{nodes[k]['id']}</b><br>{nodes[k]['files']} files · {nodes[k]['weight']} cross-package imports"
                if is_pkg
                else f"<b>{nodes[k]['id']}</b><br>imported by {nodes[k]['in']} · imports {nodes[k]['out']} · {nodes[k]['symbols']} symbols"
            )
            for k in sel
        ]
        fig.add_trace(
            go.Scatter(
                x=[pos[k][0] for k in sel],
                y=[pos[k][1] for k in sel],
                mode="markers+text" if len(nodes) <= 60 else "markers",
                text=[nodes[k]["label"] for k in sel],
                textposition="top center",
                textfont=dict(size=10, color="#cbd5e1"),
                marker=dict(size=size, color=color[grp], line=dict(width=1, color="#0b1220")),
                name=grp,
                hovertext=hover,
                hoverinfo="text",
            )
        )
    fig.update_layout(
        height=height,
        margin=dict(l=0, r=0, t=10, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        legend=dict(font=dict(color="#e5e9f0", size=10)),
        hoverlabel=dict(font_size=12),
    )
    return fig


@st.cache_data(show_spinner="Building dependency graph…", ttl=120)
def _fetch(_api, repo: str, branch: str, level: str, max_nodes: int, tests: bool, token_key: str) -> dict[str, Any]:
    return _api.graph(repo, branch, level=level, max_nodes=max_nodes, include_tests=tests)


@st.cache_data(show_spinner=False, ttl=300)
def _cached_figure(g: dict[str, Any], height: int) -> go.Figure:
    return graph_figure(g, height)


def render_graph(sess, repo: str, branch: str, *, key: str = "g", height: int = 620, controls: bool = True) -> None:
    level, max_nodes, tests = "package", 80, True
    if controls:
        c1, c2, c3 = st.columns([2, 2, 1])
        level = {"Packages": "package", "Files": "file"}[
            c1.radio("View", ["Packages", "Files"], horizontal=True, key=f"{key}_lvl")
        ]
        max_nodes = c2.slider("Max nodes", 20, 300, 80 if level == "package" else 120, 10, key=f"{key}_max")
        tests = c3.checkbox("Tests", value=True, key=f"{key}_tests")
    try:
        g = _fetch(sess.api, repo, branch, level, max_nodes, tests, st.session_state.get("dev_token", "") or "oidc")
    except ApiError as e:
        st.error(e.user_message())
        return
    s = g["stats"]
    if not g["nodes"]:
        st.info(
            f"No internal dependencies found among {s['files']} indexed files "
            "(either the repo isn't indexed yet, or its language isn't supported for import resolution)."
        )
        return
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Files", s["files"])
    m2.metric("Internal links", s["edges"])
    m3.metric("Isolated files", s["orphans"])
    m4.metric("Languages", ", ".join(list(s["languages"])[:3]))
    st.plotly_chart(_cached_figure(g, height), use_container_width=True, key=f"{key}_fig")
    if g.get("truncated"):
        st.caption(f"Showing the {len(g['nodes'])} most connected nodes. Raise *Max nodes* to see more.")
    a, b = st.columns(2)
    with a:
        st.markdown("**Most depended-on files**")
        for h in s["top_imported"][:7]:
            st.caption(f"`{h['path']}` ← {h['in']}")
    with b:
        st.markdown("**Top external dependencies**")
        for dep in s["external"][:7]:
            st.caption(f"`{dep['name']}` × {dep['count']}")

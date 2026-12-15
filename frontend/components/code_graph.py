"""Interactive dependency graph: deterministic clustered layout on plotly (no extra dependencies)."""

from __future__ import annotations

import colorsys
import html
import json
from collections import Counter, defaultdict
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from frontend.components.charts import PALETTE
from frontend.components.citations import lang_of
from frontend.services.api_client import ApiError

# Same values as the --dp-* CSS variables in frontend/styles/theme.py (plotly cannot read CSS variables).
TEXT = "#e6eaf2"
MUTED = "#93a1b8"
AMBER = "#fbbf24"
PANEL = "#0f1624"
BORDER = "#334155"
LABEL_TOP = 25  # only the most connected nodes carry a permanent label; the rest show on hover
PLOT_CONFIG = {"scrollZoom": True, "displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]}


GOLDEN = np.pi * (3 - np.sqrt(5))


def _clustered_layout(groups: list[str], deg: Mapping[int, float], connected: set[int]) -> np.ndarray:
    """Deterministic layout: one cluster per top-level package, clusters on a circle (largest first).

    Connected nodes sit on a golden-angle spiral inside their cluster (highest degree nearest the centre); isolated
    nodes form an outer ring of the same cluster. No iteration, so the cost is O(n log n)."""
    n = len(groups)
    pos = np.zeros((n, 2))
    if n < 2:
        return pos
    members: dict[str, list[int]] = {}
    for k, grp in enumerate(groups):
        members.setdefault(grp, []).append(k)
    order = sorted(members, key=lambda g: (-len(members[g]), g))
    G = len(order)
    big = 0.0 if G == 1 else 0.55 + 0.12 * np.sqrt(G) * (1 + 0.04 * np.sqrt(n))  # ring radius for cluster centres
    for c, grp in enumerate(order):
        ang = 2 * np.pi * c / G - np.pi / 2
        cx, cy = (big * np.cos(ang), big * np.sin(ang)) if G > 1 else (0.0, 0.0)
        ks = members[grp]
        conn = sorted((k for k in ks if k in connected), key=lambda k: (-deg[k], k))
        iso = sorted(k for k in ks if k not in connected)
        rc = 0.08 + 0.05 * np.sqrt(len(conn)) if conn else 0.0
        for i, k in enumerate(conn):
            r = rc * np.sqrt((i + 0.5) / len(conn))
            pos[k] = (cx + r * np.cos(i * GOLDEN), cy + r * np.sin(i * GOLDEN))
        if iso:
            ri = rc + 0.14 + 0.02 * np.sqrt(len(iso))
            for j, k in enumerate(iso):
                a = 2 * np.pi * j / len(iso) + 0.5
                pos[k] = (cx + ri * np.cos(a), cy + ri * np.sin(a))
    return pos


def _top_group(node: dict[str, Any]) -> str:
    """Top-level package of a node: the backend group when present, else the first path segment."""
    grp = node.get("group") or ""
    return grp.split("/")[0] if grp else node["id"].split("/")[0]


def _hover(node: dict[str, Any], deg: float, is_pkg: bool) -> str:
    head = f"<b>{node['id']}</b><br>"
    if is_pkg:
        return head + f"{node.get('files', '?')} files, {deg:g} cross-package imports"
    if not deg:
        return head + f"isolated: no internal imports, {node.get('symbols', 0)} symbols"
    return head + f"imported by {node.get('in', 0)}, imports {node.get('out', 0)}, {node.get('symbols', 0)} symbols"


def _package_color(i: int) -> str:
    """Distinct colour per package: the theme palette first, then the same hues at other lightness levels."""
    base = PALETTE[i % len(PALETTE)]
    if i < len(PALETTE):
        return base
    r, g, b = (int(base[j : j + 2], 16) / 255 for j in (1, 3, 5))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    shift = (0.0, 0.14, -0.14, 0.26, -0.26)[(i // len(PALETTE)) % 5]  # lightness steps: 0 is the base colour again
    light = min(0.88, max(0.28, light + shift))
    r, g, b = colorsys.hls_to_rgb(hue, light, sat)
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"


def _edge_trace(pairs, pos, groups, cross: bool) -> go.Scatter:
    xs: list[float | None] = []
    ys: list[float | None] = []
    for a, b, _ in pairs:
        if (groups[a] != groups[b]) != cross:
            continue
        xs += [pos[a][0], pos[b][0], None]
        ys += [pos[a][1], pos[b][1], None]
    if cross:
        line = dict(width=0.7, color="rgba(148,163,184,0.14)")  # cross-package: lighter and thinner
    else:
        line = dict(width=1.1, color="rgba(148,163,184,0.36)")
    return go.Scatter(x=xs, y=ys, mode="lines", line=line, hoverinfo="skip", showlegend=False)


def _axis_range(pos: np.ndarray) -> tuple[list[float], list[float]]:
    """Equal x/y spans around the data with about 8% padding, so nothing is cropped and the aspect stays square."""
    lo, hi = pos.min(axis=0), pos.max(axis=0)
    c = (lo + hi) / 2
    half = max(float((hi - lo).max()) / 2, 0.05) * 1.16
    return [c[0] - half, c[0] + half], [c[1] - half, c[1] + half]


def graph_figure(g: dict[str, Any], height: int = 640, highlight: tuple[str, ...] = ()) -> go.Figure:
    """Themed figure: clustered layout, one legend entry per top-level package, equal axes with padding."""
    nodes, links = g["nodes"], g["edges"]
    idx = {n["id"]: k for k, n in enumerate(nodes)}
    pairs = [
        (idx[e["source"]], idx[e["target"]], float(e.get("weight", 1)))
        for e in links
        if e["source"] in idx and e["target"] in idx
    ]
    deg: defaultdict[int, float] = defaultdict(float)
    for a, b, w in pairs:
        deg[a] += w
        deg[b] += w
    groups = [_top_group(n) for n in nodes]
    pos = _clustered_layout(groups, deg, set(deg))
    is_pkg = g.get("level") == "package"
    hl = set(highlight)
    rank = {k: r for r, k in enumerate(sorted(range(len(nodes)), key=lambda k: -deg[k]))}
    # A cached/legacy graph may contain zero-weight edges. Keep marker scaling defined for that input.
    max_deg = max(0.0, max(deg.values(), default=0.0)) or 1.0
    count = Counter(groups)
    order = sorted(count, key=lambda grp: (-count[grp], grp))
    color = {grp: _package_color(i) for i, grp in enumerate(order)}
    files_in: Counter[str] = Counter()
    for k, grp in enumerate(groups):
        files_in[grp] += int(nodes[k].get("files", 1)) if is_pkg else 1

    fig = go.Figure()
    fig.add_trace(_edge_trace(pairs, pos, groups, cross=False))
    fig.add_trace(_edge_trace(pairs, pos, groups, cross=True))
    for grp in order:
        sel = [k for k, n in enumerate(nodes) if groups[k] == grp]
        size = [10 + 26 * (deg[k] / max_deg) ** 0.5 for k in sel]
        cited = [nodes[k]["id"] in hl for k in sel]
        text = [nodes[k]["label"] if (rank[k] < LABEL_TOP or cited[i]) else "" for i, k in enumerate(sel)]
        fig.add_trace(
            go.Scatter(
                x=[pos[k][0] for k in sel],
                y=[pos[k][1] for k in sel],
                mode="markers+text",
                text=text,
                textposition="top center",
                textfont=dict(size=10, color=TEXT),
                marker=dict(
                    size=size,
                    color=color[grp],
                    opacity=[0.6 if not deg[k] else 0.95 for k in sel],
                    line=dict(width=[3 if c else 0.8 for c in cited], color=[AMBER if c else PANEL for c in cited]),
                ),
                name=f"{grp} ({files_in[grp]} files)",
                legendgroup=grp,
                hovertext=[_hover(nodes[k], deg[k], is_pkg) for k in sel],
                hoverinfo="text",
            )
        )
    xr, yr = _axis_range(pos) if len(nodes) else ([-1, 1], [-1, 1])
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=12, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        dragmode="pan",
        hovermode="closest",
        xaxis=dict(visible=False, range=xr, fixedrange=False),
        yaxis=dict(visible=False, range=yr, scaleanchor="x", scaleratio=1),
        legend=dict(
            orientation="v",
            x=1.01,
            y=1,
            font=dict(color=TEXT, size=11),
            title=dict(text="top-level package", font=dict(color=MUTED, size=11)),
            bgcolor="rgba(0,0,0,0)",
        ),
        hoverlabel=dict(font_size=12, bgcolor=PANEL, font_color=TEXT, bordercolor=BORDER),
        font=dict(color=TEXT),
    )
    return fig


def _with_isolated(g: dict[str, Any], files: list[dict[str, Any]]) -> dict[str, Any]:
    """Ensure isolated files appear as nodes. The backend may already include them (then this is a no-op).

    Only safe when the graph is complete (not truncated): then every indexed file that has an edge is in `nodes`,
    so any indexed file still missing is isolated."""
    if g.get("truncated"):
        return g
    have = {n["id"] for n in g["nodes"]}
    # A complete graph only omits files with no internal edges, so every indexed file absent from it is isolated
    # (including files whose imports are all external). Files the backend already returned are skipped.
    missing = [f for f in files if f["path"] not in have]
    if not missing:
        return g
    nodes = list(g["nodes"])
    if g.get("level") == "package":
        pk: Counter[str] = Counter("/".join(f["path"].split("/")[:-1]) or "(root)" for f in missing)
        for p, n in pk.items():
            if p not in have:
                nodes.append(
                    {
                        "id": p,
                        "label": p.rsplit("/", 1)[-1] or p,
                        "group": "/".join(p.split("/")[:2]),
                        "files": n,
                        "weight": 0,
                    }
                )
    else:
        for f in missing:
            nodes.append(
                {
                    "id": f["path"],
                    "label": f["path"].rsplit("/", 1)[-1],
                    "group": "/".join(f["path"].split("/")[:-1][:2]) or "(root)",
                    "language": f.get("language"),
                    "in": 0,
                    "out": 0,
                    "symbols": len(f.get("symbols") or []),
                }
            )
    return {**g, "nodes": nodes}


@st.cache_data(show_spinner="Building dependency graph...", ttl=120)
def _fetch(_api, repo: str, branch: str, level: str, max_nodes: int, tests: bool, token_key: str) -> dict[str, Any]:
    return _api.graph(repo, branch, level=level, max_nodes=max_nodes, include_tests=tests)


@st.cache_data(show_spinner=False, ttl=300)
def _cached_figure(g: dict[str, Any], height: int, highlight: tuple[str, ...]) -> go.Figure:
    return graph_figure(g, height, highlight)


def cited_nodes(sess, repo: str, level: str) -> tuple[str, ...]:
    """Graph node ids for files the chat cited in `repo` (file ids, or their directories for the package view)."""
    paths = {
        c.get("path", "")
        for m in st.session_state.get("msgs", [])
        for c in (m.get("citations") or [])
        if c.get("repo", repo) == repo and c.get("path")
    }
    if level == "package":
        return tuple(sorted({(p.rsplit("/", 1)[0] if "/" in p else "(root)") for p in paths}))
    return tuple(sorted(paths))


def render_graph(
    sess, repo: str, branch: str, *, key: str = "g", height: int = 640, controls: bool = True, explicit: bool = False
) -> None:
    """Dependency graph for `repo`@`branch`. With `explicit=True` nothing is fetched until the user clicks Generate."""
    level, max_nodes, tests = "package", 80, True
    if explicit and not st.session_state.get(f"{key}_on"):
        st.caption("Build the dependency graph from the index. Nothing is fetched until you generate it.")
        if st.button("Generate graph", type="primary", key=f"{key}_gen"):
            st.session_state[f"{key}_on"] = True
            st.rerun()
        return
    if explicit and st.button("Hide graph", key=f"{key}_hide"):
        st.session_state[f"{key}_on"] = False
        st.rerun()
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
        if e.is_forbidden:
            st.info(
                "This repository is not connected to DevPilot, so there is no index to graph. Connect and index it first."
            )
        else:
            st.error(f"Could not build the graph: {e.user_message()}")
        return
    except Exception as e:  # noqa: BLE001 - a graph failure must never take down the page
        st.error(f"Could not build the graph: {e}")
        return
    if not isinstance(g, dict) or "nodes" not in g:
        st.error("The graph service returned an unexpected response. Try again in a moment.")
        return
    s = {
        "files": 0,
        "edges": 0,
        "orphans": 0,
        "languages": {},
        "top_imported": [],
        "external": [],
        **(g.get("stats") or {}),
    }
    if not s["files"] and not g["nodes"]:
        st.info("Nothing is indexed on this branch yet. Index it to build the code graph.")
        return
    try:
        files = sess.api.indexed_files(repo, branch)
    except ApiError:
        files = []  # unconnected repo: no isolated-file list, the graph is shown as the backend returns it
    g = _with_isolated(g, files)
    if not g["nodes"]:
        st.info(
            f"{s['files']} indexed file(s) and no internal imports to draw. Import resolution covers Python, JS/TS and Java."
        )
        if files:
            st.dataframe(
                pd.DataFrame(
                    [
                        {"path": f["path"], "language": f["language"] or "text", "symbols": len(f["symbols"])}
                        for f in files
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
        return
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Files", s["files"])
    m2.metric("Internal links", s["edges"])
    m3.metric(
        "Isolated files",
        sum(1 for n in g["nodes"] if n.get("in", 0) == 0 and n.get("out", 0) == 0) if level == "file" else s["orphans"],
    )
    langs = list((s["languages"] or {}).keys())
    lang_text = (", ".join(langs[:3]) + (f" +{len(langs) - 3}" if len(langs) > 3 else "")) or "-"
    # Rendered as a KPI card (theme class) so the list wraps instead of truncating with an ellipsis.
    m4.markdown(
        '<div class="dp-kpi"><div class="lb">Languages</div>'
        f'<div class="vl" style="font-size:1.05rem;line-height:1.35">{html.escape(lang_text)}</div></div>',
        unsafe_allow_html=True,
    )
    hl = cited_nodes(sess, repo, level)
    hl_present = tuple(sorted({n["id"] for n in g["nodes"]} & set(hl)))
    unit = "packages" if level == "package" else "files"
    st.caption(
        f"Each dot is one {unit[:-1]}; lines are imports between them. Bigger dots have more connections, "
        "colors mark the top-level folder (legend at right, with file counts), and faded dots have no internal imports. "
        "Drag to pan, scroll to zoom, hover for details."
    )
    st.plotly_chart(_cached_figure(g, height, hl_present), width="stretch", config=PLOT_CONFIG, key=f"{key}_fig")
    if hl_present:
        st.caption(f"Amber outline: {len(hl_present)} node(s) cited in the chat for this repository.")
    if g.get("truncated"):
        st.caption(f"Showing the {len(g['nodes'])} most connected nodes. Raise *Max nodes* to see more.")
    a, b = st.columns(2)
    with a:
        st.markdown("**Most depended-on files**")
        for h in s["top_imported"][:7]:
            st.caption(f"`{h['path']}` <- {h['in']}")
    with b:
        st.markdown("**Top external dependencies**")
        for dep in s["external"][:7]:
            st.caption(f"`{dep['name']}` x {dep['count']}")


SYMBOL_KINDS = ["file", "class", "interface", "enum", "function", "method"]
EDGE_KINDS = ["imports", "inherits", "implements", "calls"]
EDGE_COLORS = {"imports": "rgba(148,163,184,0.45)", "inherits": "#2dd4bf", "implements": "#38bdf8", "calls": "#fb7185"}
SYMBOL_DRAW_CAP = 400  # more nodes than this makes the browser chart unusable
PLOT_EXPORT = {**PLOT_CONFIG, "toImageButtonOptions": {"format": "svg", "filename": "devpilot-code-graph"}}


def _symbol_figure(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], hl: set[str], height: int) -> go.Figure:
    """Clustered plot of files and symbols. Customdata carries the node id so a click maps back to code."""
    idx = {n["id"]: k for k, n in enumerate(nodes)}
    pairs = [
        (idx[e["source"]], idx[e["target"]], e["kind"]) for e in edges if e["source"] in idx and e["target"] in idx
    ]
    deg: defaultdict[int, float] = defaultdict(float)
    for a, b, _k in pairs:
        deg[a] += 1
        deg[b] += 1
    groups = [(n["path"].split("/")[0] if "/" in n["path"] else "(root)") for n in nodes]
    pos = _clustered_layout(groups, deg, set(deg))
    fig = go.Figure()
    for kind in EDGE_KINDS:
        xs: list[float | None] = []
        ys: list[float | None] = []
        for a, b, k in pairs:
            if k == kind:
                xs += [pos[a][0], pos[b][0], None]
                ys += [pos[a][1], pos[b][1], None]
        if xs:
            fig.add_trace(
                go.Scatter(
                    x=xs,
                    y=ys,
                    mode="lines",
                    line=dict(width=1, color=EDGE_COLORS[kind]),
                    hoverinfo="skip",
                    name=kind,
                    legendgroup=f"e_{kind}",
                )
            )
    max_deg = max(deg.values(), default=1)
    for grp in sorted(set(groups)):
        sel = [k for k, g in enumerate(groups) if g == grp]
        fig.add_trace(
            go.Scatter(
                x=[pos[k][0] for k in sel],
                y=[pos[k][1] for k in sel],
                mode="markers",
                marker=dict(
                    size=[8 + 14 * (deg[k] / max_deg) ** 0.5 for k in sel],
                    color=_package_color(sorted(set(groups)).index(grp)),
                    line=dict(
                        width=[3 if nodes[k]["id"] in hl else 0.5 for k in sel],
                        color=[AMBER if nodes[k]["id"] in hl else PANEL for k in sel],
                    ),
                ),
                customdata=[nodes[k]["id"] for k in sel],
                hovertext=[
                    f"<b>{nodes[k]['label']}</b><br>{nodes[k]['kind']} in {nodes[k]['path']}, line {nodes[k]['line']}"
                    for k in sel
                ],
                hoverinfo="text",
                name=grp,
                legendgroup=f"g_{grp}",
            )
        )
    xr, yr = _axis_range(np.array(list(pos))) if len(nodes) else ([-1, 1], [-1, 1])
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=12, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        dragmode="pan",
        hovermode="closest",
        xaxis=dict(visible=False, range=xr),
        yaxis=dict(visible=False, range=yr, scaleanchor="x", scaleratio=1),
        legend=dict(font=dict(color=TEXT, size=11), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(font_size=12, bgcolor=PANEL, font_color=TEXT, bordercolor=BORDER),
        font=dict(color=TEXT),
    )
    return fig


def render_symbol_graph(sess, repo: str, branch: str, *, key: str = "sg", height: int = 620) -> None:
    """Whole-repo code graph with filters and click-through. Nothing is fetched until the user asks."""
    c1, _c2 = st.columns([1, 3])
    max_files = c1.number_input("Max code files", 10, 1000, 300, 50, key=f"{key}_max")
    if st.button("Build code graph", type="primary", key=f"{key}_build"):
        try:
            st.session_state[f"{key}_data"] = sess.api.explorer_graph(repo, branch, int(max_files))
        except ApiError as e:
            st.error(f"Could not build the code graph: {e.user_message()}")
            return
    data = st.session_state.get(f"{key}_data")
    if not data:
        st.caption("Builds from the index plus up to the max number of code files read from GitHub.")
        return
    stats = data["stats"]
    f1, f2, f3 = st.columns([2, 2, 3])
    kinds = f1.multiselect("Node types", SYMBOL_KINDS, default=SYMBOL_KINDS, key=f"{key}_kinds")
    edge_kinds = f2.multiselect("Edge types", EDGE_KINDS, default=EDGE_KINDS, key=f"{key}_edges")
    query = f3.text_input("Search by name", key=f"{key}_q", placeholder="highlights matching nodes")
    shown = [n for n in data["nodes"] if n["kind"] in kinds]
    keep = {n["id"] for n in shown}
    edges = [e for e in data["edges"] if e["kind"] in edge_kinds and e["source"] in keep and e["target"] in keep]
    hl = {n["id"] for n in shown if query.strip() and query.strip().lower() in n["label"].lower()}
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Code files analysed", stats["code_files_analysed"], help=f"of {stats['code_files_indexed']} indexed")
    m2.metric("Edges shown", len(edges))
    m3.metric("Import cycles", len(data["cycles"]))
    m4.metric("Dead-code candidates", len(data["dead_code_candidates"]))
    if len(shown) > SYMBOL_DRAW_CAP:
        st.warning(f"{len(shown)} nodes match the filters. Showing the first {SYMBOL_DRAW_CAP}; narrow the node types.")
        shown = shown[:SYMBOL_DRAW_CAP]
        keep = {n["id"] for n in shown}
        edges = [e for e in edges if e["source"] in keep and e["target"] in keep]
    if stats.get("truncated"):
        st.caption(f"Only the first {stats['max_files']} code files were analysed. Raise Max code files to see more.")
    if not shown:
        st.info("No nodes match the current filters.")
    else:
        state = st.plotly_chart(
            _symbol_figure(shown, edges, hl, height),
            width="stretch",
            config=PLOT_EXPORT,
            key=f"{key}_fig",
            on_select="rerun",
            selection_mode="points",
        )
        st.caption("Drag to pan, scroll to zoom, click a node for its code. PNG or SVG: the toolbar camera icon.")
        pts = getattr(getattr(state, "selection", None), "points", None) or []
        if pts and pts[0].get("customdata"):
            _symbol_detail(sess, repo, branch, data, str(pts[0]["customdata"]))
    _symbol_panels(sess, repo, branch, data, key)


def _symbol_detail(sess, repo: str, branch: str, data: dict[str, Any], node_id: str) -> None:
    """Code for a clicked node: the file's lines from its start to its end (capped), read through the file API."""
    node = next((n for n in data["nodes"] if n["id"] == node_id), None)
    if node is None:
        return
    st.markdown(f"**{node['label']}** · {node['kind']} · `{node['path']}` line {node['line']}")
    try:
        f = sess.api.read_file(repo, node["path"], branch)
    except ApiError as e:
        st.error(e.user_message())
        return
    if f.get("skipped"):
        st.warning(f"Not shown: {f['skipped']}")
        return
    lines = f["content"].splitlines()
    start = max(1, int(node.get("line") or 1))
    end = min(len(lines), int(node.get("end_line") or start), start + 80)
    st.code("\n".join(lines[start - 1 : end]), language=lang_of(node["path"]), line_numbers=True)


def _symbol_panels(sess, repo: str, branch: str, data: dict[str, Any], key: str) -> None:
    """Cycles, dead-code candidates, impact analysis and the JSON export."""
    if data["cycles"]:
        st.markdown("**Import cycles**")
        for cyc in data["cycles"][:20]:
            st.caption(" -> ".join(f"`{p}`" for p in cyc))
    if data["dead_code_candidates"]:
        st.markdown("**Dead-code candidates** (no incoming call or inheritance found; verify before deleting)")
        st.dataframe(pd.DataFrame(data["dead_code_candidates"][:200]), hide_index=True, width="stretch")
    files = sorted(n["path"] for n in data["nodes"] if n["kind"] == "file")
    st.markdown("**Impact analysis**")
    target = st.selectbox("File that would change", files, key=f"{key}_impact_file")
    if st.button("Analyse impact", key=f"{key}_impact_go"):
        try:
            res = sess.api.explorer_impact(repo, branch, target)
        except ApiError as e:
            st.error(e.user_message())
            res = None
        if res and res.get("status") == "ok":
            st.caption(f"{res['affected_files']} file(s) depend on `{target}` (depth {res['max_depth']}).")
            st.write(", ".join(f"`{p}`" for p in res["files"][:100]) or "No dependants found in the analysed files.")
        elif res:
            st.info(res.get("reason", "Impact is unavailable."))
    st.download_button(
        "Export graph as JSON",
        data=json.dumps(data, indent=2),
        file_name=f"{repo.replace('/', '-')}-{branch}-graph.json",
        mime="application/json",
        key=f"{key}_json",
    )
    if data.get("skipped"):
        with st.expander(f"{len(data['skipped'])} code file(s) not analysed"):
            st.dataframe(pd.DataFrame(data["skipped"]), hide_index=True, width="stretch")

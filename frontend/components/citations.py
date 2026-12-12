from __future__ import annotations

from typing import Any

import streamlit as st

EXPLORER_PAGE = "pages/repo_explorer.py"

LANG_BY_EXT = {
    "py": "python",
    "java": "java",
    "js": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "xml": "xml",
    "yml": "yaml",
    "yaml": "yaml",
    "json": "json",
    "sql": "sql",
    "md": "markdown",
    "rst": "text",
    "toml": "toml",
    "sh": "bash",
}


def lang_of(path: str) -> str:
    return LANG_BY_EXT.get(path.rsplit(".", 1)[-1].lower(), "text")


def _open_in_explorer(repo: str, path: str) -> None:
    """Chip callback: point the Repository Explorer at the cited file, then navigate there after the rerun."""
    st.session_state["repo"] = repo
    st.session_state["browse_path"] = path
    st.session_state["_goto_explorer"] = True


def render_citations(citations: list[dict[str, Any]], scope: str = "") -> None:
    """Sources as clickable chips (open the cited file in the explorer) plus a collapsed snippet per source."""
    if not citations:
        return
    st.caption("Sources")
    per_row = 3  # fits 768 px without the columns squeezing the labels
    for start in range(0, len(citations), per_row):
        group = citations[start : start + per_row]
        cols = st.columns(per_row)
        for j, (col, c) in enumerate(zip(cols, group, strict=False)):
            loc = f"{c['path']}:{c['start_line']}-{c['end_line']}" if c.get("start_line") else c["path"]
            label = f"[{c.get('n', '·')}] {c['path'].rsplit('/', 1)[-1]}"
            with col:
                st.button(
                    label,
                    key=f"cit_{scope}_{start + j}_{c['path']}_{c.get('start_line', 0)}",
                    help=f"Open {loc} in Repository Explorer",
                    width="stretch",
                    on_click=_open_in_explorer,
                    args=(c.get("repo", ""), c["path"]),
                )
    if st.session_state.pop("_goto_explorer", False):
        st.switch_page(EXPLORER_PAGE)
    for c in citations:
        loc = f"{c['path']}:{c['start_line']}-{c['end_line']}" if c.get("start_line") else c["path"]
        sha = (c.get("commit_sha") or "")[:8]
        label = (
            f"[{c.get('n', '·')}] {loc}"
            + (f" · {c['symbol']}" if c.get("symbol") else "")
            + (f" · {sha}" if sha else "")
        )
        with st.expander(label):
            st.caption(
                f"{c.get('repo', '')} @ {c.get('branch', '')} · relevance {float(c.get('score') or 0):.2f} · {c.get('chunk_type', '')}"
            )
            st.code(c.get("snippet", ""), language=lang_of(c["path"]), line_numbers=False)

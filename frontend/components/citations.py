from __future__ import annotations

from typing import Any

import streamlit as st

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


def render_citations(citations: list[dict[str, Any]]) -> None:
    if not citations:
        return
    st.markdown("**Sources**")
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

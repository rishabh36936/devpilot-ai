"""Pure helpers for the Overview dashboard. No Streamlit or HTTP calls here, so they can be unit-tested."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from frontend.components.repo_onboarding import find_repo_in_text

# Quick-start actions -> (label, target page). Paths are relative to frontend/app.py (the st.navigation entrypoint).
QUICK_ACTIONS: dict[str, tuple[str, str]] = {
    "explore": ("Explore files", "pages/repo_explorer.py"),
    "scan": ("Scan (index status)", "pages/knowledge_base.py"),
    "graph": ("Code graph", "pages/code_graph.py"),
    "review": ("Code review", "pages/code_review.py"),
    "cicd": ("CI/CD intelligence", "pages/cicd.py"),
}

# Every page other than Overview, for the shortcut grid. Keep in sync with PAGES in frontend/app.py.
PAGE_SHORTCUTS: list[tuple[str, str]] = [
    ("AI Engineering Chat", "pages/chat.py"),
    ("Repository Explorer", "pages/repo_explorer.py"),
    ("Code Graph", "pages/code_graph.py"),
    ("RAG Knowledge Base", "pages/knowledge_base.py"),
    ("Bug Investigation", "pages/bug_investigation.py"),
    ("Code Review", "pages/code_review.py"),
    ("CI/CD Intelligence", "pages/cicd.py"),
    ("MCP Tools", "pages/mcp_tools.py"),
    ("Usage & Cost", "pages/usage.py"),
    ("Conversation History", "pages/history.py"),
    ("Settings", "pages/settings.py"),
]

SEVERITIES = ("blocker", "major", "minor", "nit")


def parse_repo_ref(text: str) -> str:
    """Return 'owner/name' from a GitHub URL or owner/name string, or '' if it does not look like a repo."""
    text = text.strip()
    if not text:
        return ""
    found = find_repo_in_text(text)
    if found:
        return found
    parts = text.removesuffix(".git").strip("/").split("/")
    if len(parts) == 2 and all(parts):
        return f"{parts[0]}/{parts[1]}"
    return ""


def ci_success_rate(runs: Iterable[Mapping[str, Any]]) -> tuple[int, int, float | None]:
    """(succeeded, completed, rate). Only runs with a conclusion count as completed; rate is None when none completed."""
    completed = [r for r in runs if r.get("conclusion")]
    ok = sum(1 for r in completed if r.get("conclusion") == "success")
    return ok, len(completed), (ok / len(completed) if completed else None)


def index_state(status: Mapping[str, Any]) -> tuple[str, str]:
    """Map an index-status payload to (label, pill kind: ok|warn|bad)."""
    if not status.get("indexed_commit"):
        return "not indexed", "bad"
    if status.get("stale"):
        return "stale", "warn"
    return "up to date", "ok"


def health_pills(health: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """Turn a /health payload into (name, value, kind) rows. kind: ok|warn|bad."""
    rows: list[tuple[str, str, str]] = []
    overall = str(health.get("status", "unknown"))
    rows.append(("backend", overall, "ok" if overall == "ok" else ("warn" if overall == "degraded" else "bad")))
    for name, value in dict(health.get("checks", {})).items():
        v = str(value)
        if v.startswith("error"):
            kind = "bad"
        elif v in ("ok", "configured"):
            kind = "ok"
        elif v == "missing":
            kind = "warn"
        else:
            kind = "warn"
        rows.append((str(name), v, kind))
    return rows


def quick_action_page(action: str) -> str:
    """Target page path for a quick-start action key; raises KeyError for unknown actions."""
    return QUICK_ACTIONS[action][1]

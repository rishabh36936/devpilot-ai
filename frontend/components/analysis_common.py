"""Shared helpers for the bug-review, code-review and CI pages: repo split, finding filters, status and export."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

import streamlit as st

from frontend.services.api_client import ApiError

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
STATUSES = ("open", "false_positive", "resolved")
STATUS_LABELS = {"open": "Open", "false_positive": "False positive", "resolved": "Resolved"}


def split_repo(full_name: str) -> tuple[str, str]:
    owner, _, name = full_name.partition("/")
    return owner, name


def filter_findings(
    findings: Iterable[dict[str, Any]],
    *,
    severities: set[str],
    categories: set[str],
    sources: set[str],
    min_confidence: float,
    statuses: set[str],
    statuses_by_id: dict[str, str],
    sort_by: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for f in findings:
        st = statuses_by_id.get(str(f.get("id")), "open")
        if f.get("severity") not in severities or f.get("category") not in categories:
            continue
        if f.get("source") not in sources or float(f.get("confidence", 0)) < min_confidence or st not in statuses:
            continue
        rows.append({**f, "status": st})
    if sort_by == "severity":
        rows.sort(key=lambda f: (SEVERITY_ORDER.get(f.get("severity", ""), 9), -float(f.get("confidence", 0))))
    elif sort_by == "confidence":
        rows.sort(key=lambda f: -float(f.get("confidence", 0)))
    else:
        rows.sort(key=lambda f: (f.get("path", ""), int(f.get("line", 0))))
    return rows


def findings_markdown(title: str, findings: list[dict[str, Any]], not_analysed: list[str]) -> str:
    """Markdown report. Each finding names its file and line, and says whether it came from a rule, a secret pattern or an LLM."""
    out = [f"# {title}", ""]
    if not findings:
        out.append("No findings were produced by the analysis that ran.")
    for f in findings:
        out.append(f"## [{f.get('severity', '')}] {f.get('title', '')}")
        out.append(f"- Location: `{f.get('path', '')}:{f.get('line', '')}`")
        out.append(
            f"- Category: {f.get('category', '')} · Source: {f.get('source', '')} · Confidence: {f.get('confidence', '')}"
        )
        out.append(f"- Status: {STATUS_LABELS.get(f.get('status', 'open'), 'Open')}")
        out.append("")
        out.append(str(f.get("explanation", "")))
        if f.get("fix_diff"):
            out.extend(["", "```diff", str(f["fix_diff"]), "```"])
        out.append("")
    if not_analysed:
        out.append("## Not analysed")
        out.extend(f"- {item}" for item in not_analysed)
    return "\n".join(out) + "\n"


_REPO_OK = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def normalise_repo(raw: str) -> str:
    """Accept owner/name or a GitHub URL (https://github.com/owner/name[.git][/...]). Returns '' when invalid."""
    text = raw.strip()
    text = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", text)
    text = text.split("#")[0].split("?")[0].strip("/")
    parts = text.split("/")
    if len(parts) >= 2:
        name = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
        text = f"{parts[0]}/{name}"
    return text if _REPO_OK.match(text) else ""


def target_picker(sess: Any, key: str) -> tuple[str, str]:
    """Repository and ref for an analysis. Works for any public repo URL, connected or not. Returns ('', '') when unset."""
    try:
        connected = [r["full_name"] for r in sess.api.list_repos()]
    except ApiError:
        connected = []
    default = connected[0] if connected else ""
    raw = st.text_input(
        "Repository (owner/name or GitHub URL)",
        value=default,
        key=f"{key}_repo",
        help="Public repositories work without connecting them. Private ones need a connected repository you can access.",
    )
    ref = st.text_input("Branch or ref", value="main", key=f"{key}_ref")
    repo = normalise_repo(raw)
    if raw.strip() and not repo:
        st.error("Enter owner/name or a GitHub URL such as https://github.com/owner/name")
    return repo, ref.strip()

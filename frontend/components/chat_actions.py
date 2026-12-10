"""Chatbot affordances: copy, export, follow-up suggestions."""

from __future__ import annotations

import html
import json
from datetime import datetime
from typing import Any

import streamlit.components.v1 as components

MODES: dict[str, tuple[str, str]] = {
    "chat": ("Auto (recommended)", "The router picks the right specialist agents."),
    "bug": ("Bug investigation", "Focus on root cause; paste a stack trace in your message."),
    "review": ("Code review", "Review code and suggest tests."),
    "ci": ("CI/CD analysis", "Analyse failed workflow runs."),
}

_COPY_HTML = """
<button id="BID" style="all:unset;cursor:pointer;font:500 13px Inter,system-ui,sans-serif;color:#93a1b8;
padding:5px 10px;border:1px solid rgba(148,163,184,.28);border-radius:8px;">Copy</button>
<script>
const b=document.getElementById("BID"); const text=PAYLOAD;
b.onclick=async()=>{
  try{await navigator.clipboard.writeText(text);}
  catch(e){const t=document.createElement("textarea");t.value=text;document.body.appendChild(t);t.select();
    document.execCommand("copy");t.remove();}
  b.textContent="Copied";setTimeout(()=>b.textContent="Copy",1600);
};
</script>
"""


def copy_button(text: str, key: str) -> None:
    """Real clipboard copy (client-side JS); Streamlit has no native copy button for arbitrary text."""
    payload = json.dumps(text).replace("</", "<\\/")
    bid = "b" + "".join(ch for ch in key if ch.isalnum())
    components.html(_COPY_HTML.replace("BID", html.escape(bid)).replace("PAYLOAD", payload), height=40)


def conversation_markdown(msgs: list[dict[str, Any]], title: str = "DevPilot conversation") -> str:
    lines = [f"# {title}", f"_Exported {datetime.now():%Y-%m-%d %H:%M}_", ""]
    for m in msgs:
        who = "You" if m["role"] == "user" else "DevPilot"
        lines += [f"## {who}", "", m["content"], ""]
        for c in m.get("citations") or []:
            loc = f"{c['path']}:{c['start_line']}-{c['end_line']}" if c.get("start_line") else c["path"]
            lines.append(f"- source [{c.get('n', '')}] `{loc}`")
        lines.append("")
    return "\n".join(lines)


def follow_ups(last_answer: str, repo: str) -> list[str]:
    """Cheap, deterministic follow-up suggestions (no extra LLM call, so no extra token spend)."""
    ups = ["Explain that in simpler terms", "Summarize this in 3 bullet points"]
    low = last_answer.lower()
    if "```" in last_answer:
        ups.append("Add unit tests for this code")
    if repo:
        ups.append("Which files should I read next?")
    if "error" in low or "exception" in low or "bug" in low:
        ups.append("How do I fix this?")
    return ups[:4]

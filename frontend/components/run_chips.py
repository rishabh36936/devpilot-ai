"""Per-answer run summary: which tier answered, tokens used, models, latency. Shown under every assistant message."""

from __future__ import annotations

from typing import Any

import streamlit as st

from frontend.styles.theme import fmt_tokens

_TIER_LABEL = {"simple": "⚡ Fast path", "lookup": "⚡ Lookup", "standard": "🧠 Deep analysis"}


def render_run_chips(meta: dict[str, Any] | None) -> None:
    if not meta:
        return
    items: list[tuple[str, str]] = []
    cx = meta.get("complexity")
    if cx:
        items.append((_TIER_LABEL.get(cx, cx), "fast" if cx in ("simple", "lookup") else "std"))
    u = meta.get("usage") or {}
    if u.get("total_tokens"):
        by_tier = u.get("by_tier", {})
        fast = by_tier.get("fast", {}).get("total_tokens", 0)
        items.append((f"{fmt_tokens(u['total_tokens'])} tokens", ""))
        if fast:
            items.append((f"{fmt_tokens(fast)} on fast tier", "fast"))
        items.append((f"{u.get('calls', 0)} LLM calls", ""))
    total_ms = (meta.get("timings_ms") or {}).get("total")
    if total_ms:
        items.append((f"{total_ms / 1000:.1f}s", ""))
    if meta.get("plan"):
        items.append(("→ ".join(p.replace("_", " ") for p in meta["plan"]), ""))
    if items:
        st.markdown(
            "<div class='dp-chips'>" + "".join(f"<span class='dp-chip {k}'>{t}</span>" for t, k in items) + "</div>",
            unsafe_allow_html=True,
        )

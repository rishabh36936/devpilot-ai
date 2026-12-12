"""Client-side paging for lists the backend returns in full (the API has no offset/page parameters)."""

from __future__ import annotations

from collections.abc import Sequence

import streamlit as st


def page_items[T](items: Sequence[T], key: str, page_size: int = 50) -> list[T]:
    """Render Prev / Next controls for `items` and return the current page's slice.

    The page index lives in session state under `key`; it is clamped when the list shrinks
    (for example after a delete) so the view never points past the last page.
    """
    total = len(items)
    pages = max(1, -(-total // page_size))
    state_key = f"_page_{key}"
    current = min(max(1, int(st.session_state.get(state_key, 1))), pages)
    st.session_state[state_key] = current
    if pages == 1:
        return list(items)
    prev_col, info_col, next_col = st.columns([1, 3, 1])
    if prev_col.button("Previous", key=f"{key}_prev", disabled=current <= 1, width="stretch"):
        current -= 1
        st.session_state[state_key] = current
    if next_col.button("Next", key=f"{key}_next", disabled=current >= pages, width="stretch"):
        current += 1
        st.session_state[state_key] = current
    start = (current - 1) * page_size
    info_col.caption(f"Page {current} of {pages} · showing {start + 1}–{min(total, start + page_size)} of {total}")
    return list(items[start : start + page_size])

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

from frontend.auth.session import Session, auth_mode, logout, require_session
from frontend.styles.theme import apply_theme, page_header

_ASSETS = Path(__file__).resolve().parents[1] / "assets"

# Stroke icons (24px grid) for the group headers. Built-in st.navigation collapses past ten items, so the
# sidebar is drawn with st.page_link instead.
_GROUP_ICONS = {
    "Workspace": "<path d='M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z'/>",
    "Engineering": "<path d='m14.7 6.3 3 3M4 20l4.5-1 9.8-9.8a2.1 2.1 0 0 0-3-3L5.5 16 4 20z'/>",
    "Account": "<circle cx='12' cy='8' r='4'/><path d='M4 21c1.3-3.6 4.2-5.5 8-5.5s6.7 1.9 8 5.5'/>",
}


def brand_lockup() -> None:
    """Sidebar brand: the animated mark plus the wordmark. The mark is inline so its hover motion runs."""
    try:
        svg = (_ASSETS / "logo-mark.svg").read_text(encoding="utf-8")
    except OSError:
        svg = ""
    st.markdown(
        "<div class='dp-brand-lockup dp-hoverable' tabindex='0' role='img' aria-label='DevPilot AI'>"
        f"<span class='dp-mark'>{svg}</span>"
        "<div class='dp-wordmark'><b>DevPilot AI</b><small>Code intelligence</small></div></div>",
        unsafe_allow_html=True,
    )


def sidebar_nav(pages: dict, icons: dict[str, str], current_path: str) -> None:
    """Brand, then grouped page links. The active link is marked by its container key (see theme.py)."""
    with st.sidebar:
        brand_lockup()
        for group, group_pages in pages.items():
            icon_svg = _GROUP_ICONS.get(group, "")
            st.markdown(
                f"<div class='dp-nav-group'><svg viewBox='0 0 24 24' width='14' height='14' fill='none' "
                f"stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
                f"{icon_svg}</svg><span>{group}</span></div>",
                unsafe_allow_html=True,
            )
            for page in group_pages:
                active = current_path == (page.url_path or "")
                with st.container(key=f"nav-{'on' if active else 'off'}-{page.url_path or 'overview'}"):
                    st.page_link(page, label=page.title, icon=icons.get(page.title, ":material/circle:"), width="stretch")


def bootstrap(title: str, *, min_role: str = "VIEWER", subtitle: str | None = None) -> Session:
    """Common page prologue: theme, auth, role gate, sidebar identity. Returns the Session."""
    apply_theme()
    sess = require_session()
    email = str(sess.user["email"])
    with st.sidebar:
        st.markdown(
            f"<div class='dp-user'><div class='dp-avatar'>{html.escape(email[:1].upper())}</div>"
            f"<div><span>{html.escape(email)}</span><span class='dp-pill'>{html.escape(sess.role)}</span></div></div>",
            unsafe_allow_html=True,
        )
        if auth_mode() == "dev":
            st.markdown("<span class='dp-pill bad'>DEV AUTH</span>", unsafe_allow_html=True)
        if st.button("Sign out", key="signout", width="stretch"):
            logout()
    page_header(title, subtitle)
    if not sess.is_at_least(min_role):
        st.warning(f"This page requires the {min_role} role. Your role is {sess.role}.")
        st.stop()
    return sess

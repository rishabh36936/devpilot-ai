from __future__ import annotations

import html

import streamlit as st

from frontend.auth.session import Session, auth_mode, logout, require_session
from frontend.styles.theme import apply_theme


def bootstrap(title: str, *, min_role: str = "VIEWER", subtitle: str = "") -> Session:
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
        if st.button("Sign out", key="signout", use_container_width=True):
            logout()
    st.title(title)
    if subtitle:
        st.caption(subtitle)
    if not sess.is_at_least(min_role):
        st.warning(f"This page requires the {min_role} role. Your role is {sess.role}.")
        st.stop()
    return sess

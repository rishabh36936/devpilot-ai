from __future__ import annotations

import streamlit as st

from frontend.auth.session import Session, auth_mode, logout, require_session
from frontend.styles.theme import apply_theme


def bootstrap(title: str, *, min_role: str = "VIEWER") -> Session:
    """Common page prologue: theme, auth, role gate, sidebar identity. Returns the Session."""
    apply_theme()
    sess = require_session()
    with st.sidebar:
        st.caption(f"{sess.user['email']}")
        st.markdown(f"<span class='dp-pill'>{sess.role}</span>", unsafe_allow_html=True)
        if auth_mode() == "dev":
            st.markdown("<span class='dp-pill bad'>DEV AUTH</span>", unsafe_allow_html=True)
        if st.button("Sign out", key="signout"):
            logout()
    st.title(title)
    if not sess.is_at_least(min_role):
        st.warning(f"This page requires the {min_role} role. Your role is {sess.role}.")
        st.stop()
    return sess

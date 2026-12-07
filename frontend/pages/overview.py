from __future__ import annotations

import streamlit as st

from frontend.components.layout import bootstrap
from frontend.services.api_client import ApiError


def render() -> None:
    sess = bootstrap("Overview")
    try:
        health = sess.api.health()
    except ApiError as e:
        st.error(e.user_message())
        return
    c1, c2, c3 = st.columns(3)
    c1.metric("Backend", health["status"].upper())
    c2.metric("Environment", health["env"])
    c3.metric("Auth mode", health["auth_mode"])
    st.subheader("Dependency health")
    for k, v in health["checks"].items():
        kind = "ok" if v in ("ok", "configured") else ("warn" if v == "missing" else "bad")
        st.markdown(f"<span class='dp-pill {kind}'>{k}: {v}</span>", unsafe_allow_html=True)


render()

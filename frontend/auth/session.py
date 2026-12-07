"""Frontend authentication glue. Production: Streamlit native OIDC. Dev: isolated, loudly flagged.

The browser never sees backend secrets. The backend is the authority for identity and roles; this module
only obtains a token and forwards it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import streamlit as st

from frontend.services.api_client import ApiClient, ApiError, backend_url


def auth_mode() -> str:
    mode = os.environ.get("FRONTEND_AUTH_MODE", "")
    if not mode:
        try:
            mode = str(st.secrets.get("FRONTEND_AUTH_MODE", ""))
        except Exception:
            mode = ""
    return (mode or "oidc").lower()


@dataclass
class Session:
    api: ApiClient
    user: dict

    @property
    def role(self) -> str:
        return self.user["role"]

    def is_at_least(self, role: str) -> bool:
        order = {"VIEWER": 1, "DEVELOPER": 2, "ADMIN": 3}
        return order[self.role] >= order[role]


def _token() -> str | None:
    if auth_mode() == "dev":
        return st.session_state.get("dev_token")
    try:
        if getattr(st.user, "is_logged_in", False):
            return str(st.user.tokens["id"])
    except Exception:
        return None
    return None


def get_api() -> ApiClient:
    return ApiClient(backend_url(), _token)


def _login_screen() -> None:
    st.markdown(
        "<div class='dp-hero'><h1>DevPilot&nbsp;AI</h1><p>Engineering intelligence for your repositories.</p></div>",
        unsafe_allow_html=True,
    )
    if auth_mode() == "dev":
        st.error("DEV AUTH MODE: any email can sign in with any role. Never use against a production backend.")
        with st.form("dev_login"):
            email = st.text_input("Email", value="dev@example.com")
            role = st.selectbox("Role", ["DEVELOPER", "VIEWER", "ADMIN"])
            if st.form_submit_button("Sign in (dev)", type="primary"):
                try:
                    res = get_api().dev_login(email, role)
                    st.session_state["dev_token"] = res["access_token"]
                    st.rerun()
                except ApiError as e:
                    st.error(e.user_message())
    else:
        st.write("Sign in with your organisation account.")
        if st.button("Sign in with Google", type="primary"):
            st.login()


def require_session() -> Session:
    """Returns an authenticated Session or renders the login screen and stops the script."""
    api = get_api()
    if _token() is None:
        _login_screen()
        st.stop()
    try:
        user = api.me()
    except ApiError as e:
        if e.is_auth:
            st.session_state.pop("dev_token", None)
            st.warning(e.user_message())
            _login_screen()
        else:
            st.error(e.user_message())
        st.stop()
    return Session(api, user)


def logout() -> None:
    st.session_state.pop("dev_token", None)
    if auth_mode() != "dev":
        st.logout()
    else:
        st.rerun()

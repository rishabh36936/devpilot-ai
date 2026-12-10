"""Frontend authentication glue. Production: Streamlit native OIDC. Dev: isolated, loudly flagged.

The browser never sees backend secrets. The backend is the authority for identity and roles; this module
only obtains a token and forwards it.
"""

from __future__ import annotations

import contextlib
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
    if st.session_state.get("admin_token"):  # admin username/password session (works in any auth mode)
        return str(st.session_state["admin_token"])
    if auth_mode() in ("dev", "otp"):
        return st.session_state.get("dev_token")  # session token from dev login / emailed-code login
    try:
        if getattr(st.user, "is_logged_in", False):
            return str(st.user.tokens["id"])
    except Exception:
        return None
    return None


def get_api() -> ApiClient:
    return ApiClient(backend_url(), _token)


def _provider() -> str | None:
    """Streamlit needs the provider name when credentials live under [auth.<name>] (as in secrets.toml.example)."""
    with contextlib.suppress(Exception):
        auth = st.secrets.get("auth", {})
        if "client_id" not in auth and "google" in auth:
            return "google"
    return None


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
    elif auth_mode() == "otp":
        _otp_login()
    else:
        google = _google_configured()
        if google:
            st.write("Sign in with your organisation account.")
            if st.button("Sign in with Google", type="primary"):
                st.login(_provider())
        _admin_login(expanded=not google)


def _google_configured() -> bool:
    with contextlib.suppress(Exception):
        auth = st.secrets.get("auth", {})
        return bool(auth.get("client_id") or auth.get("google", {}).get("client_id"))
    return False


def _admin_login(expanded: bool = False) -> None:
    """Username + password for administrators; everyone else uses Google (when configured)."""
    with st.expander("Administrator sign in", expanded=expanded):
        with st.form("admin_login_form"):
            user = st.text_input("Username", key="admin_user")
            pw = st.text_input("Password", type="password", key="admin_pw")
            if st.form_submit_button("Sign in as admin"):
                try:
                    res = get_api().admin_login(user.strip(), pw.strip())
                    st.session_state["admin_token"] = res["access_token"]
                    st.rerun()
                except ApiError as e:
                    st.error("Invalid username or password." if e.is_auth else e.user_message())


def _otp_login() -> None:
    """Email -> 6-digit code -> session. The backend decides who may sign in; the UI never learns whether an address is allowed."""
    api = get_api()
    pending = st.session_state.get("otp_email")
    if not pending:
        with st.form("otp_email_form"):
            email = st.text_input("Work email", placeholder="you@company.com")
            if st.form_submit_button("Email me a sign-in code", type="primary"):
                try:
                    res = api.otp_request(email.strip())
                    st.session_state["otp_email"] = email.strip().lower()
                    st.session_state["otp_resend_after"] = res.get("resend_after_s", 60)
                    st.rerun()
                except ApiError as e:
                    st.error(e.user_message())
        return
    st.info(f"If **{pending}** is allowed, we've emailed a 6-digit code. It expires in 10 minutes.")
    with st.form("otp_code_form"):
        code = st.text_input("6-digit code", max_chars=6, placeholder="123456")
        if st.form_submit_button("Verify and sign in", type="primary"):
            try:
                res = api.otp_verify(pending, code.strip())
                st.session_state["dev_token"] = res["access_token"]
                st.session_state.pop("otp_email", None)
                st.rerun()
            except ApiError as e:
                st.error("That code is invalid or has expired." if e.is_auth else e.user_message())
    c1, c2 = st.columns(2)
    if c1.button("Resend code", key="otp_resend"):
        try:
            api.otp_request(pending)
            st.toast("A new code was sent (if the address is allowed).")
        except ApiError as e:
            st.error(e.user_message())
    if c2.button("Use a different email", key="otp_change"):
        st.session_state.pop("otp_email", None)
        st.rerun()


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
            st.session_state.pop("admin_token", None)
            st.warning(e.user_message())
            _login_screen()
        else:
            st.error(e.user_message())
            if (
                auth_mode() == "oidc"
            ):  # signed in with Google but refused: let them switch account instead of a dead end
                if st.button("Sign out and use another account", key="denied_signout"):
                    logout()
        st.stop()
    return Session(api, user)


def logout() -> None:
    for k in ("dev_token", "admin_token", "otp_email"):
        st.session_state.pop(k, None)
    if auth_mode() == "oidc" and getattr(st.user, "is_logged_in", False):
        st.logout()
    else:
        st.rerun()

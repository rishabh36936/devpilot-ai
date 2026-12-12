from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError, backend_url
from frontend.styles.theme import empty_state, section, status_pill


def _account_tab(sess) -> None:
    section("Account")
    st.write({"email": sess.user["email"], "name": sess.user["name"], "role": sess.role, "backend": backend_url()})
    st.caption(
        "Roles are assigned and enforced by the backend. VIEWER: read and ask. DEVELOPER: connect, index, "
        "investigate, review. ADMIN: users, access, backups, audit."
    )
    section("Application health", "GET /healthz")
    try:
        h = sess.api.health()
    except ApiError as e:
        st.markdown(status_pill("Backend unreachable", "bad"), unsafe_allow_html=True)
        st.error(e.user_message())
        return
    st.markdown(
        status_pill(f"Status: {h.get('status', 'unknown')}", "ok" if h.get("status") == "ok" else "warn"),
        unsafe_allow_html=True,
    )
    c1, c2, c3 = st.columns(3)
    c1.metric("Version", h.get("version") or "unavailable")
    c2.metric("Environment", h.get("env") or "unavailable")
    c3.metric("Auth mode", h.get("auth_mode") or "unavailable")
    checks = h.get("checks") or {}
    if checks:
        st.dataframe(
            pd.DataFrame([{"check": k, "result": v} for k, v in checks.items()]), hide_index=True, width="stretch"
        )


_LABEL = {"openrouter": "OpenRouter", "groq": "Groq"}


def _providers_tab(sess, cfg: dict) -> None:
    section("Model providers", "keys stay on the server")
    st.caption(
        "The backend reads each key from its server configuration and never returns it, masked or otherwise. "
        "Show reveals only whether a key is set."
    )
    for name in ("openrouter", "groq"):
        p = cfg["providers"][name]
        with st.container(border=True):
            head, state_col = st.columns([3, 1])
            head.markdown(f"**{_LABEL[name]}**")
            state_col.markdown(
                status_pill("configured" if p["configured"] else "not configured", "ok" if p["configured"] else "warn"),
                unsafe_allow_html=True,
            )
            key_shown = st.toggle("Show key status", key=f"show_{name}")
            if key_shown:
                st.code(
                    f"{_LABEL[name]} key: {'set on server' if p['configured'] else 'not set on server'}",
                    language="text",
                )
            else:
                st.code(
                    f"{_LABEL[name]} key: ••••••••" if p["configured"] else f"{_LABEL[name]} key: (not set)",
                    language="text",
                )
            if st.button("Test connection", key=f"test_{name}", disabled=not p["configured"]):
                try:
                    res = sess.api.test_provider(name)
                    label = {"ok": "Connected", "rejected": "Key rejected", "not_configured": "Not configured"}.get(
                        res["status"], "Failed"
                    )
                    st.markdown(
                        status_pill(
                            f"{label} · {res.get('latency_ms', 0)} ms", "ok" if res["status"] == "ok" else "bad"
                        ),
                        unsafe_allow_html=True,
                    )
                except ApiError as e:
                    st.error(e.user_message())
    section("Model preference order", "first match wins")
    order = cfg["providers"]["model_order"]
    if not order:
        st.markdown(
            empty_state("", "No models configured", "Set LLM_MODEL and GROQ_MODELS on the server."),
            unsafe_allow_html=True,
        )
    else:
        st.dataframe(
            pd.DataFrame(order).rename(columns={"provider": "provider", "model": "model"}),
            hide_index=True,
            width="stretch",
        )
    st.caption("OpenRouter free models are tried first, then Groq models.")


def _github_tab(sess, cfg: dict) -> None:
    section("GitHub access", "higher rate limits and private repositories")
    gh = cfg["github_token"]
    st.markdown(
        status_pill("Token saved" if gh["set"] else "No token saved", "ok" if gh["set"] else ""),
        unsafe_allow_html=True,
    )
    if gh["set"] and gh.get("set_at"):
        st.caption(f"Saved at {gh['set_at']}. The token is encrypted and is never shown again.")
    st.caption(
        "A saved token is checked with GitHub before it is stored. Repository reads still use the server's "
        "server GitHub token; per-user tokens are not yet used for repository calls."
    )
    with st.form("gh_token_form", clear_on_submit=True):
        token = st.text_input("Personal access token", type="password", key="gh_token_input")
        if st.form_submit_button("Save token", type="primary") and token.strip():
            try:
                sess.api.put_github_token(token.strip())
                st.success("Token verified and saved.")
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())
    if gh["set"] and st.button("Remove saved token", key="gh_token_clear"):
        try:
            sess.api.delete_github_token()
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())


def _display_tab(sess, cfg: dict) -> None:
    section("Display", "saved to your account")
    themes = ["system", "light", "dark"]
    densities = ["comfortable", "compact"]
    theme = st.radio("Theme", themes, index=themes.index(cfg["theme"]), horizontal=True, key="pref_theme")
    density = st.radio("Density", densities, index=densities.index(cfg["density"]), horizontal=True, key="pref_density")
    st.caption(
        "The interface is currently dark-only, so the theme choice is stored now and applies once a light theme ships. "
        "Compact density tightens page spacing."
    )
    if (theme, density) != (cfg["theme"], cfg["density"]) and st.button(
        "Save display options", key="pref_save_display"
    ):
        try:
            sess.api.put_preferences(theme=theme, density=density)
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())
    if cfg["density"] == "compact":
        st.markdown("<style>.block-container{padding-top:1rem !important;}</style>", unsafe_allow_html=True)
    section("Assistant preferences", "long-term memory")
    st.caption(
        "Stored as long-term memory scoped to you (and optionally a repo). Included in agent prompts as unverified "
        "user preferences."
    )
    title = st.text_input("Title", placeholder="Answer style", key="pref_title")
    content = st.text_area("Preference", placeholder="Prefer concise answers with code first.", key="pref_content")
    scoped = st.checkbox("Only for the selected repository", key="pref_scope")
    if st.button("Save preference", disabled=not (title.strip() and content.strip()), key="pref_save"):
        try:
            sess.api.add_preference(title.strip(), content.strip(), st.session_state.get("repo", "") if scoped else "")
            st.success("Saved.")
        except ApiError as e:
            st.error(e.user_message())


def _data_tab(sess) -> None:
    section("Your data", "export or delete everything DevPilot holds about you")
    try:
        data = sess.api.export_my_data()
        st.download_button(
            "Download my data (JSON)",
            data=data,
            file_name="devpilot-data.json",
            mime="application/json",
            key="data_export",
        )
    except ApiError as e:
        st.error(e.user_message())
    st.caption("The export includes conversations, memories and preferences. It never includes a GitHub token.")
    with st.expander("Delete all my data"):
        st.warning(
            "Deletes all of your conversations, messages, memories, run records and preferences. "
            "Audit records are kept. This cannot be undone."
        )
        confirm = st.checkbox("I understand this permanently deletes my data", key="data_confirm")
        typed = st.text_input("Type DELETE to confirm", key="data_typed")
        if st.button("Delete my data", disabled=not (confirm and typed == "DELETE"), key="data_delete"):
            try:
                res = sess.api.delete_my_data()
                st.success(f"Deleted: {res['deleted']}")
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())


def _approvals_tab(sess) -> None:
    section("Approvals", "write actions proposed by agents")
    st.caption("Nothing runs without your approval, and write tools must also be enabled on the server.")
    try:
        aps = sess.api.approvals()
    except ApiError as e:
        st.error(e.user_message())
        return
    if not aps:
        st.markdown(
            empty_state("", "No approval requests", "Write actions proposed by agents appear here."),
            unsafe_allow_html=True,
        )
    for a in aps:
        with st.container(border=True):
            st.markdown(f"`{a['action']}` on **{a['repo_full_name']}** · status **{a['status']}**")
            st.caption(a["rationale"])
            st.json(a["params"], expanded=False)
            if a["status"] == "pending" and sess.is_at_least("DEVELOPER"):
                c1, c2 = st.columns(2)
                if c1.button("Approve", key=f"a_{a['id']}"):
                    try:
                        sess.api.approve(a["id"])
                        st.rerun()
                    except ApiError as e:
                        st.error(e.user_message())
                if c2.button("Reject", key=f"r_{a['id']}"):
                    try:
                        sess.api.reject(a["id"])
                        st.rerun()
                    except ApiError as e:
                        st.error(e.user_message())
            if a["status"] == "approved" and sess.is_at_least("DEVELOPER") and st.button("Execute", key=f"x_{a['id']}"):
                try:
                    res = sess.api.execute_approval(a["id"])
                    (st.success if res["ok"] else st.error)(res["error"] or "Executed")
                except ApiError as e:
                    st.error(e.user_message())


def _users_tab(sess) -> None:
    section("Users and roles", "ADMIN only")
    try:
        users = sess.api.list_users()
    except ApiError as e:
        st.error(e.user_message())
        return
    if not users:
        st.markdown(
            empty_state("", "No users yet", "Users appear here after their first sign-in."), unsafe_allow_html=True
        )
        return
    st.dataframe(pd.DataFrame(users)[["email", "name", "role", "is_active"]], hide_index=True, width="stretch")
    uid = st.selectbox(
        "User",
        [x["id"] for x in users],
        format_func=lambda i: next(x["email"] for x in users if x["id"] == i),
        key="adm_user",
    )
    role = st.selectbox("Role", ["VIEWER", "DEVELOPER", "ADMIN"], key="adm_role")
    if st.button("Change role", key="adm_setrole"):
        try:
            sess.api.set_role(uid, role)
            st.success("Role updated.")
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())


def _backups_tab(sess) -> None:
    section("Database backups", "ADMIN only")
    try:
        bk = sess.api.backup_status()
    except ApiError as e:
        st.error(e.user_message())
        return
    if not bk["supported"]:
        st.markdown(empty_state("", "Backups unavailable", bk["reason"]), unsafe_allow_html=True)
        return
    c1, c2 = st.columns(2)
    c1.metric("Backups kept", bk["backup_count"])
    c2.metric("Last backup", bk["last_backup_at"] or "none yet")
    if st.button("Create backup now", key="bk_create", type="primary"):
        try:
            sess.api.create_backup()
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())
    if not bk["backups"]:
        st.caption("No backups yet.")
        return
    st.dataframe(pd.DataFrame(bk["backups"]), hide_index=True, width="stretch")
    name = st.selectbox("Backup to restore", [b["name"] for b in bk["backups"]], key="bk_pick")
    st.warning("Restoring replaces the live database. A safety backup of the current file is taken first.")
    typed = st.text_input("Type RESTORE to confirm", key="bk_typed")
    if st.button("Restore selected backup", disabled=typed != "RESTORE", key="bk_restore"):
        try:
            res = sess.api.restore_backup(name)
            st.success(f"Restored {res['restored']}. Safety backup: {res['safety_backup']}")
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())


def _repo_access_tab(sess) -> None:
    section("Repository access", "ADMIN only")
    repo, _ = repo_picker(sess, container=st, key="_acc")
    email = st.text_input("User email", key="acc_email")
    c1, c2 = st.columns(2)
    if c1.button("Grant access", disabled=not (repo and email), key="acc_grant"):
        try:
            sess.api.grant_access(repo, email)
            st.success("Granted.")
        except ApiError as e:
            st.error(e.user_message())
    if c2.button("Revoke access", disabled=not (repo and email), key="acc_revoke"):
        try:
            sess.api.revoke_access(repo, email)
            st.success("Revoked.")
        except ApiError as e:
            st.error(e.user_message())


def _audit_tab(sess) -> None:
    section("Audit log", "ADMIN only")
    try:
        rows = sess.api.audit_log(200)
    except ApiError as e:
        st.error(e.user_message())
        return
    if not rows:
        st.markdown(empty_state("", "No audit entries", "Actions appear here as they happen."), unsafe_allow_html=True)
        return
    st.dataframe(
        pd.DataFrame(rows)[["at", "email", "action", "resource", "outcome", "trace_id"]],
        hide_index=True,
        width="stretch",
    )


def render() -> None:
    sess = bootstrap("Settings", subtitle="Account, providers, display, data, approvals and administration.")
    cfg = sess.api.settings_me()
    cfg["theme"] = cfg.get("theme", "system")
    cfg["density"] = cfg.get("density", "comfortable")
    names = ["Account", "Providers", "GitHub", "Preferences", "Data", "Approvals"]
    if sess.role == "ADMIN":
        names += ["Users & roles", "Backups", "Repository access", "Audit log"]
    t = dict(zip(names, st.tabs(names), strict=True))
    with t["Account"]:
        _account_tab(sess)
    with t["Providers"]:
        _providers_tab(sess, cfg)
    with t["GitHub"]:
        _github_tab(sess, cfg)
    with t["Preferences"]:
        _display_tab(sess, cfg)
    with t["Data"]:
        _data_tab(sess)
    with t["Approvals"]:
        _approvals_tab(sess)
    if sess.role == "ADMIN":
        with t["Users & roles"]:
            _users_tab(sess)
        with t["Backups"]:
            _backups_tab(sess)
        with t["Repository access"]:
            _repo_access_tab(sess)
        with t["Audit log"]:
            _audit_tab(sess)


render()

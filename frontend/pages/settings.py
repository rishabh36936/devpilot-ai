from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError, backend_url


def render() -> None:
    sess = bootstrap("Settings", subtitle="Account, preferences, approvals and access control.")
    tabs = ["Account", "Preferences", "Approvals"] + (
        ["Users & roles", "Repository access", "Audit log"] if sess.role == "ADMIN" else []
    )
    t = dict(zip(tabs, st.tabs(tabs), strict=True))
    with t["Account"]:
        st.write({"email": sess.user["email"], "name": sess.user["name"], "role": sess.role, "backend": backend_url()})
        st.caption(
            "Roles are assigned and enforced by the backend. VIEWER: read/ask · DEVELOPER: connect, index, investigate, review · ADMIN: users, access, audit."
        )
    with t["Preferences"]:
        st.caption(
            "Stored as long-term memory scoped to you (and optionally a repo). Included in agent prompts as unverified user preferences."
        )
        title = st.text_input("Title", placeholder="Answer style", key="pref_title")
        content = st.text_area(
            "Preference",
            placeholder="Prefer concise answers with code first. We use Java 21 and JUnit 5.",
            key="pref_content",
        )
        if st.button(
            "Save preference", type="primary", disabled=not (title.strip() and content.strip()), key="pref_save"
        ):
            try:
                sess.api.add_preference(
                    title.strip(),
                    content.strip(),
                    st.session_state.get("repo", "")
                    if st.checkbox("Only for the selected repository", key="pref_scope")
                    else "",
                )
                st.success("Saved.")
            except ApiError as e:
                st.error(e.user_message())
    with t["Approvals"]:
        st.caption(
            "Write actions proposed by agents appear here. Nothing runs without your approval, and write tools must also be enabled on the server."
        )
        try:
            aps = sess.api.approvals()
        except ApiError as e:
            st.error(e.user_message())
            aps = []
        if not aps:
            st.info("No approval requests.")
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
                if (
                    a["status"] == "approved"
                    and sess.is_at_least("DEVELOPER")
                    and st.button("Execute", key=f"x_{a['id']}")
                ):
                    try:
                        res = sess.api.execute_approval(a["id"])
                        (st.success if res["ok"] else st.error)(res["error"] or "Executed")
                    except ApiError as e:
                        st.error(e.user_message())
    if sess.role == "ADMIN":
        with t["Users & roles"]:
            try:
                users = sess.api.list_users()
                st.dataframe(
                    pd.DataFrame(users)[["email", "name", "role", "is_active"]],
                    hide_index=True,
                    width="stretch",
                )
                u = st.selectbox(
                    "User",
                    [x["id"] for x in users],
                    format_func=lambda i: next(x["email"] for x in users if x["id"] == i),
                    key="adm_user",
                )
                role = st.selectbox("Role", ["VIEWER", "DEVELOPER", "ADMIN"], key="adm_role")
                if st.button("Change role", key="adm_setrole"):
                    sess.api.set_role(u, role)
                    st.success("Updated.")
                    st.rerun()
            except ApiError as e:
                st.error(e.user_message())
        with t["Repository access"]:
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
        with t["Audit log"]:
            try:
                log = sess.api.audit_log(200)
                st.dataframe(
                    pd.DataFrame(log)[["at", "email", "action", "resource", "outcome", "trace_id"]],
                    hide_index=True,
                    width="stretch",
                )
            except ApiError as e:
                st.error(e.user_message())


render()

from __future__ import annotations

import streamlit as st

from frontend.components.chat_stream import render_approvals, run_stream
from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker


def render() -> None:
    sess = bootstrap("Bug Investigation")
    repo, branch = repo_picker(sess)
    st.caption(
        "Describe a defect (and optionally paste a stack trace). Agents analyse the trace, locate the code, check history and similar incidents, "
        "and **suggest** a fix. They never modify your repository."
    )
    desc = st.text_area(
        "What is going wrong?", height=100, key="bug_desc", placeholder="Users get logged out after about 5 minutes…"
    )
    trace = st.text_area(
        "Stack trace (optional)",
        height=180,
        key="bug_trace",
        help="Python, Java or Node traces are parsed and mapped to indexed files.",
    )
    if st.button("Investigate", type="primary", disabled=not (repo and desc.strip()), key="bug_go"):
        out = run_stream(
            sess.api, {"message": desc, "repo": repo, "branch": branch, "mode": "bug", "stack_trace": trace or None}
        )
        render_approvals(sess.api, out["approvals"], sess.is_at_least("DEVELOPER"))
    if not repo:
        st.info("Connect and index a repository first.")
    with st.expander("Previous investigations"):
        try:
            prev = [c for c in sess.api.conversations() if c["kind"] == "bug"][:10]
        except Exception:
            prev = []
        for c in prev:
            st.markdown(f"- **{c['title']}** · `{c['repo_full_name']}` · {c['updated_at'][:16]}")
        if not prev:
            st.caption("None yet.")


render()

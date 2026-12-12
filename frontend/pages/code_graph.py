from __future__ import annotations

import streamlit as st

from frontend.components.code_graph import render_graph
from frontend.components.layout import bootstrap
from frontend.components.repo_onboarding import add_repo_box, index_banner
from frontend.components.repo_picker import repo_picker


def render() -> None:
    sess = bootstrap("Code Graph")
    with st.sidebar:
        add_repo_box(sess, sess.is_at_least("DEVELOPER"))
        repo, branch = repo_picker(sess)
    if not repo:
        st.info("Paste a GitHub URL in the sidebar to generate its dependency graph.")
        return
    index_banner(sess, repo, branch, sess.is_at_least("DEVELOPER"))
    st.caption(f"Who imports whom in **{repo}** (`{branch}`), derived from the index. Hover nodes for details.")
    render_graph(sess, repo, branch, explicit=True)


render()

from __future__ import annotations

import streamlit as st

from frontend.components.code_graph import render_graph, render_symbol_graph
from frontend.components.layout import bootstrap
from frontend.components.repo_onboarding import add_repo_box, index_banner
from frontend.components.repo_picker import repo_picker


def render() -> None:
    sess = bootstrap("Code Graph")
    with st.sidebar:
        add_repo_box(sess, sess.is_at_least("DEVELOPER"))
        repo, branch = repo_picker(sess)
    if not repo:
        st.info("Paste a GitHub URL in the sidebar to generate its code graph.")
        return
    index_banner(sess, repo, branch, sess.is_at_least("DEVELOPER"))
    st.caption(f"Code graph of **{repo}** (`{branch}`): files, classes, interfaces, enums, functions and methods.")
    tab_code, tab_imports = st.tabs(["Code graph", "Import map (packages and files)"])
    with tab_code:
        render_symbol_graph(sess, repo, branch, key="cg_sym")
    with tab_imports:
        render_graph(sess, repo, branch, explicit=True)


render()

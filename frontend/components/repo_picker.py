from __future__ import annotations

import streamlit as st

from frontend.auth.session import Session
from frontend.services.api_client import ApiError


def repo_picker(sess: Session, *, container: object = None, key: str = "") -> tuple[str, str]:
    """Repo + branch selectors persisted in session state. Returns ('', '') when nothing is connected."""
    box = container or st.sidebar
    try:
        repos = sess.api.list_repos()
    except ApiError as e:
        box.error(e.user_message())  # type: ignore[attr-defined]
        return "", ""
    if not repos:
        box.info("No repositories yet. Connect one in **Repository Explorer**.")  # type: ignore[attr-defined]
        return "", ""
    names = [r["full_name"] for r in repos]
    cur = st.session_state.get("repo")
    idx = names.index(cur) if cur in names else 0
    repo = box.selectbox("Repository", names, index=idx, key=f"repo_sel{key}")  # type: ignore[attr-defined]
    st.session_state["repo"] = repo
    default = next(r["default_branch"] for r in repos if r["full_name"] == repo)
    try:
        branches = [b["name"] for b in sess.api.branches(repo)]
    except ApiError as e:
        box.caption(f"Branch list unavailable ({e.message}); using the default branch.")  # type: ignore[attr-defined]
        branches = [default]
    bcur = st.session_state.get("branch_for") == repo and st.session_state.get("branch")
    bidx = branches.index(bcur) if bcur in branches else (branches.index(default) if default in branches else 0)
    branch = box.selectbox("Branch", branches, index=bidx, key=f"branch_sel{key}")  # type: ignore[attr-defined]
    st.session_state["branch"], st.session_state["branch_for"] = branch, repo
    return repo, branch

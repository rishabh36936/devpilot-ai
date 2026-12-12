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
    # A repo requested by another widget (browse box, analyze) wins over the widget's previous value.
    want = st.session_state.pop("repo_want", None)
    cur = want or st.session_state.get("repo")
    if cur and cur not in names:  # opened via browse (public, not connected): keep it selectable
        names = [cur, *names]
    if want:
        st.session_state[f"repo_sel{key}"] = want
    idx = names.index(cur) if cur in names else 0
    repo = box.selectbox("Repository", names, index=idx, key=f"repo_sel{key}")  # type: ignore[attr-defined]
    st.session_state["repo"] = repo
    default = next((r["default_branch"] for r in repos if r["full_name"] == repo), "")
    try:
        branches = [b["name"] for b in sess.api.branches(repo)]
    except ApiError as e:
        box.caption(f"Branch list unavailable ({e.message}); using the default branch.")  # type: ignore[attr-defined]
        branches = [default] if default else ["main"]
    if not branches:
        box.caption("This repository has no branches.")  # type: ignore[attr-defined]
        return repo, ""
    bcur = st.session_state.get("branch_for") == repo and st.session_state.get("branch")
    bidx = branches.index(bcur) if bcur in branches else (branches.index(default) if default in branches else 0)
    # Keyed per repo so switching repositories never carries over a branch that does not exist there.
    branch = box.selectbox("Branch", branches, index=bidx, key=f"branch_sel{key}_{repo}")  # type: ignore[attr-defined]
    st.session_state["branch"], st.session_state["branch_for"] = branch, repo
    return repo, branch

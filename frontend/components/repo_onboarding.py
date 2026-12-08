"""Connect + index a (public) repository from the chat page. All logic goes through the backend API."""

from __future__ import annotations

import re
import time

import streamlit as st

from frontend.services.api_client import ApiClient, ApiError

_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+?)(?:\.git)?(?=[/\s?#)\],.]|$)"
)


def find_repo_in_text(text: str) -> str:
    """First github.com/owner/name mentioned in a chat message ('' if none)."""
    m = _URL_RE.search(text)
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def connect_and_index(api: ApiClient, ref: str, *, timeout_s: int = 900) -> str:
    """Connect `ref` (owner/name or URL), index it unless already up to date, wait for completion.

    Returns the canonical full_name. Raises ApiError on failure. Shows live progress."""
    with st.status(f"Preparing {ref}…", expanded=True) as status:
        repo = api.connect_repo(ref)
        name, branch = repo["full_name"], repo["default_branch"]
        st.write(f"Connected **{name}** (branch `{branch}`)")
        stt = api.index_status(name, branch)
        if stt["indexed_commit"] and not stt["stale"]:
            st.write(f"Already indexed at `{stt['indexed_commit'][:8]}` ({stt['files']} files, {stt['chunks']} chunks)")
        else:
            run = api.start_index(name, branch, "incremental")
            st.write("Indexing started…")
            bar, t0 = st.progress(0.0), time.time()
            while time.time() - t0 < timeout_s:
                time.sleep(2)
                runs = [r for r in api.index_runs(name) if r["id"] == run["id"]]
                r = runs[0] if runs else run
                bar.progress(
                    min(0.99, r["files_indexed"] / max(1, r["files_seen"] or 1)),
                    text=f"{r['files_indexed']} files · {r['chunks_added']} chunks",
                )
                if r["status"] in ("done", "failed"):
                    break
            if r["status"] != "done":
                status.update(label="Indexing did not finish", state="error")
                raise ApiError(500, "index_failed", r.get("error") or f"indexing status: {r['status']}")
            bar.progress(1.0, text="done")
        status.update(label=f"{name} is ready", state="complete", expanded=False)
    st.session_state["repo"] = name
    st.session_state["graph_fresh"] = name
    st.session_state["branch"], st.session_state["branch_for"] = branch, name
    return name


def add_repo_box(sess, can_dev: bool) -> None:
    with st.expander("➕ Add a public repo", expanded=not st.session_state.get("repo")):
        if not can_dev:
            st.caption("Requires the DEVELOPER role.")
            return
        ref = st.text_input(
            "GitHub URL or owner/name", placeholder="https://github.com/pallets/itsdangerous", key="add_repo_ref"
        )
        if st.button("Connect & index", type="primary", disabled=not ref.strip(), key="add_repo_btn"):
            try:
                connect_and_index(sess.api, ref.strip())
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())


def index_banner(sess, repo: str, branch: str, can_dev: bool) -> None:
    """Warn when the selected repo has no index / a stale index, and offer a one-click fix."""
    if not repo:
        return
    try:
        stt = sess.api.index_status(repo, branch)
    except ApiError:
        return
    if not stt["indexed_commit"]:
        msg = f"**{repo}@{branch}** is not indexed yet; answers can't cite code until it is."
    elif stt["stale"]:
        msg = (
            f"Index is at `{stt['indexed_commit'][:8]}` but `{branch}` is at `{stt['head_commit'][:8]}`. "
            "Answers will state the indexed commit."
        )
    else:
        return
    st.warning(msg)
    if can_dev and st.button("Index now", key="index_now"):
        try:
            connect_and_index(sess.api, repo)
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())

"""Connect + index a (public) repository from the chat page. All logic goes through the backend API."""

from __future__ import annotations

import re
import time
from typing import Any

import streamlit as st

from frontend.services.api_client import ApiClient, ApiError

_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+?)(?:\.git)?(?=[/\s?#)\],.]|$)"
)


def find_repo_in_text(text: str) -> str:
    """First github.com/owner/name mentioned in a chat message ('' if none)."""
    m = _URL_RE.search(text)
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def connect_and_index(api: ApiClient, ref: str) -> str:
    """Connect `ref` (owner/name or URL) and start indexing it unless it is already up to date.

    Non-blocking: returns the canonical full_name right away. Progress is shown by render_index_job(),
    which polls in a fragment so the rest of the page stays usable. Raises ApiError on failure."""
    repo = api.connect_repo(ref)
    name, branch = repo["full_name"], repo["default_branch"]
    stt = api.index_status(name, branch)
    st.session_state["repo"] = name
    st.session_state["repo_want"] = name  # the sidebar selectbox keeps its own widget value; repo_picker applies this
    st.session_state["branch"], st.session_state["branch_for"] = branch, name
    if stt["indexed_commit"] and not stt["stale"]:
        st.session_state.pop("index_job", None)
        return name
    run = api.start_index(name, branch, "incremental")
    st.session_state["index_job"] = {"repo": name, "branch": branch, "run_id": run["id"], "started": time.time()}
    return name


@st.fragment(run_every=3)
def _job_fragment(api: ApiClient) -> None:
    job = st.session_state.get("index_job")
    if not job:
        return
    elapsed = int(time.time() - job["started"])
    try:
        runs = [x for x in api.index_runs(job["repo"]) if x["id"] == job["run_id"]]
    except ApiError as e:
        st.warning(f"Lost contact with the backend while indexing ({e.user_message()}). Retrying…")
        return
    r: dict[str, Any] = runs[0] if runs else {"status": "queued", "files_indexed": 0, "files_seen": 0, "chunks_added": 0}
    if r["status"] == "done":
        st.session_state.pop("index_job", None)
        st.toast(f"{job['repo']} is indexed and ready")
        st.rerun(scope="app")
    if r["status"] == "failed":
        st.session_state.pop("index_job", None)
        st.error(f"Indexing {job['repo']} failed: {r.get('error') or 'unknown error'}")
        return
    done, total = r["files_indexed"], max(1, r["files_seen"] or 1)
    st.info(f"Indexing **{job['repo']}** ({job['branch']}) · {elapsed}s elapsed. You can keep using the app.")
    st.progress(min(0.99, done / total), text=f"{done} files · {r['chunks_added']} chunks")


def render_index_job(api: ApiClient) -> None:
    """Show live indexing progress for the job started by connect_and_index (if any)."""
    if st.session_state.get("index_job"):
        _job_fragment(api)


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
    render_index_job(sess.api)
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

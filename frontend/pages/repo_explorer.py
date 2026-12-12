from __future__ import annotations

from collections import Counter

import pandas as pd
import streamlit as st

from frontend.components.citations import lang_of
from frontend.components.code_graph import render_graph
from frontend.components.layout import bootstrap
from frontend.components.repo_onboarding import connect_and_index, find_repo_in_text, render_index_job
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError


def normalize_full_name(text: str) -> str:
    """'owner/name', 'owner/name.git' or a github.com URL -> 'owner/name' ('' if it cannot be parsed)."""
    t = text.strip().rstrip("/")
    if "github.com" in t:
        return find_repo_in_text(t)
    parts = t.split("/")
    return f"{parts[0]}/{parts[1].removesuffix('.git')}" if len(parts) == 2 and all(parts) else ""


@st.fragment(run_every=3)
def _index_progress(api, repo: str, branch: str) -> None:
    try:
        stt = api.index_status(repo, branch)
        runs = api.index_runs(repo)
    except ApiError as e:
        if e.is_forbidden:
            st.caption("Not connected to DevPilot yet, so there is no index history. Index it to start tracking.")
        else:
            st.error(e.user_message())
        return
    running = [r for r in runs if r["status"] == "running"]
    a, b, c, d = st.columns(4)
    a.metric("Indexed commit", (stt["indexed_commit"] or "—")[:8])
    b.metric("Branch head", (stt["head_commit"] or "—")[:8])
    c.metric("Files / chunks", f"{stt['files']} / {stt['chunks']}")
    d.metric(
        "State",
        "indexing…"
        if running
        else ("STALE" if stt["stale"] else ("up to date" if stt["indexed_commit"] else "not indexed")),
    )
    if running:
        r = running[0]
        st.progress(
            min(1.0, r["files_indexed"] / max(1, r["files_seen"] or 1)),
            text=f"{r['files_indexed']} files · {r['chunks_added']} chunks",
        )
    if runs:
        df = pd.DataFrame(runs)[
            [
                "created_at",
                "branch",
                "mode",
                "status",
                "files_indexed",
                "files_removed",
                "chunks_added",
                "commit_sha",
                "error",
            ]
        ]
        df["commit_sha"] = df["commit_sha"].str[:8]
        st.dataframe(df, hide_index=True, width="stretch")


def _analyze_box(sess) -> None:
    """Top-of-page search: paste any public GitHub URL, connect it, index it, and select it."""
    st.subheader("Analyze a GitHub repository")
    st.caption("Paste any public repository URL. DevPilot connects it, indexes the code, and opens it below.")
    if not sess.is_at_least("DEVELOPER"):
        st.info("Analysing repositories requires the DEVELOPER role.")
        return
    with st.form("analyze_form", clear_on_submit=False):
        c1, c2 = st.columns([5, 1])
        ref = c1.text_input(
            "GitHub URL",
            placeholder="https://github.com/pallets/itsdangerous",
            label_visibility="collapsed",
            key="analyze_ref",
        )
        submitted = c2.form_submit_button("Analyze", type="primary", width="stretch")
    if submitted and ref.strip():
        try:
            name = connect_and_index(sess.api, ref.strip())
            st.session_state["repo_want"] = name
            st.toast(f"Connected {name}. Indexing runs in the background.")
        except ApiError as e:
            st.error(e.user_message())


def _summary(sess, repo: str, branch: str, can_dev: bool) -> None:
    """Analysis of the selected repo: index state, languages, top-level tree, and the code graph."""
    try:
        tree = sess.api.tree(repo, branch, "")
    except ApiError as e:
        st.error(e.user_message())
        return
    connected = True
    try:
        stt = sess.api.index_status(repo, branch)
        files = sess.api.indexed_files(repo, branch)
    except ApiError as e:
        if not e.is_forbidden:
            st.error(e.user_message())
            return
        connected, stt, files = False, None, []  # browsable public repo that DevPilot does not track yet
    st.subheader(f"{repo} @ {branch}")
    if not connected:
        st.info(
            "This repository is not connected to DevPilot yet, so it has no index, code graph or chat grounding. "
            "The files below are read straight from GitHub."
        )
        if can_dev and st.button("Connect and index", type="primary", key="summary_connect"):
            try:
                connect_and_index(sess.api, repo)
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())
    else:
        langs = Counter(f["language"] or "other" for f in files)
        state = "not indexed" if not stt["indexed_commit"] else ("stale" if stt["stale"] else "up to date")
        a, b, c, d = st.columns(4)
        a.metric("Indexed files", stt["files"])
        b.metric("Chunks", stt["chunks"])
        c.metric("Languages", len(langs))
        d.metric("Index", state)
        if state != "up to date":
            st.warning("This branch is not fully indexed, so answers and the graph may be incomplete.")
            if can_dev and st.button("Index now", type="primary", key="summary_index"):
                try:
                    connect_and_index(sess.api, repo)
                    st.rerun()
                except ApiError as e:
                    st.error(e.user_message())
        if langs:
            st.caption(" · ".join(f"{k} {v}" for k, v in langs.most_common(8)))
    top = sorted((e for e in tree["entries"] if "/" not in e["path"]), key=lambda e: (e["type"] != "dir", e["path"]))
    st.markdown("**Top-level structure**")
    st.dataframe(
        pd.DataFrame([{"name": e["path"], "type": e["type"], "size": e["size"]} for e in top]),
        hide_index=True,
        width="stretch",
    )
    if tree["truncated"]:
        st.caption("GitHub truncated the tree listing for this repository.")
    st.subheader("Code graph")
    gkey = f"graph_on_{repo}@{branch}"
    if not connected:
        st.info("Connect this repository to build its code graph.")
    elif not files:
        st.info("Index this branch to build its code graph.")
    elif st.session_state.get(gkey) or st.button("Generate graph", key="gen_graph"):
        st.session_state[gkey] = True
        render_graph(sess, repo, branch, key="expl_g")
        if st.button("Hide graph", key="hide_graph"):
            st.session_state[gkey] = False
            st.rerun()
    else:
        st.caption("The graph is built from the index on demand. Generate it to see who imports whom.")


def _cards(sess, repo: str, branch: str, tree_sha: str) -> None:
    """Branch and metadata cards. Metadata can be unavailable, so every field falls back to a dash."""
    try:
        meta = sess.api.metadata(repo)
    except ApiError:
        meta = {}
    a, b, c, d = st.columns(4)
    a.metric("Branch", branch)
    b.metric("Commit", (tree_sha or "-")[:8])
    c.metric("Stars", meta.get("stars", "-"))
    d.metric("Visibility", "private" if meta.get("private") else ("public" if meta else "-"))
    bits = [
        f"default branch `{meta.get('default_branch', '-')}`",
        f"language {meta.get('language') or 'n/a'}",
        f"pushed {(meta.get('pushed_at') or '-')[:10]}",
    ]
    if meta.get("archived"):
        bits.append("archived")
    st.caption(" · ".join(bits))
    if meta.get("description"):
        st.caption(meta["description"])


def _crumbs(path: str) -> None:
    """Breadcrumb: the current folder as a chain of segments (plain text, copyable)."""
    parts = [p for p in path.strip("/").split("/") if p]
    trail = " / ".join(["root", *parts])
    st.markdown(f"**Path:** `{trail}`")


def _tree_listing(tree: dict, path: str, query: str) -> tuple[list[dict], str]:
    """Entries for the current folder, or every match when a search term is given."""
    prefix = path.strip("/")
    depth = prefix.count("/") + 1 if prefix else 0
    q = query.strip().lower()
    if q:
        hits = [e for e in tree["entries"] if e["type"] == "file" and q in e["path"].lower()]
        return sorted(hits, key=lambda e: e["path"])[:300], "search"
    level = [e for e in tree["entries"] if e["path"].count("/") == depth and e["path"].startswith(prefix)]
    return sorted(level, key=lambda e: (e["type"] != "dir", e["path"])), "folder"


def _browse(sess, repo: str, branch: str) -> None:
    """File browser for any repo the token or the public API can read. Works for unconnected public repos."""
    try:
        tree = sess.api.tree(repo, branch, "")
    except ApiError as e:
        st.error(e.user_message())
        return
    _cards(sess, repo, branch, tree.get("commit_sha", ""))
    if tree.get("truncated"):
        st.caption("GitHub truncated the tree listing, so very large folders may be incomplete.")
    dirs = [""] + sorted(e["path"] for e in tree["entries"] if e["type"] == "dir")
    cur = st.session_state.get("browse_path", "")
    path = st.selectbox(
        "Folder",
        dirs,
        index=dirs.index(cur) if cur in dirs else 0,
        format_func=lambda d: d or "(root)",
        key=f"browse_folder_{repo}@{branch}",
    ) or ""
    st.session_state["browse_path"] = path
    query = st.text_input(
        "Search files", key=f"tree_q_{repo}@{branch}", placeholder="filter by path, e.g. test_ or .yml"
    )
    rows, mode = _tree_listing(tree, path, query)
    _crumbs(path)
    left, right = st.columns([2, 3])
    with left:
        st.caption(
            f"{len(rows)} {'match' if mode == 'search' else 'item'}(s)" + (" (max 300)" if len(rows) >= 300 else "")
        )
        st.dataframe(
            pd.DataFrame([{"type": e["type"], "path": e["path"], "size": e["size"]} for e in rows]),
            hide_index=True,
            width="stretch",
            height=420,
        )
    files = [e["path"] for e in rows if e["type"] == "file"]
    with right:
        fsel = st.selectbox(
            "Open file", [""] + files, key=f"file_sel_{repo}@{branch}", format_func=lambda p: p or "(choose a file)"
        )
        if not fsel:
            st.info("Pick a file to view its code with line numbers and syntax highlighting.")
            return
        try:
            f = sess.api.read_file(repo, fsel, branch)
        except ApiError as e:
            st.error(e.user_message())
            return
        if f["skipped"]:
            st.warning(f"Not shown: {f['skipped']}")
            return
        st.caption(f"{f['language'] or 'text'} · {f['size']} bytes · blob {f['sha'][:8]}")
        st.code(f["content"], language=lang_of(fsel), line_numbers=True)
        if f["symbols"]:
            st.markdown("**Symbols**")
            st.dataframe(pd.DataFrame(f["symbols"])[["name", "kind", "start_line"]], hide_index=True, width="stretch")
        if f["imports"]:
            st.markdown("**Imports**")
            st.write(", ".join(f"`{i}`" for i in f["imports"][:25]))


def render() -> None:
    sess = bootstrap("Repository Explorer")
    can_dev = sess.is_at_least("DEVELOPER")
    _analyze_box(sess)
    render_index_job(sess.api)
    if can_dev:
        with st.expander("Pick from repositories visible to the GitHub token"):
            if st.button("Load repositories", key="load_gh"):
                try:
                    st.session_state["gh_repos"] = sess.api.github_repos()
                except ApiError as e:
                    st.error(e.user_message())
            repos = st.session_state.get("gh_repos", [])
            if repos:
                pick = st.selectbox("Repository", [r["full_name"] for r in repos], key="gh_pick")
                if st.button("Analyze selected", type="primary", key="gh_analyze"):
                    try:
                        st.session_state["repo_want"] = connect_and_index(sess.api, pick)
                    except ApiError as e:
                        st.error(e.user_message())
    st.divider()
    with st.form("browse_form", clear_on_submit=True):
        c1, c2 = st.columns([5, 1])
        bref = c1.text_input(
            "Browse a repository without connecting it",
            placeholder="owner/name or https://github.com/owner/name (public repos, or private ones the token can read)",
            key="browse_ref",
        )
        opened = c2.form_submit_button("Open", width="stretch")
    if opened and bref.strip():
        try:
            target = normalize_full_name(bref)
            if not target:
                st.error("Enter owner/name or a github.com repository URL.")
                return
            meta = sess.api.metadata(target)
            st.session_state["repo_want"] = meta["full_name"]
            st.session_state["branch"], st.session_state["branch_for"] = meta["default_branch"], meta["full_name"]
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())
    repo, branch = repo_picker(sess)
    if not repo:
        st.info("Analyze a repository above to see its files, languages, structure and code graph.")
        return
    _summary(sess, repo, branch, can_dev)
    st.divider()
    with st.expander("Browse files", expanded=True):
        _browse(sess, repo, branch)
    with st.expander("Index settings and history"):
        with st.container():
            c1, c2, c3 = st.columns([1, 1, 3])
            if c1.button("Index (incremental)", type="primary", disabled=not can_dev, key="idx_inc"):
                try:
                    sess.api.start_index(repo, branch, "incremental")
                    st.toast("Indexing started")
                except ApiError as e:
                    st.error(e.user_message())
            if c2.button("Full re-index", disabled=not can_dev, key="idx_full"):
                try:
                    sess.api.start_index(repo, branch, "full")
                    st.toast("Full re-index started")
                except ApiError as e:
                    st.error(e.user_message())
            if not can_dev:
                c3.caption("Indexing requires the DEVELOPER role.")
            _index_progress(sess.api, repo, branch)


render()

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.citations import lang_of
from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError


@st.fragment(run_every=3)
def _index_progress(api, repo: str, branch: str) -> None:
    try:
        stt = api.index_status(repo, branch)
        runs = api.index_runs(repo)
    except ApiError as e:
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
        st.dataframe(df, hide_index=True, use_container_width=True)


def render() -> None:
    sess = bootstrap("Repository Explorer")
    can_dev = sess.is_at_least("DEVELOPER")
    tab_conn, tab_browse, tab_index = st.tabs(["Connect", "Browse", "Index"])
    with tab_conn:
        if not can_dev:
            st.info("Connecting repositories requires the DEVELOPER role.")
        else:
            if st.button("Load repositories visible to the GitHub token", key="load_gh"):
                try:
                    st.session_state["gh_repos"] = sess.api.github_repos()
                except ApiError as e:
                    st.error(e.user_message())
            repos = st.session_state.get("gh_repos", [])
            manual = st.text_input(
                "…or enter owner/name (public repos visible to the token also work)",
                placeholder="pallets/itsdangerous",
                key="manual_repo",
            )
            if repos:
                st.dataframe(
                    pd.DataFrame(repos)[["full_name", "language", "private", "default_branch", "pushed_at"]],
                    hide_index=True,
                    use_container_width=True,
                )
                pick = st.selectbox("Repository", [r["full_name"] for r in repos], key="gh_pick")
            else:
                pick = ""
            target = manual.strip() or pick
            if st.button("Connect", type="primary", disabled=not target, key="connect_btn"):
                try:
                    r = sess.api.connect_repo(target)
                    st.success(f"Connected {r['full_name']}. Now index it in the Index tab.")
                    st.session_state["repo"] = r["full_name"]
                except ApiError as e:
                    st.error(e.user_message())
    repo, branch = repo_picker(sess)
    with tab_browse:
        if not repo:
            st.info("Connect a repository first.")
        else:
            path = st.text_input(
                "Directory",
                value=st.session_state.get("browse_path", ""),
                key="browse_dir",
                help="Relative path inside the repository",
            )
            try:
                tree = sess.api.tree(repo, branch, path)
                st.caption(
                    f"commit {tree['commit_sha'][:8]}" + (" · tree truncated by GitHub" if tree["truncated"] else "")
                )
                prefix = path.strip("/")
                depth = prefix.count("/") + 1 if prefix else 0
                level = [e for e in tree["entries"] if e["path"].count("/") == depth]
                st.dataframe(
                    pd.DataFrame(
                        [
                            {"type": e["type"], "path": e["path"], "size": e["size"]}
                            for e in sorted(level, key=lambda e: (e["type"] != "dir", e["path"]))
                        ]
                    ),
                    hide_index=True,
                    use_container_width=True,
                )
                files = [e["path"] for e in tree["entries"] if e["type"] == "file"][:500]
                fsel = st.selectbox("Open file", [""] + files, key="file_sel")
                if fsel:
                    f = sess.api.read_file(repo, fsel, branch)
                    if f["skipped"]:
                        st.warning(f"Not shown: {f['skipped']}")
                    else:
                        c1, c2 = st.columns([3, 1])
                        c1.code(f["content"], language=lang_of(fsel), line_numbers=True)
                        with c2:
                            st.caption(f"{f['language'] or 'text'} · {f['size']} bytes · blob {f['sha'][:8]}")
                            if f["symbols"]:
                                st.markdown("**Symbols**")
                                st.dataframe(
                                    pd.DataFrame(f["symbols"])[["name", "kind", "start_line"]], hide_index=True
                                )
                            if f["imports"]:
                                st.markdown("**Imports**")
                                st.write(", ".join(f"`{i}`" for i in f["imports"][:25]))
            except ApiError as e:
                st.error(e.user_message())
    with tab_index:
        if not repo:
            st.info("Connect a repository first.")
        else:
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

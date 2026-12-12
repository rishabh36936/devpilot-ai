"""RAG Knowledge Base: your documents (upload or URL), indexed repositories, a retrieval playground, and jobs.

Documents are private to the signed-in user; the backend filters every request by owner. The former Documents page
is absorbed here: its upload and library flow lives in the Documents tab.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.layout import bootstrap
from frontend.components.paging import page_items
from frontend.services.api_client import ApiError

UPLOAD_TYPES = ["pdf", "docx", "md", "txt"]
DOC_COLUMNS = ["name", "source", "status", "chunks", "size_bytes", "indexed_at", "error"]


def _documents_tab(sess) -> None:
    writable = sess.is_at_least("DEVELOPER")
    if not writable:
        st.caption("Adding, re-indexing and deleting documents needs the Developer role.")
    else:
        up, url = st.columns(2)
        with up:
            f = st.file_uploader("Upload a file", type=UPLOAD_TYPES, key="kb_me_upload")
            if f is not None and st.button("Index uploaded file", type="primary", key="kb_me_upload_go"):
                try:
                    out = sess.api.my_document_upload(f.name, f.getvalue())
                    st.success(f"{out['name']}: {out['status']} ({out['chunks']} chunks).")
                except ApiError as e:
                    st.error(e.user_message())
        with url:
            link = st.text_input(
                "Or add a document by URL", key="kb_me_url", placeholder="https://example.com/guide.md"
            )
            if st.button("Fetch and index", disabled=not link.strip(), key="kb_me_url_go"):
                try:
                    out = sess.api.my_document_url(link.strip())
                    st.success(f"{out['name']}: {out['status']} ({out['chunks']} chunks).")
                except ApiError as e:
                    st.error(e.user_message())
    try:
        docs = sess.api.my_documents()
    except ApiError as e:
        st.error(e.user_message())
        return
    if not docs:
        st.info("You have no documents yet. Upload a file or add a URL above.")
        return
    df = pd.DataFrame(docs)
    rows = page_items(df[DOC_COLUMNS].to_dict("records"), key="kb_me_docs", page_size=25)
    st.dataframe(pd.DataFrame(rows, columns=DOC_COLUMNS), hide_index=True, width="stretch")
    if writable:
        labels = {f"{d['name']} ({d['status']})": d["id"] for d in docs}
        pick = st.selectbox("Document", list(labels), key="kb_me_pick")
        a, b = st.columns(2)
        if a.button("Re-index", key="kb_me_reindex"):
            try:
                out = sess.api.my_document_retry(labels[pick])
                st.success(f"{out['name']}: {out['status']}.")
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())
        if b.button("Delete", key="kb_me_delete"):
            try:
                out = sess.api.my_document_delete(labels[pick])
                st.success(f"Removed {out['name']} ({out['chunks_removed']} chunks).")
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())


def _playground_tab(sess) -> None:
    q = st.text_input("Query over your documents", key="kb_me_q", placeholder="e.g. what is the refund window?")
    k = st.slider("Chunks to return", 1, 15, 6, key="kb_me_k")
    if not st.button("Search", type="primary", disabled=not q.strip(), key="kb_me_search"):
        return
    try:
        out = sess.api.my_search(q.strip(), k)
    except ApiError as e:
        st.error(e.user_message())
        return
    if out["documents_searched"] == 0:
        st.info("No ready documents to search. Index a document first.")
        return
    if not out["hits"]:
        st.info("No matching chunks. The query shares no terms or meaning with your documents.")
        return
    st.caption(
        f"Searched {out['documents_searched']} ready document(s). Fused score = reciprocal rank of the dense "
        "(embedding) and BM25 (keyword) rankings; a missing rank means that method did not return the chunk."
    )
    for n, h in enumerate(out["hits"], 1):
        where = f"page {h['page']}" if h["page"] else f"chunk {h['chunk_index']}"
        with st.expander(f"[{n}] {h['document']} · {where} · fused {h['fused_score']:.4f}"):
            c1, c2, c3 = st.columns(3)
            c1.metric("Dense score", "n/a" if h["dense_score"] is None else f"{h['dense_score']:.3f}")
            c2.metric("Dense rank", h["dense_rank"] or "not returned")
            c3.metric("BM25 rank", h["bm25_rank"] or "not returned")
            st.caption(f"BM25 score: {h['bm25_score']}" if h["bm25_score"] is not None else "BM25 score: no term match")
            st.write(h["text"])


def _repos_tab(sess) -> None:
    try:
        repos = sess.api.list_repos()
    except ApiError as e:
        st.error(e.user_message())
        return
    if not repos:
        st.info("No repositories are connected. Connect one in Repository Explorer.")
        return
    rows = []
    for r in repos[:20]:
        try:
            runs = sess.api.index_runs(r["full_name"])
        except ApiError:
            runs = None
        latest = runs[0] if runs else None
        rows.append(
            {
                "repository": r["full_name"],
                "branch": r.get("default_branch", ""),
                "last run": latest["status"] if latest else "never indexed",
                "files indexed": latest.get("files_indexed") if latest else None,
                "chunks added": latest.get("chunks_added") if latest else None,
                "finished": latest.get("finished_at") if latest else None,
                "error": (latest.get("error") or "") if latest else "",
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if len(repos) > 20:
        st.caption(f"Showing 20 of {len(repos)} repositories.")
    st.caption("Repository index runs are shown as recorded. A blank count means the run did not record it.")


def _jobs_tab(sess) -> None:
    try:
        docs = sess.api.my_documents()
    except ApiError as e:
        st.error(e.user_message())
        return
    jobs = [d for d in docs if d["status"] in ("queued", "indexing", "failed")]
    if not jobs:
        st.info("No indexing jobs are pending or failed.")
        return
    st.dataframe(pd.DataFrame(jobs)[["name", "status", "error"]], hide_index=True, width="stretch")
    st.caption("Failed documents can be retried from the Documents tab (Re-index). Indexing runs inside the request.")


def render() -> None:
    sess = bootstrap(
        "RAG Knowledge Base",
        subtitle="Your documents, indexed repositories, a retrieval playground and indexing jobs.",
    )
    tab_docs, tab_repos, tab_play, tab_jobs, tab_shared = st.tabs(
        ["Documents", "Repositories", "Retrieval playground", "Jobs", "Shared library"]
    )
    with tab_docs:
        _documents_tab(sess)
    with tab_repos:
        _repos_tab(sess)
    with tab_play:
        _playground_tab(sess)
    with tab_jobs:
        _jobs_tab(sess)
    with tab_shared:
        _shared_tab(sess)


def _shared_tab(sess) -> None:
    st.caption("Shared library: documents loaded by the workspace (Admin). Your private documents are not included.")
    try:
        stats = sess.api.kb_stats()
        docs = sess.api.kb_documents()
    except ApiError as e:
        st.error(e.user_message())
        return
    st.write(f"{stats['documents']} shared documents, {stats['chunks']} chunks.")
    if docs:
        st.dataframe(pd.DataFrame(docs)[["file", "chunks"]], hide_index=True, width="stretch")
    else:
        st.info("The shared library is empty.")


render()

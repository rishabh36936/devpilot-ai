from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.citations import lang_of
from frontend.components.layout import bootstrap
from frontend.components.paging import page_items
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError

MODES = ["hybrid_rerank", "hybrid", "vector", "bm25"]


def render() -> None:
    sess = bootstrap("RAG Knowledge Base", subtitle="Search the index with different retrieval strategies and compare results.")
    repo, branch = repo_picker(sess)
    if not repo:
        return
    try:
        stats = sess.api.rag_stats()
        files = sess.api.indexed_files(repo, branch)
    except ApiError as e:
        st.error(e.user_message())
        return
    a, b, c = st.columns(3)
    a.metric("Vector points (all repos)", stats["points"])
    b.metric("Indexed files (this branch)", len(files))
    c.metric("Qdrant mode", stats["mode"])
    tab_search, tab_compare, tab_files = st.tabs(["Search", "Compare strategies", "Indexed files"])
    with tab_search:
        q = st.text_input("Query", placeholder="e.g. where is the signature expiry checked?", key="kb_q")
        c1, c2, c3 = st.columns(3)
        mode = c1.selectbox("Strategy", MODES, key="kb_mode")
        k = c2.slider("Top-k", 1, 15, 6, key="kb_k")
        rw = c3.toggle("LLM query rewriting", value=False, key="kb_rw")
        if st.button("Search", type="primary", disabled=not q.strip(), key="kb_go"):
            try:
                r = sess.api.rag_search(repo, branch, q, mode, k, rw)
            except ApiError as e:
                st.error(e.user_message())
                return
            st.caption(
                f"class **{r['query_class']}** · queries: {' | '.join(r['queries'])} · timings {r['timings_ms']}"
            )
            (st.success if r["evidence_ok"] else st.warning)(
                "Evidence sufficient" if r["evidence_ok"] else f"Insufficient evidence: {r['evidence_note']}"
            )
            for h in r["hits"]:
                with st.expander(
                    f"[{h['n']}] {h['path']}:{h['start_line']}-{h['end_line']} · {h['symbol'] or h['chunk_type']} · relevance {h['score']:.2f}"
                ):
                    st.caption(
                        f"commit {h['commit_sha'][:8]} · dense rank {h['dense_rank']} · bm25 rank {h['sparse_rank']} · rerank logit {h['rerank_logit']}"
                    )
                    st.code(h["text"], language=lang_of(h["path"]))
    with tab_compare:
        q2 = st.text_input("Query to compare across strategies", key="kb_q2")
        if st.button("Compare", disabled=not q2.strip(), key="kb_cmp"):
            rows, errs = [], []
            for m in MODES:
                try:
                    r = sess.api.rag_search(repo, branch, q2, m, 5, False)
                    rows.append(
                        {
                            "strategy": m,
                            "latency_ms": r["timings_ms"].get("total"),
                            "top files": " · ".join(dict.fromkeys(h["path"] for h in r["hits"]))[:200],
                            "evidence": r["evidence_ok"],
                        }
                    )
                except ApiError as e:
                    errs.append(f"{m}: {e.message}")
            if rows:
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            for msg in errs:
                st.error(msg)
    with tab_files:
        if files:
            df = pd.DataFrame(files)[["path", "language", "chunks", "size", "commit_sha"]]
            df["commit_sha"] = df["commit_sha"].str[:8]
            lang = st.multiselect("Language", sorted(df["language"].unique()), key="kb_lang")
            filtered = df[df["language"].isin(lang)] if lang else df
            rows = page_items(filtered.to_dict("records"), key="kb_files", page_size=100)
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        else:
            st.info("This branch is not indexed yet.")


render()

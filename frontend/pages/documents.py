"""Document knowledge base: upload, manage the library, and ask grounded questions with citations."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.layout import bootstrap
from frontend.components.paging import page_items
from frontend.services.api_client import ApiError

UPLOAD_TYPES = ["pdf", "docx", "md", "txt"]
NOT_FOUND = "I couldn't find this in the knowledge base."


def _library(sess) -> None:
    try:
        docs = sess.api.kb_documents()
    except ApiError as e:
        st.error(e.user_message())
        return
    if not docs:
        st.info("No documents yet. Upload a file above.")
        return
    df = pd.DataFrame(docs)
    cols = [c for c in ["file", "chunks", "pages", "on_disk"] if c in df.columns]
    rows = page_items(df[cols].to_dict("records"), key="kb_docs", page_size=25)
    st.dataframe(pd.DataFrame(rows, columns=cols), hide_index=True, width="stretch")
    if sess.is_at_least("DEVELOPER"):
        name = st.selectbox("Remove a document", [d["file"] for d in docs], key="kb_del_pick")
        if st.button("Delete from knowledge base", key="kb_del_go"):
            try:
                out = sess.api.kb_delete(name)
            except ApiError as e:
                st.error(e.user_message())
                return
            st.success(f"Removed {out['file']} ({out['chunks_removed']} chunks).")
            st.rerun()


def _upload(sess) -> None:
    if not sess.is_at_least("DEVELOPER"):
        st.caption("Uploads need the Developer role.")
        return
    f = st.file_uploader("Add a document", type=UPLOAD_TYPES, key="kb_upload")
    if f is None or not st.button("Index document", type="primary", key="kb_upload_go"):
        return
    try:
        out = sess.api.kb_upload(f.name, f.getvalue())
    except ApiError as e:
        st.error(e.user_message())
        return
    st.success(f"Indexed {out['file']}: {out['chunks']} chunks.")
    st.rerun()


def _ask(sess) -> None:
    question = st.text_input("Ask the knowledge base", key="kb_question", max_chars=2000)
    if not st.button("Ask", type="primary", disabled=not question.strip(), key="kb_ask_go"):
        return
    tools_box = st.container()
    answer_box = st.empty()
    final = None
    try:
        with st.status("Searching the knowledge base...", expanded=False) as status:
            for item in sess.api.kb_ask(question.strip()):
                if item.event == "retrieval":
                    n = len(item.data.get("hits", []))
                    status.update(label=f"Retrieved {n} passages (grounded: {item.data.get('grounded')})")
                elif item.event == "tool_call":
                    tools_box.caption(f"Tool call: {item.data.get('name')} {item.data.get('arguments', {})}")
                elif item.event == "tool_result":
                    ok = "ok" if item.data.get("ok") else "failed"
                    tools_box.caption(f"Tool result: {item.data.get('name')} {ok} in {item.data.get('duration_ms')} ms")
                elif item.event == "final":
                    final = item.data
            status.update(label="Done", state="complete")
    except ApiError as e:
        st.error(e.user_message())
        return
    if final is None:
        st.error("The knowledge base did not return an answer.")
        return
    if final.get("status") == "answered":
        answer_box.markdown(final.get("text", ""))
    else:
        answer_box.info(NOT_FOUND)
    for c in final.get("citations", []):
        where = f"{c['file']}" + (f", page {c['page']}" if c.get("page") else "")
        with st.expander(f"[{c['number']}] {where}"):
            st.write(c.get("snippet", ""))


def render() -> None:
    sess = bootstrap("Documents", subtitle="Upload PDF, DOCX, MD or TXT files and ask questions answered from them.")
    try:
        stats = sess.api.kb_stats()
    except ApiError as e:
        st.error(e.user_message())
        return
    a, b = st.columns(2)
    a.metric("Documents", stats["documents"])
    b.metric("Chunks", stats["chunks"])
    tab_ask, tab_library = st.tabs(["Ask", "Library"])
    with tab_library:
        _upload(sess)
        _library(sess)
    with tab_ask:
        _ask(sess)


render()

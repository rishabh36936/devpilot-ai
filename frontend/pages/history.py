from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.citations import render_citations
from frontend.components.layout import bootstrap
from frontend.components.paging import page_items
from frontend.services.api_client import ApiError


def render() -> None:
    sess = bootstrap("Conversation History", subtitle="Revisit, rename and delete past conversations and memory.")
    tab_c, tab_m = st.tabs(["Conversations", "Long-term memory"])
    with tab_c:
        try:
            # The backend returns the newest 100 by default and caps at 500; ask for the maximum, then page locally.
            convs = sess.api.request("GET", "/chat/conversations", params={"limit": 500})
        except ApiError as e:
            st.error(e.user_message())
            return
        if not convs:
            st.info("No conversations yet.")
        else:
            visible = page_items(convs, key="hist_convs", page_size=25)
            sel = st.selectbox(
                "Conversation",
                [c["id"] for c in visible],
                format_func=lambda i: next(
                    f"{c['title'][:60]} · {c['repo_full_name'] or 'no repo'} · {c['updated_at'][:16]}"
                    for c in visible
                    if c["id"] == i
                ),
                key="hist_sel",
            )
            try:
                d = sess.api.conversation(sel)
            except ApiError as e:
                st.error(e.user_message())
                return
            c1, c2, c3 = st.columns([3, 1, 1])
            new_title = c1.text_input("Title", value=d["title"], key=f"title_{sel}")
            if c2.button("Rename", key="hist_rename") and new_title.strip():
                try:
                    sess.api.rename_conversation(sel, new_title.strip())
                    st.rerun()
                except ApiError as e:
                    st.error(e.user_message())
            if c3.button("Delete", key="hist_del"):
                try:
                    sess.api.delete_conversation(sel)
                    st.rerun()
                except ApiError as e:
                    st.error(e.user_message())
            for m in d["messages"]:
                with st.chat_message(m["role"]):
                    st.markdown(m["content"])
                    render_citations(m["citations"])
            if st.button("Open in chat", key="hist_open"):
                st.session_state.update(
                    conv_id=sel,
                    msgs=[
                        {"role": m["role"], "content": m["content"], "citations": m["citations"], "meta": m["meta"]}
                        for m in d["messages"]
                    ],
                )
                st.switch_page("pages/chat.py")
        with st.expander("Danger zone"):
            confirm = st.checkbox("I understand this permanently deletes ALL my conversations", key="hist_confirm")
            if st.button("Delete all conversations", disabled=not confirm, key="hist_delall"):
                try:
                    sess.api.delete_all_conversations()
                    st.success("Deleted.")
                    st.rerun()
                except ApiError as e:
                    st.error(e.user_message())
    with tab_m:
        st.caption(
            "What DevPilot remembers about you. Memory derived from repository content is marked *derived* and is never treated as verified evidence."
        )
        try:
            mem = sess.api.memories()
        except ApiError as e:
            st.error(e.user_message())
            return
        if mem:
            mem = page_items(mem, key="hist_mem", page_size=25)
            st.dataframe(
                pd.DataFrame(mem)[["kind", "title", "repo_full_name", "trust", "created_at"]],
                hide_index=True,
                width="stretch",
            )
            pick = st.selectbox(
                "Entry",
                [m["id"] for m in mem],
                format_func=lambda i: next(f"{m['kind']}: {m['title'][:60]}" for m in mem if m["id"] == i),
                key="mem_pick",
            )
            st.write(next(m["content"] for m in mem if m["id"] == pick))
            if st.button("Delete this memory", key="mem_del"):
                try:
                    sess.api.delete_memory(pick)
                    st.rerun()
                except ApiError as e:
                    st.error(e.user_message())
            if st.button("Delete ALL my memory", key="mem_delall"):
                try:
                    sess.api.delete_all_memory()
                    st.rerun()
                except ApiError as e:
                    st.error(e.user_message())
        else:
            st.info("No memory stored yet.")


render()

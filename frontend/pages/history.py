from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.citations import render_citations
from frontend.components.layout import bootstrap
from frontend.services.api_client import ApiError
from frontend.styles.theme import empty_state, section, status_pill


def _filters(sess) -> dict[str, str]:
    try:
        repos = sess.api.history_repos()
    except ApiError as e:
        st.error(e.user_message())
        repos = []
    c1, c2 = st.columns([3, 2])
    q = c1.text_input("Search titles and messages", key="hist_q", placeholder="Search your conversations")
    repo = c2.selectbox("Repository", ["", *repos], format_func=lambda r: r or "All repositories", key="hist_repo")
    since = until = ""
    if st.checkbox("Filter by date", key="hist_use_dates"):
        d1, d2 = st.columns(2)
        since = d1.date_input("From", key="hist_from").isoformat()
        until = d2.date_input("To", key="hist_to").isoformat()
    return {"q": q.strip(), "repo": repo, "since": since, "until": until}


def _row(sess, item: dict, selected: str) -> None:
    c1, c2, c3 = st.columns([6, 1, 1])
    prefix = "Pinned: " if item["pinned"] else ""
    kind = "" if item["kind"] == "chat" else f" ({item['kind']})"
    if c1.button(
        f"{prefix}{item['title'][:90]}{kind}",
        key=f"open_{item['id']}",
        width="stretch",
        type="primary" if item["id"] == selected else "secondary",
    ):
        st.session_state["hist_selected"] = item["id"]
        st.rerun()
    if c2.button("Unpin" if item["pinned"] else "Pin", key=f"pin_{item['id']}"):
        try:
            sess.api.history_patch(item["id"], pinned=not item["pinned"])
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())
    if c3.button("Delete", key=f"del_{item['id']}"):
        try:
            sess.api.history_delete(item["id"])
            if st.session_state.get("hist_selected") == item["id"]:
                st.session_state.pop("hist_selected", None)
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())


def _detail(sess, cid: str) -> None:
    try:
        d = sess.api.history_detail(cid)
    except ApiError as e:
        st.error(e.user_message())
        return
    section(d["title"], d["repo_full_name"] or "No repository")
    st.markdown(
        status_pill(d["kind"], "") + status_pill("Pinned", "warn") if d["pinned"] else status_pill(d["kind"], ""),
        unsafe_allow_html=True,
    )
    new_title = st.text_input("Title", value=d["title"], key=f"title_{cid}")
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("Rename", key=f"rename_{cid}", disabled=not new_title.strip() or new_title.strip() == d["title"]):
        try:
            sess.api.history_patch(cid, title=new_title.strip())
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())
    if c2.button("Unpin" if d["pinned"] else "Pin", key=f"pin_d_{cid}"):
        try:
            sess.api.history_patch(cid, pinned=not d["pinned"])
            st.rerun()
        except ApiError as e:
            st.error(e.user_message())
    try:
        c3.download_button(
            "Export Markdown",
            data=sess.api.history_export(cid, "md"),
            file_name=f"{cid}.md",
            mime="text/markdown",
            key=f"exp_md_{cid}",
        )
        c4.download_button(
            "Export JSON",
            data=sess.api.history_export(cid, "json"),
            file_name=f"{cid}.json",
            mime="application/json",
            key=f"exp_json_{cid}",
        )
    except ApiError as e:
        st.error(e.user_message())
    if st.button("Reopen in chat", key=f"reopen_{cid}", type="primary"):
        r = d["reopen"]
        st.session_state.update(
            conv_id=cid,
            conv_title=d["title"],
            msgs=[
                {"role": m["role"], "content": m["content"], "citations": m["citations"], "meta": m["meta"]}
                for m in d["messages"]
            ],
            repo=r["repo"],
            branch=r["branch"],
            chat_mode=r["mode"] if r["mode"] in ("chat", "bug", "review", "ci") else "chat",
        )
        st.switch_page("pages/chat.py")
    for m in d["messages"]:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            render_citations(m["citations"])


def _conversations_tab(sess) -> None:
    filters = _filters(sess)
    try:
        groups = sess.api.history(**filters, grouped=True)
    except ApiError as e:
        st.error(e.user_message())
        return
    if not groups:
        st.markdown(
            empty_state("", "No conversations match", "Clear the filters, or start a chat to build your history."),
            unsafe_allow_html=True,
        )
    selected = st.session_state.get("hist_selected", "")
    for g in groups:
        with st.expander(f"{g['repo']} · {sum(len(d['items']) for d in g['days'])} conversations", expanded=True):
            for day in g["days"]:
                st.caption(day["day"])
                for item in day["items"]:
                    _row(sess, item, selected)
    if selected:
        _detail(sess, selected)
    with st.expander("Danger zone"):
        confirm = st.checkbox("I understand this permanently deletes ALL my conversations", key="hist_confirm")
        if st.button("Delete all conversations", disabled=not confirm, key="hist_delall"):
            try:
                sess.api.delete_all_conversations()
                st.session_state.pop("hist_selected", None)
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())


def _memory_tab(sess) -> None:
    st.caption(
        "What DevPilot remembers about you. Memory derived from repository content is marked derived and is "
        "never treated as verified evidence."
    )
    try:
        mem = sess.api.memories()
    except ApiError as e:
        st.error(e.user_message())
        return
    if not mem:
        st.markdown(
            empty_state("", "No memory stored yet", "Investigations and preferences appear here."),
            unsafe_allow_html=True,
        )
        return
    st.dataframe(
        pd.DataFrame(mem)[["kind", "title", "repo_full_name", "trust", "created_at"]], hide_index=True, width="stretch"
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


def render() -> None:
    sess = bootstrap("Conversation History", subtitle="Search, filter, rename, pin, export and reopen your chats.")
    tab_c, tab_m = st.tabs(["Conversations", "Long-term memory"])
    with tab_c:
        _conversations_tab(sess)
    with tab_m:
        _memory_tab(sess)


render()

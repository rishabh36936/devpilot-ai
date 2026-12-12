from __future__ import annotations

from typing import Any

import streamlit as st

from frontend.components.chat_actions import MODES, conversation_markdown, copy_button, follow_ups
from frontend.components.chat_stream import render_approvals, run_stream
from frontend.components.citations import render_citations
from frontend.components.code_graph import render_graph
from frontend.components.layout import bootstrap
from frontend.components.repo_onboarding import add_repo_box, connect_and_index, find_repo_in_text, index_banner
from frontend.components.repo_picker import repo_picker
from frontend.components.run_chips import render_run_chips
from frontend.services.api_client import ApiError
from frontend.styles.theme import icon_svg


def _load(sess, cid: str) -> None:
    try:
        d = sess.api.conversation(cid)
        st.session_state["conv_id"] = cid
        st.session_state["conv_title"] = d["title"]
        st.session_state["msgs"] = [
            {"role": m["role"], "content": m["content"], "citations": m["citations"], "meta": m["meta"]}
            for m in d["messages"]
        ]
        if d["repo_full_name"]:
            st.session_state["repo"] = d["repo_full_name"]
    except ApiError as e:
        st.error(e.user_message())


def _new_chat() -> None:
    st.session_state.update(conv_id=None, msgs=[], conv_title="")


def _sidebar_history(sess: Any) -> None:
    st.markdown("**History**")
    q = st.text_input("Search", key="conv_search", label_visibility="collapsed", placeholder="Search conversations")
    try:
        convs = sess.api.conversations()
    except ApiError as e:
        st.error(e.user_message())
        return
    if q:
        convs = [c for c in convs if q.lower() in (c["title"] or "").lower()]
    if not convs:
        st.caption("No matches." if q else "No conversations yet.")
    for c in convs[:25]:
        row, menu = st.columns([5, 1])
        title = (c["title"] or "Untitled")[:30]
        active = c["id"] == st.session_state.get("conv_id")
        if row.button(title, key=f"conv_{c['id']}", width="stretch", type="primary" if active else "secondary"):
            _load(sess, c["id"])
            st.rerun()
        with menu.popover("..."):
            new_title = st.text_input("Rename", value=c["title"], key=f"rn_{c['id']}")
            if st.button("Save name", key=f"rns_{c['id']}", width="stretch") and new_title.strip():
                try:
                    sess.api.rename_conversation(c["id"], new_title.strip())
                    if active:
                        st.session_state["conv_title"] = new_title.strip()
                except ApiError as e:
                    st.error(e.user_message())
                st.rerun()
            if st.button("Delete", key=f"del_{c['id']}", width="stretch"):
                try:
                    sess.api.delete_conversation(c["id"])
                except ApiError as e:
                    st.error(e.user_message())
                if active:
                    _new_chat()
                st.rerun()


def _message_actions(m: dict[str, Any], idx: int, is_last: bool) -> None:
    """Copy / feedback / regenerate row under an assistant message."""
    c1, c2, c3, c4, _ = st.columns([1.1, 1.3, 1.6, 1.8, 5])
    with c1:
        copy_button(m["content"], f"m{idx}")
    with c2:
        st.feedback("thumbs", key=f"fb_{st.session_state.get('conv_id')}_{idx}")
    if is_last and c3.button("Regenerate", key=f"regen_{idx}"):
        st.session_state["msgs"].pop()  # drop the answer; re-ask the last user message
        last_user = next((x for x in reversed(st.session_state["msgs"]) if x["role"] == "user"), None)
        if last_user:
            st.session_state["msgs"].remove(last_user)
            st.session_state["retry_prompt"] = last_user["content"]
        st.rerun()
    if is_last and c4.button("Edit & resend", key=f"edit_{idx}"):
        turn = max(0, idx - 1)
        while turn >= 0 and st.session_state["msgs"][turn].get("role") != "user":
            turn -= 1
        if turn >= 0:
            edit_text = st.session_state["msgs"][turn].get("content", "")
            del st.session_state["msgs"][turn : idx + 1]
            st.session_state["retry_prompt"] = edit_text
        st.rerun()


def render() -> None:
    sess = bootstrap(
        "AI Engineering Chat",
        subtitle="Multi-agent answers grounded in your repository, with cited sources and live token tracking.",
    )
    st.session_state.setdefault("msgs", [])
    with st.sidebar:
        add_repo_box(sess, sess.is_at_least("DEVELOPER"))
        repo, branch = repo_picker(sess)
        mode = st.selectbox(
            "Mode",
            list(MODES),
            format_func=lambda k: MODES[k][0],
            key="chat_mode",
            help="Auto lets the supervisor pick agents. Other modes force a specialist workflow.",
        )
        st.caption(MODES[mode][1])
        if st.button("New conversation", width="stretch", key="new_conv", type="primary"):
            _new_chat()
            st.rerun()
        _sidebar_history(sess)
    if not repo:
        st.info(
            "Paste a public GitHub URL in the box on the left (or in your message) to ground answers in the code. "
            "You can still ask general engineering questions."
        )
    index_banner(sess, repo, branch, sess.is_at_least("DEVELOPER"))
    graph_slot = st.empty()
    draws = {"n": 0}

    def draw_graph(r: str, b: str) -> None:
        if not r:
            return
        fresh = st.session_state.pop("graph_fresh", "") == r  # just pasted/connected: show the graph right away
        with graph_slot.container(), st.expander(f"Dependency graph · {r}", expanded=fresh):
            draws["n"] += 1  # unique widget keys: this can draw twice in one run (old repo, then the pasted one)
            try:
                render_graph(sess, r, b, key=f"chat_g{draws['n']}", height=480)
            except Exception:  # a broken graph must not take the whole chat page down with it
                st.caption("The dependency graph is unavailable right now. Chat and citations still work.")

    draw_graph(repo, branch)
    msgs = st.session_state["msgs"]
    for i, m in enumerate(msgs):
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                notes = m.get("notes") or {}
                if notes.get("error"):
                    st.warning(notes["error"])
                for f in notes.get("security") or []:
                    st.warning(f"🛡️ {f}")
                render_citations(m.get("citations", []), scope=f"m{i}")
                render_run_chips(m.get("meta"))
                if notes.get("approvals"):
                    render_approvals(sess.api, notes["approvals"], sess.is_at_least("DEVELOPER"))
                _message_actions(m, i, is_last=i == len(msgs) - 1)
    if msgs and msgs[-1]["role"] == "assistant":
        ups = follow_ups(msgs[-1]["content"], repo)
        cols = st.columns(len(ups))
        for col, text in zip(cols, ups, strict=True):
            if col.button(text, key=f"fu_{len(msgs)}_{text}", width="stretch"):
                st.session_state["retry_prompt"] = text
                st.rerun()
        st.download_button(
            "Export conversation (.md)",
            conversation_markdown(msgs, st.session_state.get("conv_title") or "DevPilot conversation"),
            file_name="devpilot-conversation.md",
            mime="text/markdown",
            key="export_md",
        )
    if not st.session_state["msgs"]:
        name = repo.split("/")[-1] if repo else ""
        if repo:
            starters = [
                ("Summarise this repo", f"Summarise {name}: what it does, its main modules, and how to run it."),
                (
                    "Explain a module",
                    f"Pick the most important module in {name} and explain how it works, with file references.",
                ),
                (
                    "Find where X is handled",
                    f"Find where error handling is implemented in {name} and show the relevant code.",
                ),
                (
                    "Security scan",
                    "Are there any security risks in this codebase? Check dependencies and unsafe patterns.",
                ),
            ]
        else:
            starters = [
                ("What can you do?", "What can you do?"),
                ("Explain a concept", "What is the difference between an interface and an abstract class in Java?"),
                ("How do I connect a repo?", "How do I connect a GitHub repository so you can analyse it?"),
            ]
        st.markdown(
            f"<div class='dp-empty'><div class='big'>{icon_svg('compass', 40)}</div><h3>What are we investigating?</h3>"
            + (
                f"<p>Suggested for <b>{name}</b>. Paste another public GitHub URL in a message to switch repos.</p>"
                if repo
                else "<p>Paste a public GitHub URL in your message to analyse a repo, or ask a general question.</p>"
            )
            + "</div>",
            unsafe_allow_html=True,
        )
        for row_start in range(0, len(starters), 2):  # two per row keeps labels readable at 768 px
            row = starters[row_start : row_start + 2]
            starter_cols = st.columns(2)
            for col, (label, text) in zip(starter_cols, row, strict=False):
                if col.button(label, key=f"starter_{repo}_{label}", width="stretch"):
                    st.session_state["retry_prompt"] = text
                    st.rerun()
    prompt = st.chat_input("Ask about your codebase, a failure, a PR…") or st.session_state.pop("retry_prompt", None)
    if prompt:
        mentioned = find_repo_in_text(prompt)
        if mentioned and mentioned != repo and sess.is_at_least("DEVELOPER"):
            try:  # user pasted a repo URL in the message: connect + index it first, then answer against it
                repo = connect_and_index(sess.api, mentioned)
                branch = st.session_state.get("branch", "")
                draw_graph(repo, branch)  # replace the graph with the one for the repo that was just added
            except ApiError as e:
                st.error(e.user_message())
        st.session_state["last_prompt"] = prompt
        st.session_state["msgs"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            out = run_stream(
                sess.api,
                {
                    "message": prompt,
                    "repo": repo or None,
                    "branch": branch or None,
                    "conversation_id": st.session_state.get("conv_id"),
                    "mode": st.session_state.get("chat_mode", "chat"),
                },
            )
        st.session_state["conv_id"] = out["conversation_id"] or st.session_state.get("conv_id")
        if out["text"]:
            notes = {"error": out["error"], "security": out["security"], "approvals": out["approvals"]}
            st.session_state["msgs"].append(
                {"role": "assistant", "content": out["text"], "citations": out["citations"], "meta": out["meta"], "notes": notes}
            )
            # Always redraw from state, even after a warning or a model error: the action row (Regenerate,
            # Edit & resend, copy), follow-ups, export and the history entry only exist for stored messages.
            st.rerun()
        render_approvals(sess.api, out["approvals"], sess.is_at_least("DEVELOPER"))
        if out["error"] and not out["text"]:
            if st.button("Retry", key="retry_btn"):
                st.session_state["retry_prompt"] = st.session_state["last_prompt"]
                st.session_state["msgs"].pop()
                st.rerun()


render()

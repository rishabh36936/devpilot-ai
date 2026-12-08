from __future__ import annotations

import streamlit as st

from frontend.components.chat_stream import render_approvals, run_stream
from frontend.components.citations import render_citations
from frontend.components.code_graph import render_graph
from frontend.components.layout import bootstrap
from frontend.components.repo_onboarding import add_repo_box, connect_and_index, find_repo_in_text, index_banner
from frontend.components.repo_picker import repo_picker
from frontend.components.run_chips import render_run_chips
from frontend.services.api_client import ApiError


def _load(sess, cid: str) -> None:
    try:
        d = sess.api.conversation(cid)
        st.session_state["conv_id"] = cid
        st.session_state["msgs"] = [
            {"role": m["role"], "content": m["content"], "citations": m["citations"], "meta": m["meta"]}
            for m in d["messages"]
        ]
        if d["repo_full_name"]:
            st.session_state["repo"] = d["repo_full_name"]
    except ApiError as e:
        st.error(e.user_message())


def render() -> None:
    sess = bootstrap(
        "AI Engineering Chat",
        subtitle="Multi-agent answers grounded in your repository, with cited sources and live token tracking.",
    )
    st.session_state.setdefault("msgs", [])
    with st.sidebar:
        add_repo_box(sess, sess.is_at_least("DEVELOPER"))
        repo, branch = repo_picker(sess)
        if st.button("➕ New conversation", use_container_width=True, key="new_conv"):
            st.session_state.update(conv_id=None, msgs=[])
            st.rerun()
        st.markdown("**History**")
        try:
            convs = sess.api.conversations()[:12]
        except ApiError as e:
            convs = []
            st.error(e.user_message())
        for c in convs:
            if st.button(c["title"][:34] or "Untitled", key=f"conv_{c['id']}", use_container_width=True):
                _load(sess, c["id"])
                st.rerun()
        if not convs:
            st.caption("No conversations yet.")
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
        with graph_slot.container(), st.expander(f"🕸️ Dependency graph · {r}", expanded=fresh):
            draws["n"] += 1  # unique widget keys: this can draw twice in one run (old repo, then the pasted one)
            render_graph(sess, r, b, key=f"chat_g{draws['n']}", height=480)

    draw_graph(repo, branch)
    for m in st.session_state["msgs"]:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                render_citations(m.get("citations", []))
                render_run_chips(m.get("meta"))
    if not st.session_state["msgs"]:
        starters = (
            [
                (
                    "🗺️ Map the architecture",
                    "Give me a short architecture overview: main modules and how they depend on each other.",
                ),
                (
                    "📍 Where is it used?",
                    f"Where is the main entry point of {repo.split('/')[-1]} and what does it do?",
                ),
                (
                    "🔒 Security scan",
                    "Are there any security risks in this codebase? Check dependencies and unsafe patterns.",
                ),
                ("🧪 Suggest tests", "Which parts of this codebase lack tests, and what tests should I write first?"),
            ]
            if repo
            else [
                ("👋 What can you do?", "What can you do?"),
                ("☕ Explain a concept", "What is the difference between an interface and an abstract class in Java?"),
                ("🔗 How do I connect a repo?", "How do I connect a GitHub repository so you can analyse it?"),
            ]
        )
        st.markdown(
            "<div class='dp-empty'><div class='big'>🧭</div><h3>What are we investigating?</h3>"
            "<p>Quick questions are answered instantly on the fast tier; deep analysis spins up specialist agents.</p></div>",
            unsafe_allow_html=True,
        )
        cols = st.columns(len(starters))
        for col, (label, text) in zip(cols, starters, strict=True):
            if col.button(label, key=f"starter_{label}", use_container_width=True):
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
                },
            )
        st.session_state["conv_id"] = out["conversation_id"] or st.session_state.get("conv_id")
        if out["text"]:
            st.session_state["msgs"].append(
                {"role": "assistant", "content": out["text"], "citations": out["citations"], "meta": out["meta"]}
            )
        render_approvals(sess.api, out["approvals"], sess.is_at_least("DEVELOPER"))
        if out["error"] and not out["text"]:
            if st.button("🔁 Retry", key="retry_btn"):
                st.session_state["retry_prompt"] = st.session_state["last_prompt"]
                st.session_state["msgs"].pop()
                st.rerun()


render()

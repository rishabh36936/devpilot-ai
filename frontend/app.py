"""DevPilot AI — Streamlit entrypoint. Navigation only; every page calls the backend via services/."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="DevPilot AI", page_icon="🧭", layout="wide")
_LOGO = Path(__file__).resolve().parent / "assets" / "logo.svg"
if _LOGO.exists():
    st.logo(str(_LOGO), size="large")

PAGES = [
    st.Page("pages/overview.py", title="Overview", icon="🏠", default=True),
    st.Page("pages/chat.py", title="AI Engineering Chat", icon="💬"),
    st.Page("pages/repo_explorer.py", title="Repository Explorer", icon="📁"),
    st.Page("pages/code_graph.py", title="Code Graph", icon="🕸️"),
    st.Page("pages/knowledge_base.py", title="RAG Knowledge Base", icon="📚"),
    st.Page("pages/documents.py", title="Documents", icon="📄"),
    st.Page("pages/bug_investigation.py", title="Bug Investigation", icon="🐞"),
    st.Page("pages/code_review.py", title="Code Review", icon="🔍"),
    st.Page("pages/cicd.py", title="CI/CD Intelligence", icon="🚦"),
    st.Page("pages/mcp_tools.py", title="MCP Tools", icon="🧰"),
    st.Page("pages/usage.py", title="Usage & Cost", icon="📊"),
    st.Page("pages/history.py", title="Conversation History", icon="🕘"),
    st.Page("pages/settings.py", title="Settings", icon="⚙️"),
]
st.navigation(PAGES).run()

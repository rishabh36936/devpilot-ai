"""DevPilot AI — Streamlit entrypoint. Navigation only; every page calls the backend via services/."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

from frontend.auth.session import is_signed_in  # noqa: E402
from frontend.components.layout import sidebar_nav  # noqa: E402
from frontend.styles.theme import apply_theme  # noqa: E402

_ASSETS = Path(__file__).resolve().parent / "assets"
_MARK = _ASSETS / "logo-mark.svg"

st.set_page_config(page_title="DevPilot AI", page_icon=str(_MARK) if _MARK.exists() else "🧭", layout="wide")

# Material Symbols per page title (they render without an emoji font, unlike the emoji icons on st.Page).
_ICONS = {
    "Overview": ":material/home:",
    "AI Engineering Chat": ":material/forum:",
    "Repository Explorer": ":material/folder_open:",
    "Code Graph": ":material/account_tree:",
    "RAG Knowledge Base": ":material/menu_book:",
    "Documents": ":material/description:",
    "Bug Investigation": ":material/bug_report:",
    "Code Review": ":material/rate_review:",
    "CI/CD Intelligence": ":material/rocket_launch:",
    "MCP Tools": ":material/build:",
    "Usage & Cost": ":material/bar_chart:",
    "Conversation History": ":material/history:",
    "Settings": ":material/settings:",
}

# Page list (same routes and groups as before).
PAGES = {
    "Workspace": [
        st.Page("pages/overview.py", title="Overview", icon=_ICONS["Overview"], default=True),
        st.Page("pages/chat.py", title="AI Engineering Chat", icon=_ICONS["AI Engineering Chat"]),
        st.Page("pages/repo_explorer.py", title="Repository Explorer", icon=_ICONS["Repository Explorer"]),
        st.Page("pages/code_graph.py", title="Code Graph", icon=_ICONS["Code Graph"]),
        st.Page("pages/knowledge_base.py", title="RAG Knowledge Base", icon=_ICONS["RAG Knowledge Base"]),
        st.Page("pages/documents.py", title="Documents", icon=_ICONS["Documents"]),
    ],
    "Engineering": [
        st.Page("pages/bug_investigation.py", title="Bug Investigation", icon=_ICONS["Bug Investigation"]),
        st.Page("pages/code_review.py", title="Code Review", icon=_ICONS["Code Review"]),
        st.Page("pages/cicd.py", title="CI/CD Intelligence", icon=_ICONS["CI/CD Intelligence"]),
        st.Page("pages/mcp_tools.py", title="MCP Tools", icon=_ICONS["MCP Tools"]),
    ],
    "Account": [
        st.Page("pages/usage.py", title="Usage & Cost", icon=_ICONS["Usage & Cost"]),
        st.Page("pages/history.py", title="Conversation History", icon=_ICONS["Conversation History"]),
        st.Page("pages/settings.py", title="Settings", icon=_ICONS["Settings"]),
    ],
}
def _current_path() -> str:
    """URL path of the current request without slashes ('' for the default page)."""
    try:
        return urlparse(str(st.context.url)).path.strip("/")
    except Exception:
        return ""


apply_theme()
nav = st.navigation(PAGES, position="hidden")
if is_signed_in():
    sidebar_nav(PAGES, _ICONS, _current_path())
else:  # the sign-in screen is full width; the navigation only makes sense after sign-in
    st.markdown("<style>section[data-testid='stSidebar'] { display:none !important; } .block-container { max-width:100%; }</style>", unsafe_allow_html=True)
nav.run()

"""AppTest for EVERY page against a REAL backend (uvicorn subprocess, dev auth). No mocked HTTP."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
PAGES = {
    "overview": "Overview",
    "chat": "AI Engineering Chat",
    "repo_explorer": "Repository Explorer",
    "knowledge_base": "RAG Knowledge Base",
    "documents": "Documents",
    "bug_investigation": "Bug Investigation",
    "code_review": "Code Review",
    "cicd": "CI/CD Intelligence",
    "mcp_tools": "MCP Tools",
    "usage": "Usage & Cost",
    "history": "Conversation History",
    "settings": "Settings",
}


def page(name: str) -> AppTest:
    return AppTest.from_file(str(ROOT / f"frontend/pages/{name}.py"), default_timeout=45)


def login(at: AppTest, email: str, role: str) -> AppTest:
    at.run()
    assert not at.exception, at.exception
    at.text_input[0].set_value(email)
    at.selectbox[0].set_value(role)
    at.button[0].click()
    at.run()
    return at


def titles(at: AppTest) -> list[str]:
    return [t.value for t in at.title]


@pytest.mark.parametrize("name", PAGES)
def test_unauthenticated_shows_login_not_content(frontend_env, name):
    at = page(name)
    at.run()
    assert not at.exception, at.exception
    assert any("DEV AUTH MODE" in w.value for w in at.warning)  # dev mode is loud (st.warning banner)
    assert not titles(at)  # no page content before login


@pytest.mark.parametrize("name,title", PAGES.items())
@pytest.mark.parametrize("role", ["ADMIN", "DEVELOPER", "VIEWER"])
def test_every_page_renders_for_every_role_without_exceptions(frontend_env, name, title, role):
    at = login(page(name), f"{role.lower()}-{name}@example.com", role)
    assert not at.exception, [e.value for e in at.exception]
    assert title in titles(at)
    assert not [e.value for e in at.error if "Cannot reach" in e.value or "Traceback" in e.value]


def test_role_based_ui_settings_tabs(frontend_env):
    admin = login(
        page("settings"), "admin@example.com", "VIEWER"
    )  # ADMIN_EMAILS bootstrap -> backend makes this user ADMIN
    labels = [t.label for t in admin.tabs]
    assert {"Users & roles", "Repository access", "Audit log"} <= set(labels)
    viewer = login(page("settings"), "plain-viewer@example.com", "VIEWER")
    assert not {"Users & roles", "Audit log"} & {t.label for t in viewer.tabs}
    assert {"Account", "Preferences", "Approvals"} <= {t.label for t in viewer.tabs}


def test_viewer_cannot_use_developer_controls(frontend_env):
    v = login(page("repo_explorer"), "v-repo@example.com", "VIEWER")
    assert any("DEVELOPER role" in i.value for i in v.info)
    c = login(page("cicd"), "v-ci@example.com", "VIEWER")
    assert not c.exception
    m = login(page("mcp_tools"), "v-mcp@example.com", "VIEWER")
    assert not m.exception


def test_key_widgets_present(frontend_env):
    chat = login(page("chat"), "w-chat@example.com", "DEVELOPER")
    assert chat.chat_input and any(b.label == "New conversation" for b in chat.sidebar.button)
    bug = login(page("bug_investigation"), "w-bug@example.com", "DEVELOPER")
    assert {t.label for t in bug.text_area} >= {"What is going wrong?", "Stack trace (optional)"}
    assert any(b.label == "Investigate" and b.disabled for b in bug.button)  # disabled until repo + description exist
    hist = login(page("history"), "w-hist@example.com", "DEVELOPER")
    assert {t.label for t in hist.tabs} == {"Conversations", "Long-term memory"}


def test_preference_roundtrip_through_real_backend(frontend_env):
    at = login(page("settings"), "pref@example.com", "DEVELOPER")
    at.text_input(key="pref_title").set_value("Style")
    at.text_area(key="pref_content").set_value("Be terse.")
    at.run()  # the save button is disabled until both fields are filled
    at.button(key="pref_save").click()
    at.run()
    assert not at.exception and any("Saved" in s.value for s in at.success)
    h = httpx.post(
        f"{frontend_env}/api/v1/auth/dev-login", json={"email": "pref@example.com", "role": "DEVELOPER"}
    ).json()["access_token"]
    mem = httpx.get(f"{frontend_env}/api/v1/memory", headers={"Authorization": f"Bearer {h}"}).json()
    assert any(m["title"] == "Style" and m["trust"] == "user" for m in mem)


def test_backend_down_renders_error_state_not_crash(monkeypatch):
    monkeypatch.setenv("BACKEND_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("FRONTEND_AUTH_MODE", "dev")
    at = page("overview")
    at.session_state["dev_token"] = "whatever"
    at.run()
    assert not at.exception
    assert any("Cannot reach the backend" in e.value for e in at.error)


def test_expired_session_returns_to_login(frontend_env):
    at = page("overview")
    at.session_state["dev_token"] = "not-a-valid-token"
    at.run()
    assert not at.exception
    assert any("not valid" in w.value for w in at.warning) and "dev_token" not in at.session_state


def test_main_app_boots_with_navigation(frontend_env):
    at = AppTest.from_file(str(ROOT / "frontend/app.py"), default_timeout=45)
    at.run()
    assert not at.exception

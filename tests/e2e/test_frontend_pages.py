from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
PAGES = ["frontend/pages/overview.py"]


def _login(at: AppTest, email: str, role: str) -> AppTest:
    at.run(timeout=30)
    assert not at.exception, at.exception
    at.text_input[0].set_value(email)
    at.selectbox[0].set_value(role)
    at.button[0].click()
    at.run(timeout=30)
    return at


@pytest.mark.parametrize("page", PAGES)
def test_page_requires_login_then_renders(frontend_env, page):
    at = AppTest.from_file(str(ROOT / page), default_timeout=30)
    at.run()
    assert not at.exception
    assert any("DEV AUTH MODE" in e.value for e in at.error)  # loud dev banner
    _login(at, "dev@example.com", "DEVELOPER")
    assert not at.exception, at.exception
    assert any("Overview" in t.value for t in at.title)
    assert at.metric


def test_main_app_boots(frontend_env):
    at = AppTest.from_file(str(ROOT / "frontend/app.py"), default_timeout=30)
    at.run()
    assert not at.exception


def test_backend_down_renders_error_state(monkeypatch):
    monkeypatch.setenv("BACKEND_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("FRONTEND_AUTH_MODE", "dev")
    at = AppTest.from_file(str(ROOT / "frontend/pages/overview.py"), default_timeout=30)
    at.session_state["dev_token"] = "whatever"
    at.run()
    assert not at.exception
    assert any("Cannot reach the backend" in e.value for e in at.error)

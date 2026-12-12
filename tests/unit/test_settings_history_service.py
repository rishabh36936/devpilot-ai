"""Unit tests for the settings and history service (no HTTP, no network)."""

from __future__ import annotations

import pytest

from backend.core.config import Settings
from backend.core.errors import UpstreamError
from backend.services import settings_history as svc


def _settings(**overrides) -> Settings:
    base = {
        "devpilot_env": "development",
        "auth_mode": "dev",
        "dev_auth_secret": "dev-secret-0123456789-abcdefghijklmnop",
        "database_url": "sqlite+aiosqlite:////tmp/unit-settings-history.db",
        "openrouter_api_key": "",
        "groq_api_key": "",
        "llm_model": "nvidia/free-a:free",
        "llm_fallback_models": "nvidia/free-b:free",
        "groq_models": "llama-x,llama-y",
    }
    base.update(overrides)
    return Settings(**base)


def test_secret_round_trip_and_ciphertext_hides_plaintext() -> None:
    s = _settings()
    enc = svc.encrypt_secret(s, "ghp_exampleexampleexample123456")
    assert "ghp_exampleexample" not in enc
    assert svc.decrypt_secret(s, enc) == "ghp_exampleexampleexample123456"


def test_secret_cannot_be_decrypted_with_another_server_key() -> None:
    enc = svc.encrypt_secret(_settings(), "ghp_token_value_0123456789")
    other = _settings(internal_signing_key="another-internal-signing-key-0123456789xyz")
    with pytest.raises(UpstreamError):
        svc.decrypt_secret(other, enc)


def test_token_status_never_contains_the_token() -> None:
    class Row:
        github_token_enc = "gAAAA-ciphertext"
        github_token_set_at = None

    status = svc.github_token_status(Row())
    assert status == {"set": True, "set_at": None}
    assert "ciphertext" not in str(status)
    assert svc.github_token_status(None) == {"set": False, "set_at": None}


def test_model_order_is_openrouter_free_first_then_groq() -> None:
    order = svc.model_preference(_settings())
    providers = [m["provider"] for m in order]
    assert providers == sorted(providers, key=lambda p: p != "openrouter")  # all openrouter before groq
    assert order[0] == {"provider": "openrouter", "model": "nvidia/free-a:free"}
    assert order[-1] == {"provider": "groq", "model": "llama-y"}


def test_provider_status_reports_configured_flags_without_keys() -> None:
    s = _settings(openrouter_api_key="placeholder-openrouter-value", groq_api_key="placeholder-groq-value")
    status = svc.provider_status(s)
    assert status["openrouter"]["configured"] is True
    assert status["groq"]["configured"] is True
    assert "placeholder" not in str(status)


async def test_unconfigured_provider_test_makes_no_network_call() -> None:
    result = await svc.test_provider(_settings(), "groq")
    assert result["status"] == "not_configured"
    assert result["latency_ms"] == 0


def test_like_pattern_escapes_wildcards() -> None:
    assert svc._like_pattern("100%_x") == "%100\\%\\_x%"


def test_group_by_repo_and_date_orders_newest_first() -> None:
    items = [
        {"repo_full_name": "acme/web", "updated_at": "2026-12-10T10:00:00+00:00", "id": "1"},
        {"repo_full_name": "acme/web", "updated_at": "2026-12-11T10:00:00+00:00", "id": "2"},
        {"repo_full_name": "", "updated_at": "2026-12-09T10:00:00+00:00", "id": "3"},
    ]
    groups = svc.group_by_repo_and_date(items)
    assert [g["repo"] for g in groups] == ["acme/web", "No repository"]
    assert [d["day"] for d in groups[0]["days"]] == ["2026-12-11", "2026-12-10"]


def test_backup_name_pattern_rejects_path_traversal() -> None:
    assert svc.BACKUP_NAME.match("devpilot-20261212-101010.db")
    assert not svc.BACKUP_NAME.match("../devpilot-20261212-101010.db")
    assert not svc.BACKUP_NAME.match("devpilot-20261212-101010.db.bak")

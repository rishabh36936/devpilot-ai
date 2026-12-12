from __future__ import annotations

import pytest

from frontend.components.overview_helpers import (
    PAGE_SHORTCUTS,
    QUICK_ACTIONS,
    ci_success_rate,
    health_pills,
    index_state,
    parse_repo_ref,
    quick_action_page,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://github.com/pallets/flask", "pallets/flask"),
        ("https://github.com/pallets/flask.git", "pallets/flask"),
        ("github.com/pallets/flask/tree/main", "pallets/flask"),
        ("pallets/flask", "pallets/flask"),
        ("  pallets/flask/  ", "pallets/flask"),
        ("", ""),
        ("   ", ""),
        ("just-a-word", ""),
        ("a/b/c/d", ""),
    ],
)
def test_parse_repo_ref(text: str, expected: str) -> None:
    assert parse_repo_ref(text) == expected


def test_ci_success_rate_ignores_in_progress_runs() -> None:
    runs = [
        {"conclusion": "success"},
        {"conclusion": "failure"},
        {"conclusion": None, "status": "in_progress"},
        {"conclusion": "success"},
    ]
    assert ci_success_rate(runs) == (2, 3, pytest.approx(2 / 3))


def test_ci_success_rate_no_completed_runs() -> None:
    assert ci_success_rate([]) == (0, 0, None)
    assert ci_success_rate([{"conclusion": None}]) == (0, 0, None)


def test_index_state() -> None:
    assert index_state({"indexed_commit": "", "stale": False}) == ("not indexed", "bad")
    assert index_state({"indexed_commit": "abc", "stale": True}) == ("stale", "warn")
    assert index_state({"indexed_commit": "abc", "stale": False}) == ("up to date", "ok")


def test_health_pills_maps_status_and_checks() -> None:
    rows = health_pills(
        {
            "status": "degraded",
            "checks": {"database": "ok", "openrouter_key": "missing", "github_token": "error: X", "qdrant": "ok"},
        }
    )
    assert rows == [
        ("backend", "degraded", "warn"),
        ("database", "ok", "ok"),
        ("openrouter_key", "missing", "warn"),
        ("github_token", "error: X", "bad"),
        ("qdrant", "ok", "ok"),
    ]


def test_health_pills_unknown_payload() -> None:
    assert health_pills({}) == [("backend", "unknown", "bad")]


def test_quick_actions_target_existing_pages() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "frontend"
    for key in QUICK_ACTIONS:
        assert (root / quick_action_page(key)).exists(), key
    for _label, path in PAGE_SHORTCUTS:
        assert (root / path).exists(), path


def test_quick_action_page_unknown_raises() -> None:
    with pytest.raises(KeyError):
        quick_action_page("deploy")

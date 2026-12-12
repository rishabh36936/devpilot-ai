from backend.agents.synthesizer import _extractive_fallback
from backend.integrations.llm.openrouter import _model_unusable


def test_daily_free_quota_is_not_retried() -> None:
    assert _model_unusable("429: Rate limit exceeded: free-models-per-day. Add 10 credits")
    assert _model_unusable("No endpoints found for model x")
    assert not _model_unusable("429: temporarily rate-limited upstream")


def test_extractive_fallback_cites_repo_and_web_sources() -> None:
    ev = [
        {"n": 1, "repo": "o/r", "path": "src/a.py", "start_line": 3, "end_line": 9, "symbol": "f", "text": "def f(): pass"},
        {"n": 2, "repo": "o/r", "path": "https://x.dev", "chunk_type": "web", "symbol": "Docs", "text": "hello"},
        {"n": 3, "repo": "o/r", "path": "empty.py", "text": "   "},
    ]
    out = _extractive_fallback(ev)
    assert "**[1]** `src/a.py:3-9`" in out and "def f(): pass" in out
    assert "**[2]** Docs" in out
    assert "[3]" not in out
    assert _extractive_fallback([]) == ""

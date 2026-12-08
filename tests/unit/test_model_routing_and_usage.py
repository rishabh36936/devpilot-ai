"""Model-tier routing, pricing and per-run / summary token accounting."""

from __future__ import annotations

import pytest

from backend.core.config import Settings
from backend.core.model_routing import classify
from backend.core.pricing import cost_usd, tier_of
from backend.database.session import create_all, dispose_engine, init_engine, session_scope
from backend.models.tables import LLMUsage
from backend.services import usage as usage_svc


@pytest.mark.parametrize(
    "task,has_repo,mode,tier",
    [
        ("hi", False, "chat", "simple"),
        ("Thanks!", True, "chat", "simple"),
        ("What is a Java interface?", False, "chat", "simple"),
        ("Where is XStream used?", True, "chat", "lookup"),
        ("Which file defines the Article class?", True, "chat", "lookup"),
        ("Why does the build fail on main?", True, "chat", "standard"),
        ("Review this PR and suggest a refactor", False, "chat", "standard"),
        ("Explain this:\n```java\nclass A{}\n```", False, "chat", "standard"),
        ("hi", True, "bug", "standard"),  # workflow modes always get the full stack
        ("x" * 500, False, "chat", "standard"),
    ],
)
def test_classify(task: str, has_repo: bool, mode: str, tier: str) -> None:
    assert classify(task, has_repo=has_repo, mode=mode).tier == tier


def test_pricing_and_tiers() -> None:
    s = Settings()
    assert cost_usd("nvidia/x:free", 1_000_000, 1_000_000) == 0.0
    assert cost_usd("openai/gpt-oss-20b", 1_000_000, 1_000_000) == pytest.approx(0.16)
    assert tier_of(s.llm_fast_model, s) == "fast"
    assert tier_of(s.llm_model, s) == "standard"


@pytest.mark.asyncio
async def test_run_and_summary_usage(tmp_path) -> None:
    init_engine(f"sqlite+aiosqlite:///{tmp_path}/u.db")
    await create_all()
    s = Settings()
    try:
        async with session_scope() as db:
            db.add_all(
                [
                    LLMUsage(
                        user_id="u1",
                        model=s.llm_fast_model,
                        purpose="route",
                        prompt_tokens=100,
                        completion_tokens=20,
                        trace_id="t1",
                    ),
                    LLMUsage(
                        user_id="u1",
                        model=s.llm_model,
                        purpose="agent:bug",
                        prompt_tokens=900,
                        completion_tokens=100,
                        trace_id="t1",
                    ),
                    LLMUsage(
                        user_id="u2",
                        model=s.llm_model,
                        purpose="answer",
                        prompt_tokens=50,
                        completion_tokens=50,
                        trace_id="t2",
                        ok=False,
                    ),
                ]
            )
        async with session_scope() as db:
            run = await usage_svc.run_usage(db, s, "t1")
            assert run["total_tokens"] == 1120 and run["calls"] == 2
            assert run["by_tier"]["fast"]["total_tokens"] == 120
            mine = await usage_svc.summary(db, s, user_id="u1")
            assert mine["total"]["total_tokens"] == 1120 and mine["scope"] == "user"
            assert mine["fast_share"] == pytest.approx(120 / 1120, abs=1e-3)
            everyone = await usage_svc.summary(db, s, user_id=None)
            assert everyone["total"]["calls"] == 3 and everyone["success_rate"] == pytest.approx(2 / 3, abs=1e-3)
            assert {p["purpose"] for p in everyone["by_purpose"]} == {"route", "agent", "answer"}
    finally:
        await dispose_engine()

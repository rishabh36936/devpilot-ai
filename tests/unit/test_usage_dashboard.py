"""Usage dashboard aggregation over real llm_usage rows: totals, fallbacks, 429s, latency, per-user split, free tier."""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import delete

from backend.core.config import get_settings
from backend.database.session import session_scope
from backend.models.tables import LLMUsage
from backend.services import usage as usage_svc


@pytest_asyncio.fixture
async def rows(app):
    async with session_scope() as db:
        await db.execute(delete(LLMUsage))
        db.add_all(
            [
                LLMUsage(
                    user_id="u1",
                    model="openai/gpt-oss-20b:free",
                    prompt_tokens=100,
                    completion_tokens=50,
                    latency_ms=100,
                    ok=True,
                    retries=0,
                    provider="openrouter",
                    fallback=False,
                    rate_limited=0,
                ),
                LLMUsage(
                    user_id="u1",
                    model="openai/gpt-oss-20b:free",
                    prompt_tokens=10,
                    completion_tokens=5,
                    latency_ms=900,
                    ok=False,
                    retries=1,
                    provider="openrouter",
                    fallback=True,
                    rate_limited=2,
                ),
                LLMUsage(
                    user_id="u2",
                    model="deepseek/deepseek-v4.1-flash-1017",
                    prompt_tokens=1_000_000,
                    completion_tokens=0,
                    latency_ms=300,
                    ok=True,
                    retries=0,
                    provider="openrouter",
                    fallback=False,
                    rate_limited=0,
                ),
            ]
        )
    yield


async def test_totals_errors_fallbacks_and_rate_limits(rows):
    async with session_scope() as db:
        out = await usage_svc.dashboard(db, get_settings(), user_id=None, days=7)
    assert out["scope"] == "all"
    assert out["total"]["calls"] == 3
    assert out["total"]["total_tokens"] == 100 + 50 + 10 + 5 + 1_000_000
    assert out["errors"] == 1
    assert out["fallbacks"] == 1
    assert out["rate_limit_hits"] == 2
    assert out["latency_ms"]["avg"] == (100 + 900 + 300) // 3
    assert out["latency_ms"]["p95"] == 900


async def test_free_models_cost_zero_and_paid_model_has_estimate(rows):
    async with session_scope() as db:
        out = await usage_svc.dashboard(db, get_settings(), user_id=None, days=7)
    by_model = {m["model"]: m for m in out["by_model"]}
    assert by_model["openai/gpt-oss-20b:free"]["cost_usd"] == 0.0
    assert by_model["openai/gpt-oss-20b:free"]["free"] is True
    paid = by_model["deepseek/deepseek-v4.1-flash-1017"]
    assert paid["free"] is False
    assert paid["cost_usd"] == pytest.approx(0.02)


async def test_user_scope_excludes_other_users_and_has_no_user_split(rows):
    async with session_scope() as db:
        out = await usage_svc.dashboard(db, get_settings(), user_id="u1", days=7)
    assert out["scope"] == "user"
    assert out["total"]["calls"] == 2
    assert out["by_user"] == []


async def test_admin_scope_splits_by_user(rows):
    async with session_scope() as db:
        out = await usage_svc.dashboard(db, get_settings(), user_id=None, days=7, user_emails={"u1": "a@x.io"})
    emails = {u["user_id"]: u["email"] for u in out["by_user"]}
    assert emails["u1"] == "a@x.io"
    assert emails["u2"] == ""


async def test_by_provider_uses_stored_provider(rows):
    async with session_scope() as db:
        out = await usage_svc.dashboard(db, get_settings(), user_id=None, days=7)
    assert [p["provider"] for p in out["by_provider"]] == ["openrouter"]
    assert out["by_provider"][0]["calls"] == 3

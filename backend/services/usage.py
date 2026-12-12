"""Token-usage accounting: per-run totals (by trace_id) and per-user / org summaries for the dashboard."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings
from backend.core.pricing import cost_usd, reference_cost_usd, tier_of
from backend.models.tables import LLMUsage


def _blank() -> dict[str, Any]:
    return {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cost_usd": 0.0, "failed": 0}


def _add(bucket: dict[str, Any], r: LLMUsage) -> None:
    bucket["calls"] += 1
    bucket["prompt_tokens"] += r.prompt_tokens
    bucket["completion_tokens"] += r.completion_tokens
    bucket["total_tokens"] += r.prompt_tokens + r.completion_tokens
    bucket["cost_usd"] += cost_usd(r.model, r.prompt_tokens, r.completion_tokens)
    bucket["failed"] += 0 if r.ok else 1


def _round(b: dict[str, Any]) -> dict[str, Any]:
    return {**b, "cost_usd": round(b["cost_usd"], 6)}


async def run_usage(db: AsyncSession, settings: Settings, trace_id: str) -> dict[str, Any]:
    """Exact token usage of one run (all processes, since MCP-side calls carry the same trace_id)."""
    rows = (await db.execute(select(LLMUsage).where(LLMUsage.trace_id == trace_id))).scalars().all()
    total = _blank()
    by_tier: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    by_model: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    for r in rows:
        _add(total, r)
        _add(by_tier[tier_of(r.model, settings)], r)
        _add(by_model[r.model], r)
    return {
        **_round(total),
        "by_tier": {k: _round(v) for k, v in by_tier.items()},
        "by_model": {k: _round(v) for k, v in by_model.items()},
        "reference_cost_usd": round(reference_cost_usd(total["prompt_tokens"], total["completion_tokens"]), 6),
    }


async def summary(db: AsyncSession, settings: Settings, *, user_id: str | None, days: int = 14) -> dict[str, Any]:
    days = max(1, min(days, 90))
    since = datetime.now(UTC) - timedelta(days=days)
    q = select(LLMUsage).where(LLMUsage.created_at >= since)
    if user_id:
        q = q.where(LLMUsage.user_id == user_id)
    rows = (await db.execute(q.order_by(LLMUsage.created_at))).scalars().all()

    total = _blank()
    by_model: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    by_purpose: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    by_tier: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    by_day: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    latency_sum = retries = 0
    for r in rows:
        _add(total, r)
        _add(by_model[r.model], r)
        _add(by_purpose[(r.purpose or "other").split(":")[0]], r)
        _add(by_tier[tier_of(r.model, settings)], r)
        _add(by_day[r.created_at.strftime("%Y-%m-%d")], r)
        latency_sum += r.latency_ms
        retries += r.retries
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    today_tokens = by_day[today]["total_tokens"] if today in by_day else 0
    ref = reference_cost_usd(total["prompt_tokens"], total["completion_tokens"])
    fast = by_tier.get("fast", _blank())
    n = max(total["calls"], 1)
    return {
        "days": days,
        "scope": "user" if user_id else "all",
        "total": _round(total),
        "avg_latency_ms": int(latency_sum / n),
        "retries": retries,
        "success_rate": round(1 - total["failed"] / n, 4) if total["calls"] else 1.0,
        "fast_share": round(fast["total_tokens"] / total["total_tokens"], 4) if total["total_tokens"] else 0.0,
        "reference_cost_usd": round(ref, 4),
        "actual_cost_usd": round(total["cost_usd"], 6),
        "by_model": [{"model": k, "tier": tier_of(k, settings), **_round(v)} for k, v in by_model.items()],
        "by_purpose": [{"purpose": k, **_round(v)} for k, v in by_purpose.items()],
        "by_tier": {k: _round(v) for k, v in by_tier.items()},
        "by_day": [{"day": k, **_round(v)} for k, v in sorted(by_day.items())],
        "budget": {
            "daily_tokens": settings.llm_daily_token_budget,
            "used_today": today_tokens,
        },
        "models": {"standard": settings.llm_model, "fast": settings.llm_fast_model},
    }


def _vendor(model: str) -> str:
    """Model vendor from the OpenRouter id prefix, e.g. 'openai/gpt-oss-20b' -> 'openai'."""
    return model.split("/", 1)[0] if "/" in model else "unknown"


def _p95(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]


async def dashboard(
    db: AsyncSession,
    settings: Settings,
    *,
    user_id: str | None,
    days: int = 14,
    user_emails: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Real rollups from llm_usage. user_id=None means every user (admin scope).

    Cost is an estimate from the static price table; `:free` models are $0. A figure with no rows behind it is
    zero, never invented. The free-tier warning only appears when a daily token budget is configured.
    """
    days = max(1, min(days, 90))
    since = datetime.now(UTC) - timedelta(days=days)
    q = select(LLMUsage).where(LLMUsage.created_at >= since)
    if user_id:
        q = q.where(LLMUsage.user_id == user_id)
    rows = (await db.execute(q.order_by(LLMUsage.created_at))).scalars().all()

    total = _blank()
    by_provider: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    by_model: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    by_day: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    by_user: defaultdict[str, dict[str, Any]] = defaultdict(_blank)
    latencies: list[int] = []
    fallbacks = rate_limits = 0
    for r in rows:
        _add(total, r)
        _add(by_provider[r.provider or "openrouter"], r)
        _add(by_model[r.model], r)
        _add(by_day[r.created_at.strftime("%Y-%m-%d")], r)
        if not user_id and r.user_id:
            _add(by_user[r.user_id], r)
        latencies.append(r.latency_ms)
        fallbacks += 1 if r.fallback else 0
        rate_limits += r.rate_limited

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    used_today = by_day[today]["total_tokens"] if today in by_day else 0
    budget = settings.llm_daily_token_budget
    model_rows = [
        {"model": k, "vendor": _vendor(k), "free": k.endswith(":free"), **_round(v)} for k, v in by_model.items()
    ]
    return {
        "days": days,
        "scope": "user" if user_id else "all",
        "total": _round(total),
        "errors": total["failed"],
        "fallbacks": fallbacks,
        "rate_limit_hits": rate_limits,
        "latency_ms": {"avg": int(sum(latencies) / len(latencies)) if latencies else 0, "p95": _p95(latencies)},
        "by_provider": [{"provider": k, **_round(v)} for k, v in by_provider.items()],
        "by_model": sorted(model_rows, key=lambda m: -m["total_tokens"]),
        "by_day": [{"day": k, **_round(v)} for k, v in sorted(by_day.items())],
        "by_user": [
            {"user_id": k, "email": (user_emails or {}).get(k, ""), **_round(v)}
            for k, v in sorted(by_user.items(), key=lambda kv: -kv[1]["total_tokens"])
        ],
        "free_tier": {
            "daily_token_budget": budget,
            "used_today": used_today,
            "share_used": round(used_today / budget, 4) if budget else None,
            "near_limit": bool(budget) and used_today >= 0.8 * budget,
        },
    }

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from backend.core.config import Settings
from backend.core.errors import ConfigurationError, LLMUnavailable
from backend.integrations.llm.openrouter import OpenRouterProvider


def settings(**kw):
    return Settings(
        devpilot_env="test",
        auth_mode="dev",
        dev_auth_secret="x" * 40,
        openrouter_api_key="sk-or-v1-" + "a" * 30,
        llm_model="m/primary:free",
        llm_fallback_models="m/fallback:free",
        llm_max_retries=3,
        _env_file=None,
        **kw,
    )


def ok(content="hi", model="m/primary:free"):
    return httpx.Response(
        200,
        json={
            "id": "x",
            "model": model,
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        },
    )


def provider(handler, **kw):
    s = settings(**kw)
    c = httpx.AsyncClient(base_url=s.openrouter_base_url, transport=httpx.MockTransport(handler))
    return OpenRouterProvider(s, client=c, backoff_base_s=0.001)


async def test_429_is_retried_then_succeeds():
    n = {"i": 0}

    def h(req):
        n["i"] += 1
        return httpx.Response(429, json={"error": {"code": 429, "message": "rate limited"}}) if n["i"] < 3 else ok()

    r = await provider(h).chat([{"role": "user", "content": "x"}])
    assert r.content == "hi" and n["i"] == 3 and r.attempts == 3


async def test_persistent_429_falls_back_to_next_model():
    seen = []

    def h(req):
        m = json.loads(req.content)["model"]
        seen.append(m)
        return (
            httpx.Response(429, json={"error": {"code": 429, "message": "x"}}) if m == "m/primary:free" else ok(model=m)
        )

    r = await provider(h).chat([{"role": "user", "content": "x"}])
    assert r.model == "m/fallback:free" and seen.count("m/primary:free") == 3


@pytest.mark.parametrize("status", [404, 410, 403])
async def test_unavailable_model_skips_immediately_without_retries(status):
    seen = []

    def h(req):
        m = json.loads(req.content)["model"]
        seen.append(m)
        return (
            httpx.Response(status, json={"error": {"code": status, "message": "gone"}})
            if m == "m/primary:free"
            else ok(model=m)
        )

    r = await provider(h).chat([{"role": "user", "content": "x"}])
    assert seen == ["m/primary:free", "m/fallback:free"] and r.model == "m/fallback:free"


async def test_timeouts_retry_once_then_fail_over():
    seen = []

    def h(req):
        m = json.loads(req.content)["model"]
        seen.append(m)
        if m == "m/primary:free":
            raise httpx.ReadTimeout("slow")
        return ok(model=m)

    r = await provider(h).chat([{"role": "user", "content": "x"}])
    assert seen == ["m/primary:free", "m/primary:free", "m/fallback:free"] and r.model == "m/fallback:free"


async def test_all_models_failing_raises_llm_unavailable_with_summary():
    p = provider(lambda req: httpx.Response(503, json={"error": {"code": 503, "message": "down"}}))
    with pytest.raises(LLMUnavailable, match="All LLM models failed"):
        await p.chat([{"role": "user", "content": "x"}])


async def test_circuit_breaker_skips_dead_model():
    seen = []

    def h(req):
        m = json.loads(req.content)["model"]
        seen.append(m)
        return (
            httpx.Response(404, json={"error": {"code": 404, "message": "gone"}})
            if m == "m/primary:free"
            else ok(model=m)
        )

    p = provider(h)
    for _ in range(5):
        await p.chat([{"role": "user", "content": "x"}])
    assert seen.count("m/primary:free") == 4  # breaker opens after 4 consecutive failures


async def test_missing_key_is_a_clear_configuration_error_not_a_fake_response():
    s = Settings(devpilot_env="test", auth_mode="dev", dev_auth_secret="x" * 40, openrouter_api_key="", _env_file=None)
    with pytest.raises(ConfigurationError, match="OPENROUTER_API_KEY"):
        await OpenRouterProvider(s).chat([{"role": "user", "content": "x"}])


class Plan(BaseModel):
    agents: list[str]


async def test_structured_output_repairs_invalid_json_once():
    outs = iter(["not json at all", '```json\n{"agents": ["ci"]}\n```'])

    def h(req):
        body = json.loads(req.content)
        if "response_format" in body:  # native path unsupported -> provider 404
            return httpx.Response(404, json={"error": {"code": 404, "message": "No endpoints found"}})
        return ok(next(outs))

    plan = await provider(h).structured([{"role": "user", "content": "x"}], Plan)
    assert plan.agents == ["ci"]


async def test_streaming_parses_sse_tokens_tool_calls_and_usage():
    sse = (
        "".join(
            f"data: {json.dumps(c)}\n\n"
            for c in [
                {"model": "m/primary:free", "choices": [{"delta": {"content": "Hel"}}]},
                {"choices": [{"delta": {"content": "lo"}}]},
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {"index": 0, "id": "t1", "function": {"name": "get_x", "arguments": '{"a":'}}
                                ]
                            }
                        }
                    ]
                },
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "1}"}}]}}]},
                {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}},
            ]
        )
        + ": OPENROUTER PROCESSING\n\ndata: [DONE]\n\n"
    )

    p = provider(lambda req: httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"}))
    evs = [e async for e in p.stream([{"role": "user", "content": "x"}])]
    assert "".join(e.text for e in evs if e.kind == "token") == "Hello"
    tc = next(e for e in evs if e.kind == "tool_calls").tool_calls[0]
    assert (tc.name, tc.arguments) == ("get_x", {"a": 1}) and evs[-1].usage.prompt_tokens == 7


async def test_empty_content_with_finish_length_tries_next_model_then_bigger_budget_on_last():
    budgets = []

    def h(req):
        mt = json.loads(req.content)["max_tokens"]
        budgets.append(mt)
        if mt < 500:
            return httpx.Response(
                200,
                json={
                    "model": "m",
                    "choices": [{"message": {"content": None, "reasoning": "thinking..."}, "finish_reason": "length"}],
                },
            )
        return ok("real answer")

    r = await provider(h).chat([{"role": "user", "content": "x"}], max_tokens=200)
    # primary exhausted its budget thinking -> next model (same budget) -> last model gets the bigger budget
    assert r.content == "real answer" and budgets == [200, 200, 600]


async def test_reasoning_effort_is_sent_and_configurable():
    seen = []

    def h(req):
        seen.append(json.loads(req.content).get("reasoning"))
        return ok()

    await provider(h).chat([{"role": "user", "content": "x"}])
    await provider(h, llm_reasoning_effort="").chat([{"role": "user", "content": "x"}])
    assert seen == [{"effort": "low"}, None]


async def test_stream_that_yields_nothing_recovers_via_bigger_nonstream_call():
    calls = []

    def h(req):
        body = json.loads(req.content)
        calls.append((body["stream"], body["max_tokens"]))
        if body["stream"]:  # reasoning model: stream ends with no content
            sse = f"data: {json.dumps({'choices': [{'delta': {'reasoning': 'hmm'}}]})}\n\ndata: [DONE]\n\n"
            return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})
        return ok("recovered answer")

    evs = [e async for e in provider(h).stream([{"role": "user", "content": "x"}], max_tokens=100)]
    assert "".join(e.text for e in evs if e.kind == "token") == "recovered answer"
    assert calls[0] == (True, 100) and calls[1] == (False, 300)

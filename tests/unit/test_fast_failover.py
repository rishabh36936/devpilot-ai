from __future__ import annotations

import json

import httpx

from backend.integrations.llm.base import StreamEvent
from backend.integrations.llm.openrouter import FAST_TIMEOUT_S, OpenRouterProvider
from tests.unit.test_llm_provider import ok, provider, settings

SSE_OK = (
    b'data: {"model": "m/primary:free", "choices": [{"delta": {"content": "hi"}}]}\n\n'
    b'data: {"model": "m/primary:free", "choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}\n\n'
    b"data: [DONE]\n\n"
)


def _model(req: httpx.Request) -> str:
    return str(json.loads(req.content)["model"])


def test_fast_tier_gets_short_timeout_and_others_keep_client_default():
    s = settings()
    p = OpenRouterProvider(s, client=httpx.AsyncClient(base_url=s.openrouter_base_url))
    assert p._timeout(s.llm_fast_model).read == FAST_TIMEOUT_S  # type: ignore[union-attr]
    assert p._timeout("m/primary:free") is None
    assert p._timeout("m/primary:free", 5.0) == 5.0  # an explicit per-call timeout always wins


async def test_stuck_fast_model_fails_over_on_first_timeout_without_retry():
    seen: list[str] = []
    s = settings()

    def h(req: httpx.Request) -> httpx.Response:
        m = _model(req)
        seen.append(m)
        if m == s.llm_fast_model:
            raise httpx.ReadTimeout("stuck", request=req)
        return ok(model=m)

    r = await provider(h).chat([{"role": "user", "content": "x"}], model=s.llm_fast_model)
    assert r.content == "hi"
    assert seen.count(s.llm_fast_model) == 1  # no retry on the fast tier
    assert seen[1] != s.llm_fast_model  # the next model in the chain answered


async def test_stream_stuck_fast_model_fails_over_to_next_model():
    seen: list[str] = []
    s = settings()

    def h(req: httpx.Request) -> httpx.Response:
        m = _model(req)
        seen.append(m)
        if m == s.llm_fast_model:
            raise httpx.ReadTimeout("stuck", request=req)
        return httpx.Response(200, content=SSE_OK, headers={"content-type": "text/event-stream"})

    events: list[StreamEvent] = []
    async for ev in provider(h).stream([{"role": "user", "content": "x"}], model=s.llm_fast_model):
        events.append(ev)
    assert "".join(e.text for e in events if e.kind == "token") == "hi"
    assert events[-1].kind == "done"
    assert seen.count(s.llm_fast_model) == 1

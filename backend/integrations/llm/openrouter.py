"""OpenRouter implementation of LLMProvider.

Reliability features: per-model retry with exponential backoff + jitter on 429/5xx/timeouts,
automatic fallback to the next model on unavailability (404/410/403 guardrail/"no endpoints"),
per-model circuit breaker, streaming with pre-first-token failover, and structured output
(json_schema first, prompt+validate+repair second).
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from backend.core.config import Settings
from backend.core.errors import ConfigurationError, LLMUnavailable
from backend.integrations.llm.base import (
    LLMResponse,
    StreamEvent,
    T,
    ToolCallRequest,
    Usage,
    UsageRecord,
    UsageSink,
)
from backend.observability.logging import get_logger
from backend.observability.tracing import span

log = get_logger("llm")

RETRYABLE = {408, 409, 425, 429, 500, 502, 503, 504}
SKIP_MODEL = {400, 402, 403, 404, 410}  # advance to next model (unavailable / blocked / unsupported)
FAST_TIMEOUT_S = 20.0  # per-call read timeout for the fast tier: a stuck fast model must fail over quickly
FAST_CONNECT_S = 5.0


def _model_unusable(msg: str) -> bool:
    """Errors where retrying the same model cannot help: no endpoint, or the free daily quota is spent."""
    low = msg.lower()
    return "no endpoints" in low or "per-day" in low or "per day" in low


class _ModelFailure(Exception):
    def __init__(self, status: int, msg: str, *, skip_model: bool) -> None:
        super().__init__(msg)
        self.status, self.skip_model = status, skip_model


class CircuitBreaker:
    def __init__(self, threshold: int = 4, cooldown_s: float = 60.0) -> None:
        self.threshold, self.cooldown_s = threshold, cooldown_s
        self._fails: dict[str, int] = {}
        self._opened: dict[str, float] = {}

    def allow(self, key: str) -> bool:
        t = self._opened.get(key)
        if t is None:
            return True
        if time.monotonic() - t > self.cooldown_s:  # half-open
            self._opened.pop(key, None)
            self._fails[key] = self.threshold - 1
            return True
        return False

    def success(self, key: str) -> None:
        self._fails.pop(key, None)
        self._opened.pop(key, None)

    def failure(self, key: str) -> None:
        self._fails[key] = self._fails.get(key, 0) + 1
        if self._fails[key] >= self.threshold:
            self._opened[key] = time.monotonic()


def _parse_error(resp_status: int, body: Any) -> str:
    if isinstance(body, dict) and "error" in body:
        e = body["error"]
        return f"{e.get('code', resp_status)}: {str(e.get('message', ''))[:300]}"
    return f"HTTP {resp_status}"


class OpenRouterProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        usage_sink: UsageSink | None = None,
        client: httpx.AsyncClient | None = None,
        backoff_base_s: float = 1.0,
    ) -> None:
        self.s = settings
        self.usage_sink = usage_sink
        self.breaker = CircuitBreaker()
        self.backoff_base_s = backoff_base_s
        self._tool_retry_at = 0.0
        self._native_retry_at = 0.0  # skip native json_schema path until this monotonic time
        self._client = client or httpx.AsyncClient(
            base_url=settings.openrouter_base_url,
            timeout=httpx.Timeout(settings.llm_timeout_s, connect=10.0),
        )

    # -- plumbing ---------------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        key = self.s.openrouter_api_key.get_secret_value()
        if not key:
            raise ConfigurationError(
                "OPENROUTER_API_KEY is not set. Create a key at https://openrouter.ai/keys and set it "
                "in the backend environment."
            )
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.s.llm_referer,
            "X-Title": self.s.llm_app_title,
        }

    def _chain(self, model: str | None) -> list[str]:
        if model and model == self.s.llm_fast_model:  # fast tier: its own fallbacks first, then the standard chain
            chain = [model, *self.s.fast_fallback_models, self.s.llm_model, *self.s.fallback_models]
        else:
            chain = [model or self.s.llm_model, *self.s.fallback_models]
        seen: set[str] = set()
        return [m for m in chain if m not in seen and not seen.add(m)]  # type: ignore[func-returns-value]

    def _is_fast(self, model: str) -> bool:
        return model == self.s.llm_fast_model

    def _timeout(self, model: str, explicit_s: float | None = None) -> httpx.Timeout | float | None:
        """Per-call timeout: explicit override, else a short bound for the fast tier, else the client default."""
        if explicit_s is not None:
            return explicit_s
        if self._is_fast(model):
            return httpx.Timeout(FAST_TIMEOUT_S, connect=FAST_CONNECT_S)
        return None

    def _payload(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        temperature: float | None,
        max_tokens: int | None,
        stream: bool,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        p: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": self.s.llm_temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.s.llm_max_tokens,
            "stream": stream,
        }
        if tools:
            p["tools"] = tools
            p["tool_choice"] = "auto"
        if model == self.s.llm_fast_model and self.s.llm_fast_reasoning_off:
            p["reasoning"] = {"enabled": False}  # fast tier: no hidden thinking tokens (≈3x quicker, far fewer tokens)
        elif self.s.llm_reasoning_effort:
            p["reasoning"] = {"effort": self.s.llm_reasoning_effort}
        if extra:
            p.update(extra)
        return p

    async def _sleep(self, attempt: int, retry_after: float | None = None) -> None:
        delay = retry_after if retry_after is not None else self.backoff_base_s * (2**attempt)
        await asyncio.sleep(min(delay, 20.0) + random.uniform(0, 0.25 * self.backoff_base_s))  # noqa: S311

    async def _record(
        self,
        model: str,
        purpose: str,
        usage: Usage,
        t0: float,
        ok: bool,
        retries: int,
        *,
        fallback: bool = False,
        rate_limited: int = 0,
    ) -> None:
        with span(
            "llm.call",
            model=model,
            purpose=purpose,
            ok=ok,
            retries=retries,
            latency_ms=int((time.monotonic() - t0) * 1000),
            tokens_in=usage.prompt_tokens,
            tokens_out=usage.completion_tokens,
        ):
            pass  # summary span (names/timings/token counts only; never prompts)
        log.info(
            "llm_call",
            model=model,
            purpose=purpose,
            ok=ok,
            retries=retries,
            latency_ms=int((time.monotonic() - t0) * 1000),
            tokens_in=usage.prompt_tokens,
            tokens_out=usage.completion_tokens,
        )
        if self.usage_sink:
            try:
                await self.usage_sink(
                    UsageRecord(
                        model,
                        purpose,
                        usage.prompt_tokens,
                        usage.completion_tokens,
                        int((time.monotonic() - t0) * 1000),
                        ok,
                        retries,
                        fallback=fallback,
                        rate_limited=rate_limited,
                        provider="openrouter",
                    )
                )
            except Exception as e:  # never let metrics break a call
                log.warning("usage_sink_failed", error=str(e))

    # -- one model, with retries -----------------------------------------------------
    async def _post_once(self, payload: dict[str, Any], timeout_s: float | None = None) -> tuple[dict[str, Any], int]:
        """POST with retry/backoff for ONE model. Returns (json, attempts)."""
        model = payload["model"]
        last: _ModelFailure | None = None
        for attempt in range(self.s.llm_max_retries):
            retry_after: float | None = None
            try:
                r = await self._client.post(
                    "/chat/completions",
                    json=payload,
                    headers=self._headers(),
                    timeout=self._timeout(model, timeout_s) or httpx.USE_CLIENT_DEFAULT,
                )
                body: Any = r.json() if r.content else {}
                if r.status_code == 200 and isinstance(body, dict) and "error" not in body and body.get("choices"):
                    return body, attempt + 1
                status = (
                    r.status_code if r.status_code != 200 else int((body.get("error") or {}).get("code", 502) or 502)
                )
                msg = _parse_error(status, body)
                if "retry-after" in r.headers:
                    try:
                        retry_after = float(r.headers["retry-after"])
                    except ValueError:
                        retry_after = None
                last = _ModelFailure(status, msg, skip_model=status in SKIP_MODEL or _model_unusable(msg))
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last = _ModelFailure(599, f"{type(e).__name__}: {e}", skip_model=False)
            except ValueError as e:  # bad JSON
                last = _ModelFailure(502, f"invalid JSON from provider: {e}", skip_model=False)
            if last.skip_model or (last.status not in RETRYABLE and last.status != 599):
                raise last
            if last.status == 599 and (attempt >= 1 or self._is_fast(model)):
                # A timed-out model is stuck: fail over to the next model instead of burning minutes.
                # The fast tier gets no retry at all (its timeout is already short and it has fallbacks).
                raise last
            log.warning("llm_retry", model=model, attempt=attempt + 1, status=last.status, error=last.args[0])
            if attempt + 1 < self.s.llm_max_retries:
                await self._sleep(attempt, retry_after)
        assert last is not None
        raise last

    # -- public API -----------------------------------------------------------------
    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        purpose: str = "chat",
        _extra: dict[str, Any] | None = None,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        errors: list[str] = []
        t0 = time.monotonic()
        chain0 = self._chain(model)
        rate_limited = 0
        for m in chain0:
            if not self.breaker.allow(m):
                errors.append(f"{m}: circuit open")
                continue
            try:
                body, attempts = await self._post_once(
                    self._payload(m, messages, tools, temperature, max_tokens, False, _extra)
                )
            except _ModelFailure as e:
                self.breaker.failure(m)
                rate_limited += 1 if e.status == 429 else 0
                errors.append(f"{m}: {e}")
                log.warning("llm_model_failed", model=m, status=e.status, error=str(e))
                continue
            self.breaker.success(m)
            resp = self._parse(body, m, attempts)
            chain = chain0
            if not resp.content.strip() and not resp.tool_calls and resp.finish_reason == "length" and m != chain[-1]:
                # Reasoning model burned the whole budget thinking: try the next model rather than wait on a retry.
                log.warning("llm_empty_length_next_model", model=m)
                errors.append(f"{m}: empty (reasoning exhausted budget)")
                continue
            if not resp.content.strip() and not resp.tool_calls and resp.finish_reason == "length":
                # Reasoning model spent the whole budget thinking. Retry once with a bigger budget rather than return nothing.
                bigger = min(4096, (max_tokens or self.s.llm_max_tokens) * 3)
                log.warning("llm_empty_length_retry", model=m, max_tokens=bigger)
                try:
                    body2, att2 = await self._post_once(
                        self._payload(m, messages, tools, temperature, bigger, False, _extra), timeout_s
                    )
                    resp = self._parse(body2, m, attempts + att2)
                except _ModelFailure as e:
                    log.warning("llm_empty_length_retry_failed", model=m, error=str(e)[:120])
            await self._record(
                resp.model,
                purpose,
                resp.usage,
                t0,
                True,
                attempts - 1,
                fallback=m != chain0[0],
                rate_limited=rate_limited,
            )
            return resp
        await self._record(
            model or self.s.llm_model, purpose, Usage(), t0, False, 0, fallback=False, rate_limited=rate_limited
        )
        raise LLMUnavailable("All LLM models failed: " + " | ".join(errors))

    @staticmethod
    def _parse(body: dict[str, Any], model: str, attempts: int) -> LLMResponse:
        ch = body["choices"][0]
        msg = ch.get("message") or {}
        calls: list[ToolCallRequest] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"_raw": fn.get("arguments", "")}
            calls.append(
                ToolCallRequest(
                    tc.get("id", ""), fn.get("name", ""), args if isinstance(args, dict) else {"_value": args}
                )
            )
        u = body.get("usage") or {}
        return LLMResponse(
            content=msg.get("content") or "",
            tool_calls=calls,
            model=body.get("model", model),
            usage=Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0)),
            finish_reason=ch.get("finish_reason") or "",
            attempts=attempts,
        )

    async def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        purpose: str = "chat",
    ) -> AsyncIterator[StreamEvent]:
        errors: list[str] = []
        t0 = time.monotonic()
        for m in self._chain(model):
            if not self.breaker.allow(m):
                errors.append(f"{m}: circuit open")
                continue
            payload = self._payload(
                m, messages, tools, temperature, max_tokens, True, {"stream_options": {"include_usage": True}}
            )
            for attempt in range(self.s.llm_max_retries):
                started = False
                try:
                    async with self._client.stream(
                        "POST",
                        "/chat/completions",
                        json=payload,
                        headers=self._headers(),
                        timeout=self._timeout(m) or httpx.USE_CLIENT_DEFAULT,
                    ) as r:
                        if r.status_code != 200:
                            raw = (await r.aread()).decode("utf-8", "replace")
                            try:
                                body = json.loads(raw)
                            except ValueError:
                                body = {}
                            err_msg = _parse_error(r.status_code, body)
                            raise _ModelFailure(
                                r.status_code,
                                err_msg,
                                skip_model=r.status_code in SKIP_MODEL or _model_unusable(err_msg),
                            )
                        usage = Usage()
                        pending: dict[int, dict[str, str]] = {}
                        async for line in r.aiter_lines():
                            if not line or line.startswith(":") or not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            chunk = json.loads(data)
                            if "error" in chunk:
                                raise _ModelFailure(
                                    int(chunk["error"].get("code", 502) or 502),
                                    _parse_error(502, chunk),
                                    skip_model=False,
                                )
                            if chunk.get("usage"):
                                u = chunk["usage"]
                                usage = Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                            for ch in chunk.get("choices") or []:
                                d = ch.get("delta") or {}
                                if d.get("content"):
                                    started = True
                                    yield StreamEvent("token", text=d["content"], model=chunk.get("model", m))
                                for tc in d.get("tool_calls") or []:
                                    started = True
                                    slot = pending.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                                    slot["id"] = tc.get("id") or slot["id"]
                                    fn = tc.get("function") or {}
                                    slot["name"] += fn.get("name") or ""
                                    slot["args"] += fn.get("arguments") or ""
                        if not started and not pending:
                            # Stream ended with no content/tool call (reasoning model spent its whole budget thinking).
                            # Recover with a non-streaming call and a bigger budget on the same model chain.
                            log.warning("llm_stream_empty_fallback", model=m, max_tokens=max_tokens)
                            r2 = await self.chat(
                                messages,
                                tools=tools,
                                model=m,
                                temperature=temperature,
                                max_tokens=min(4096, (max_tokens or self.s.llm_max_tokens) * 3),
                                purpose=purpose + ":fallback",
                            )
                            if r2.content:
                                yield StreamEvent("token", text=r2.content, model=r2.model)
                            if r2.tool_calls:
                                yield StreamEvent("tool_calls", tool_calls=r2.tool_calls, model=r2.model)
                            usage = r2.usage
                        calls = []
                        for slot in pending.values():
                            try:
                                a = json.loads(slot["args"] or "{}")
                            except json.JSONDecodeError:
                                a = {"_raw": slot["args"]}
                            calls.append(ToolCallRequest(slot["id"], slot["name"], a if isinstance(a, dict) else {}))
                        if calls:
                            yield StreamEvent("tool_calls", tool_calls=calls, model=m)
                        self.breaker.success(m)
                        await self._record(m, purpose, usage, t0, True, attempt)
                        yield StreamEvent("done", model=m, usage=usage)
                        return
                except (_ModelFailure, httpx.TransportError, httpx.TimeoutException, json.JSONDecodeError) as e:
                    fail = (
                        e
                        if isinstance(e, _ModelFailure)
                        else _ModelFailure(599, f"{type(e).__name__}: {e}", skip_model=False)
                    )
                    if started:  # cannot transparently fail over after emitting tokens
                        await self._record(m, purpose, Usage(), t0, False, attempt)
                        raise LLMUnavailable(f"stream interrupted: {fail}") from e
                    log.warning("llm_stream_retry", model=m, attempt=attempt + 1, status=fail.status, error=str(fail))
                    if fail.skip_model or (fail.status not in RETRYABLE and fail.status != 599):
                        errors.append(f"{m}: {fail}")
                        self.breaker.failure(m)
                        break
                    if attempt + 1 >= self.s.llm_max_retries or (
                        fail.status == 599 and (attempt >= 1 or self._is_fast(m))
                    ):
                        errors.append(f"{m}: {fail}")
                        self.breaker.failure(m)
                        break
                    await self._sleep(attempt)
        await self._record(model or self.s.llm_model, purpose, Usage(), t0, False, 0)
        raise LLMUnavailable("All LLM models failed (stream): " + " | ".join(errors))

    async def structured(
        self,
        messages: list[dict[str, Any]],
        schema: type[T],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        purpose: str = "structured",
        timeout_s: float | None = None,
    ) -> T:
        js = schema.model_json_schema()
        # Path 1: native json_schema response_format, only routed to providers that support it.
        native = {
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "strict": True, "schema": js},
            },
            "provider": {"require_parameters": True},
        }
        if time.monotonic() >= self._native_retry_at:
            try:
                r = await self.chat(
                    messages,
                    model=model,
                    max_tokens=max_tokens,
                    temperature=0,
                    purpose=purpose,
                    _extra=native,
                    timeout_s=timeout_s,
                )
                return _validate(schema, r.content)
            except (LLMUnavailable, ValidationError, ValueError) as e:
                self._native_retry_at = time.monotonic() + 600  # don't pay for a doomed call each time
                log.info("structured_native_failed", error=str(e)[:200])
        # Path 1b: forced function call whose parameters ARE the schema (fast + reliable on tool-capable reasoning models).
        if time.monotonic() >= self._tool_retry_at:
            fn = {
                "type": "function",
                "function": {
                    "name": schema.__name__,
                    "description": f"Return the {schema.__name__} result.",
                    "parameters": js,
                },
            }
            try:
                r = await self.chat(
                    messages,
                    tools=[fn],
                    model=model,
                    max_tokens=max_tokens,
                    temperature=0,
                    purpose=purpose + ":tool",
                    timeout_s=timeout_s,
                    _extra={"tool_choice": {"type": "function", "function": {"name": schema.__name__}}},
                )
                if r.tool_calls:
                    return schema.model_validate(r.tool_calls[0].arguments)
                return _validate(schema, r.content)
            except (LLMUnavailable, ValidationError, ValueError) as e:
                self._tool_retry_at = time.monotonic() + 300
                log.info("structured_tool_failed", error=str(e)[:200])
        # Path 2: instruct + validate + one repair attempt.
        sys_msg = {
            "role": "system",
            "content": "Respond with ONLY a single JSON object (no prose, no code fences) matching this JSON Schema:\n"
            + json.dumps(js),
        }
        msgs = [sys_msg, *messages]
        r = await self.chat(
            msgs, model=model, max_tokens=max_tokens, temperature=0, purpose=purpose, timeout_s=timeout_s
        )
        try:
            return _validate(schema, r.content)
        except (ValidationError, ValueError) as e:
            repair = [
                *msgs,
                {"role": "assistant", "content": r.content[:4000]},
                {"role": "user", "content": f"That was invalid ({str(e)[:400]}). Return ONLY corrected JSON."},
            ]
            r2 = await self.chat(
                repair,
                model=model,
                max_tokens=max_tokens,
                temperature=0,
                purpose=purpose + ":repair",
                timeout_s=timeout_s,
            )
            try:
                return _validate(schema, r2.content)
            except (ValidationError, ValueError) as e2:
                raise LLMUnavailable(f"model did not produce valid {schema.__name__}: {e2}") from e2

    async def aclose(self) -> None:
        await self._client.aclose()


def _extract_json(text: str) -> str:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    if t.startswith("{"):
        return t
    i, j = t.find("{"), t.rfind("}")
    if i != -1 and j > i:
        return t[i : j + 1]
    raise ValueError("no JSON object in model output")


def _validate(schema: type[T], text: str) -> T:
    if not text.strip():
        raise ValueError("empty model output")
    return schema.model_validate_json(_extract_json(text))


def build_provider(settings: Settings, usage_sink: UsageSink | None = None) -> OpenRouterProvider:
    return OpenRouterProvider(settings, usage_sink=usage_sink)


__all__ = ["BaseModel", "OpenRouterProvider", "build_provider"]

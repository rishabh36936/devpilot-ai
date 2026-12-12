"""Provider-agnostic LLM interface. Agents depend on this, never on OpenRouter."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass
class ToolCallRequest:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    model: str = ""
    usage: Usage = field(default_factory=Usage)
    finish_reason: str = ""
    attempts: int = 1


@dataclass
class StreamEvent:
    kind: str  # "token" | "tool_calls" | "done"
    text: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    model: str = ""
    usage: Usage | None = None


@dataclass
class UsageRecord:
    model: str
    purpose: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    ok: bool
    retries: int
    fallback: bool = False
    rate_limited: int = 0
    provider: str = "openrouter"


UsageSink = Callable[[UsageRecord], Awaitable[None]]


class LLMProvider(Protocol):
    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        purpose: str = "chat",
        timeout_s: float | None = None,
    ) -> LLMResponse: ...

    def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        purpose: str = "chat",
    ) -> AsyncIterator[StreamEvent]: ...

    async def structured(
        self,
        messages: list[dict[str, Any]],
        schema: type[T],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        purpose: str = "structured",
        timeout_s: float | None = None,
    ) -> T: ...

    async def aclose(self) -> None: ...

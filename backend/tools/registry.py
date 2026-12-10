"""Tool registry: one schema per tool, safe execution, structured results.

Every call returns a ToolResult. Failures never raise into the agent loop. They come back as
ok=False with a message the model can read and recover from.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

ToolFn = Callable[..., Awaitable[Any] | Any]
TOOL_TIMEOUT_S = 15.0


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema object
    fn: ToolFn


@dataclass
class ToolResult:
    name: str
    ok: bool
    output: Any = None
    error: str = ""
    duration_ms: int = 0
    arguments: dict[str, Any] = field(default_factory=dict)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError("tool already registered: " + spec.name)
        self._tools[spec.name] = spec

    def names(self) -> list[str]:
        return list(self._tools)

    def openai_schema(self) -> list[dict[str, Any]]:
        """Tool definitions in the function-calling format the OpenRouter provider sends."""
        return [
            {
                "type": "function",
                "function": {"name": s.name, "description": s.description, "parameters": s.parameters},
            }
            for s in self._tools.values()
        ]

    async def execute(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        started = time.perf_counter()
        spec = self._tools.get(name)
        if spec is None:
            return ToolResult(name=name, ok=False, error="Unknown tool: " + name, arguments=arguments)
        try:
            value = spec.fn(**arguments)
            if inspect.isawaitable(value):
                value = await asyncio.wait_for(value, timeout=TOOL_TIMEOUT_S)
            output, ok, error = value, True, ""
        except TypeError as exc:  # wrong or missing arguments from the model
            output, ok, error = None, False, "Invalid arguments: " + str(exc)
        except Exception as exc:  # tool failures are data for the model, not crashes
            log.warning("tool %s failed", name, exc_info=True)
            output, ok, error = None, False, "Tool failed: " + type(exc).__name__ + ": " + str(exc)
        return ToolResult(
            name=name,
            ok=ok,
            output=output,
            error=error,
            duration_ms=int((time.perf_counter() - started) * 1000),
            arguments=arguments,
        )

"""MCP client used by agents. Tools are DISCOVERED at runtime from the server (never imported as Python).

Lifecycle: one Toolbox per agent run -> `async with Toolbox.open(...)`: connect, list tools, expose OpenAI-style
tool specs filtered by the agent's allowlist, execute calls with timeout/retry/circuit-breaker, close.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import time
from dataclasses import dataclass, field
from typing import Any

from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_mcp_adapters.client import MultiServerMCPClient

from backend.core.config import Settings
from backend.core.errors import UpstreamError
from backend.core.tokens import mint_context_token
from backend.observability.logging import get_logger, trace_id_var
from backend.observability.tracing import span

log = get_logger("mcp-client")


@dataclass
class ToolResult:
    tool: str
    ok: bool
    data: Any
    error: str = ""
    duration_ms: int = 0


@dataclass
class Toolbox:
    settings: Settings
    tools: dict[str, BaseTool] = field(default_factory=dict)
    _fails: dict[str, int] = field(default_factory=dict)
    max_fails: int = 3
    # Local (non-MCP) tools, e.g. web_search. Kept separate so MCP discovery stays the source for repo tools.
    local_specs: dict[str, dict[str, Any]] = field(default_factory=dict)
    local_fns: dict[str, Any] = field(default_factory=dict)

    def add_local(self, spec: Any) -> None:
        """Register a backend-side tool (a ToolSpec from backend.tools.registry)."""
        self.local_specs[spec.name] = {
            "type": "function",
            "function": {"name": spec.name, "description": spec.description[:900], "parameters": spec.parameters},
        }
        self.local_fns[spec.name] = spec.fn

    @classmethod
    async def open(
        cls, settings: Settings, *, user_id: str, email: str, role: str, repos: list[str], url: str | None = None
    ) -> Toolbox:
        token = mint_context_token(
            settings, user_id=user_id, email=email, role=role, repos=repos, trace_id=trace_id_var.get()
        )
        # handle_tool_errors=False is essential: with True the adapter turns server-side refusals (forbidden, invalid input)
        # into ordinary text results, so agents would treat an authorisation denial as data.
        client = MultiServerMCPClient(
            handle_tool_errors=False,
            connections={
                "devpilot": {
                    "transport": "streamable_http",
                    "url": url or settings.mcp_server_url,
                    "headers": {"X-DevPilot-Context": token},
                    "timeout": settings.mcp_timeout_s,
                    "sse_read_timeout": settings.mcp_timeout_s * 2,
                }
            },
        )
        box = cls(settings)
        from backend.tools.websearch import WEB_SEARCH_TOOL  # local, keyless; agents opt in via their allowlist

        box.add_local(WEB_SEARCH_TOOL)
        try:
            tools = await asyncio.wait_for(client.get_tools(), timeout=20)
        except Exception as e:
            raise UpstreamError(
                f"MCP server unreachable or rejected the context token ({type(e).__name__}: {str(e)[:150]})"
            ) from e
        box.tools = {t.name: t for t in tools}
        log.info("mcp_discovered", tools=sorted(box.tools))
        return box

    def names(self) -> list[str]:
        return sorted(self.tools)

    def openai_specs(self, allow: set[str] | None = None) -> list[dict[str, Any]]:
        out = []
        for name, t in self.tools.items():
            if allow is not None and name not in allow:
                continue
            spec = convert_to_openai_tool(t)
            spec["function"]["description"] = (t.description or "")[:900]
            out.append(spec)
        for name, spec in self.local_specs.items():
            if allow is None or name in allow:
                out.append(spec)
        return out

    async def call(
        self, name: str, args: dict[str, Any], *, allow: set[str] | None = None, timeout_s: float | None = None
    ) -> ToolResult:
        t0 = time.monotonic()
        if name in self.local_fns and (allow is None or name in allow):
            try:
                raw = await asyncio.wait_for(
                    _maybe_await(self.local_fns[name](**args)), timeout=timeout_s or self.settings.mcp_timeout_s
                )
            except Exception as e:
                return ToolResult(name, False, None, str(e)[:500], int((time.monotonic() - t0) * 1000))
            return ToolResult(name, True, raw, "", int((time.monotonic() - t0) * 1000))
        if name not in self.tools or (allow is not None and name not in allow):
            return ToolResult(name, False, None, f"tool '{name}' is not available to this agent")
        if self._fails.get(name, 0) >= self.max_fails:
            return ToolResult(name, False, None, f"circuit open for '{name}' after repeated failures")
        try:
            with span("mcp.tool_call", tool=name):
                raw = await asyncio.wait_for(
                    self.tools[name].ainvoke(args), timeout=timeout_s or self.settings.mcp_timeout_s
                )
        except Exception as e:
            self._fails[name] = self._fails.get(name, 0) + 1
            msg = str(e)
            if isinstance(e, asyncio.TimeoutError):
                msg = "timeout"
            # guard-level refusals (forbidden / invalid input) are not infrastructure failures
            if not msg.startswith(("forbidden", "invalid input")):
                log.warning("mcp_tool_failed", tool=name, error=msg[:200])
            else:
                self._fails[name] = max(0, self._fails[name] - 1)
            return ToolResult(name, False, None, msg[:500], int((time.monotonic() - t0) * 1000))
        self._fails[name] = 0
        return ToolResult(name, True, _decode(raw), "", int((time.monotonic() - t0) * 1000))


async def _maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


def _decode(raw: Any) -> Any:
    """Adapter returns text blocks (JSON) or (content, artifact). Normalise to Python data."""
    if isinstance(raw, tuple) and raw:
        raw = raw[0]
    if isinstance(raw, list):
        texts = [b.get("text", "") if isinstance(b, dict) else str(b) for b in raw]
        raw = "\n".join(texts)
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return raw
    return raw

"""Scripted LLM + toolbox doubles for deterministic tests of the REAL graph (test-only; the app has no such fakes)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from backend.agents.mcp_client import Toolbox, ToolResult
from backend.core.config import Settings
from backend.core.errors import LLMUnavailable
from backend.integrations.llm.base import LLMResponse, StreamEvent, ToolCallRequest, Usage


class ScriptedLLM:
    def __init__(
        self,
        *,
        route: list[str] | None = None,
        chat: list[LLMResponse | Exception] | None = None,
        answer: str = "ok",
        route_error: Exception | None = None,
        stream_error: Exception | None = None,
    ) -> None:
        self.route, self.chat_script, self.answer = route or ["repository_understanding"], list(chat or []), answer
        self.route_error, self.stream_error = route_error, stream_error
        self.prompts: list[list[dict[str, Any]]] = []

    async def chat(self, messages: list[dict[str, Any]], **kw: Any) -> LLMResponse:
        self.prompts.append(messages)
        if not self.chat_script:
            return LLMResponse("done", model="fake")
        r = self.chat_script.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    async def stream(self, messages: list[dict[str, Any]], **kw: Any) -> AsyncIterator[StreamEvent]:
        self.prompts.append(messages)
        if self.stream_error:
            raise self.stream_error
        for w in self.answer.split(" "):
            yield StreamEvent("token", text=w + " ")
        yield StreamEvent("done", model="fake", usage=Usage())

    async def structured(self, messages: list[dict[str, Any]], schema: Any, **kw: Any) -> Any:
        if self.route_error:
            raise self.route_error
        return schema(agents=self.route, reason="scripted")

    async def aclose(self) -> None: ...


def call(name: str, **args: Any) -> LLMResponse:
    return LLMResponse("", [ToolCallRequest("c1", name, args)], model="fake")


def text(t: str) -> LLMResponse:
    return LLMResponse(t, model="fake")


class FakeToolbox(Toolbox):
    def __init__(self, results: dict[str, Any], tool_names: set[str] | None = None) -> None:
        super().__init__(Settings(devpilot_env="test", auth_mode="dev", dev_auth_secret="x" * 40, _env_file=None))
        self.results, self.calls = results, []
        self._names = tool_names or set(results)

    def names(self) -> list[str]:
        return sorted(self._names)

    def openai_specs(self, allow: set[str] | None = None) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": n,
                    "description": "d",
                    "parameters": {
                        "type": "object",
                        "properties": {"repo": {"type": "string"}, "query": {"type": "string"}},
                    },
                },
            }
            for n in sorted(self._names)
            if allow is None or n in allow
        ]

    async def call(
        self, name: str, args: dict[str, Any], *, allow: set[str] | None = None, timeout_s: float | None = None
    ) -> ToolResult:
        self.calls.append((name, args))
        if allow is not None and name not in allow:
            return ToolResult(name, False, None, f"tool '{name}' is not available to this agent")
        r = self.results.get(name)
        if isinstance(r, Exception):
            return ToolResult(name, False, None, str(r))
        return ToolResult(name, True, r, "", 5)


SEARCH_HIT = {
    "hits": [
        {
            "n": 1,
            "repo": "o/r",
            "branch": "main",
            "path": "src/app/auth.py",
            "symbol": "check_token",
            "chunk_type": "function",
            "start_line": 10,
            "end_line": 25,
            "commit_sha": "abcdef1234567890",
            "score": 0.9,
            "text": "def check_token(t):\n    return verify(t)",
        }
    ],
    "evidence_ok": True,
}


async def run_graph(
    llm: Any,
    toolbox: Toolbox,
    *,
    task: str = "how does auth work?",
    repo: str = "o/r",
    mode: str = "chat",
    index_info: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[tuple[str, dict[str, Any]]]]:
    from backend.agents.graph import build_graph
    from backend.agents.state import RunContext

    events: list[tuple[str, dict[str, Any]]] = []

    async def emit(ev: str, data: dict[str, Any]) -> None:
        events.append((ev, data))

    ctx = RunContext(llm=llm, toolbox=toolbox, emit=emit, run_id="r1", trace_id="t1")
    final = await build_graph(ctx).ainvoke(
        {
            "task": task,
            "mode": mode,
            "user": {"id": "u", "email": "e", "role": "DEVELOPER"},
            "repo": repo,
            "branch": "main",
            "history": [],
            "memory_context": "",
            "index_info": index_info or {},
            "done": [],
            "notes": [],
            "evidence": [],
            "tool_trace": [],
            "errors": [],
            "approvals": [],
        }
    )
    return final, events


_ = (LLMUnavailable,)

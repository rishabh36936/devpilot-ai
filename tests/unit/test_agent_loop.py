"""Unit tests: agent loop with a scripted model (spec 002, slice 3)."""

from __future__ import annotations

from typing import Any

from backend.agent.loop import MAX_TOOL_CALLS, run_agent
from backend.docstore.chroma_store import Hit
from backend.integrations.llm.base import LLMResponse, ToolCallRequest
from backend.retrieve.search import Retrieval
from backend.tools.calculator import calculate
from backend.tools.registry import ToolRegistry, ToolSpec

NOT_FOUND = "I couldn't find this in the knowledge base."


class ScriptedLLM:
    """Returns scripted responses in order. An Exception item is raised instead."""

    def __init__(self, *script: LLMResponse | Exception) -> None:
        self.script = list(script)
        self.seen: list[list[dict[str, Any]]] = []

    async def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        self.seen.append(list(messages))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _text(content: str) -> LLMResponse:
    return LLMResponse(content=content)


def _call(call_id: str, name: str, args: dict[str, Any]) -> LLMResponse:
    return LLMResponse(content="", tool_calls=[ToolCallRequest(id=call_id, name=name, arguments=args)])


def _registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolSpec(name="calculator", description="", parameters={}, fn=lambda expression: calculate(expression))
    )
    return registry


def _hit(n: int) -> Hit:
    return Hit(id="id" + str(n), text="fact " + str(n), file="doc.md", page=0, chunk_index=n, score=0.9)


def _grounded() -> Retrieval:
    return Retrieval(hits=[_hit(0)], best_score=0.9, grounded=True)


def _empty() -> Retrieval:
    return Retrieval(hits=[], best_score=0.2, grounded=False)


async def _collect(gen) -> list[dict[str, Any]]:
    return [event async for event in gen]


def _final(events: list[dict[str, Any]]) -> dict[str, Any]:
    assert events[-1]["type"] == "final"
    return events[-1]


async def test_tool_call_then_answer_from_tool_result():
    llm = ScriptedLLM(_call("c1", "calculator", {"expression": "1500*0.15"}), _text("The result is 225."))
    events = await _collect(run_agent("what is 15% of 1500?", _empty(), llm, _registry()))
    kinds = [e["type"] for e in events]
    assert kinds == ["tool_call", "tool_result", "final"]
    assert events[1]["ok"] and events[1]["output"]["result"] == 225.0
    final = _final(events)
    assert final["status"] == "answered"
    assert final["tools_used"] == ["calculator"]


async def test_failed_tool_is_visible_and_answer_without_evidence_is_not_found():
    llm = ScriptedLLM(_call("c1", "calculator", {"expression": "1/0"}), _text("It is 42."))
    events = await _collect(run_agent("q", _empty(), llm, _registry()))
    result_event = next(e for e in events if e["type"] == "tool_result")
    assert result_event["ok"] is False
    assert "division by zero" in result_event["error"]
    final = _final(events)
    assert final["status"] == "not_found"
    assert final["text"] == NOT_FOUND


async def test_uncited_answer_with_no_tools_is_not_found():
    llm = ScriptedLLM(_text("Sure, it is blue."))
    final = _final(await _collect(run_agent("q", _grounded(), llm, _registry())))
    assert final["status"] == "not_found"


async def test_cited_answer_from_sources_is_answered():
    llm = ScriptedLLM(_text("It is blue [S1]."))
    final = _final(await _collect(run_agent("q", _grounded(), llm, _registry())))
    assert final["status"] == "answered"
    assert final["citations"][0]["number"] == 1


async def test_model_reporting_not_found_is_not_found():
    llm = ScriptedLLM(_text(NOT_FOUND))
    final = _final(await _collect(run_agent("q", _empty(), llm, _registry())))
    assert final["status"] == "not_found"


async def test_model_failure_yields_error_state():
    llm = ScriptedLLM(RuntimeError("upstream 503"))
    final = _final(await _collect(run_agent("q", _grounded(), llm, _registry())))
    assert final["status"] == "error"


async def test_tool_call_limit_stops_runaway_loops():
    many = [
        ToolCallRequest(id="c" + str(i), name="calculator", arguments={"expression": "1+1"})
        for i in range(MAX_TOOL_CALLS + 3)
    ]
    llm = ScriptedLLM(LLMResponse(content="", tool_calls=many), _text("done"))
    events = await _collect(run_agent("q", _empty(), llm, _registry()))
    executed = [e for e in events if e["type"] == "tool_call"]
    assert len(executed) == MAX_TOOL_CALLS
    limited = [e for e in events if e["type"] == "tool_result" and not e["ok"]]
    assert len(limited) == 3
    assert all("limit" in e["error"] for e in limited)

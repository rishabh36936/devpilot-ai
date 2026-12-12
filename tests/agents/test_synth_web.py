from __future__ import annotations

from typing import Any

from backend.agents.evidence import extract_evidence, merge_evidence
from backend.agents.state import RunContext
from backend.agents.synthesizer import _sources_block, synthesize_node
from backend.core.errors import LLMUnavailable
from backend.integrations.llm.base import StreamEvent, Usage
from tests.agents.fakes import FakeToolbox

WEB = {
    "results": [
        {"title": "Python (language)", "url": "https://en.wikipedia.org/wiki/Python", "snippet": "A language."},
        {"title": "Python docs", "url": "https://docs.python.org/3/", "snippet": "Official docs."},
    ]
}


class _Stream:
    """LLM double: streams some tokens, then optionally fails (answer interrupted mid-way)."""

    def __init__(self, parts: list[str], fail: Exception | None = None) -> None:
        self.parts, self.fail, self.prompts = parts, fail, []

    async def stream(self, messages: list[dict[str, Any]], **kw: Any):  # type: ignore[no-untyped-def]
        self.prompts.append(messages)
        for p in self.parts:
            yield StreamEvent("token", text=p)
        if self.fail:
            raise self.fail
        yield StreamEvent("done", model="fake", usage=Usage())

    async def chat(self, messages: list[dict[str, Any]], **kw: Any) -> Any:
        raise LLMUnavailable("unused")

    async def structured(self, messages: list[dict[str, Any]], schema: Any, **kw: Any) -> Any:
        raise LLMUnavailable("unused")

    async def aclose(self) -> None: ...


def _ctx(llm: Any, events: list[tuple[str, dict[str, Any]]]) -> RunContext:
    async def emit(ev: str, data: dict[str, Any]) -> None:
        events.append((ev, data))

    return RunContext(llm=llm, toolbox=FakeToolbox({}), emit=emit, run_id="r", trace_id="t")


def _web_evidence() -> list[dict[str, Any]]:
    return merge_evidence([], extract_evidence("web_search", WEB, "", ""))


def test_web_sources_are_numbered_with_a_clear_header():
    block = _sources_block(_web_evidence())
    assert "[1] web: Python (language) <https://en.wikipedia.org/wiki/Python>" in block
    assert "[2] web: Python docs <https://docs.python.org/3/>" in block


async def test_web_answer_keeps_markers_and_numbered_sources():
    events: list[tuple[str, dict[str, Any]]] = []
    llm = _Stream(["Python is a language [1]. Docs are at [2]. Made up [9]."])
    state: Any = {"task": "what is python?", "evidence": _web_evidence(), "notes": [], "errors": []}
    out = await synthesize_node(state, _ctx(llm, events))
    assert "[1]" in out["final_answer"] and "[2]" in out["final_answer"]
    assert "[9]" not in out["final_answer"]  # invented citation stripped
    assert [c["n"] for c in out["citations"]] == [1, 2]
    assert out["citations"][0]["path"] == "https://en.wikipedia.org/wiki/Python"


async def test_no_evidence_gives_best_effort_answer_with_no_citation_markers():
    events: list[tuple[str, dict[str, Any]]] = []
    llm = _Stream(["Generally, X is Y [1].\nNot found: no sources confirmed this."])
    state: Any = {"task": "what is x?", "evidence": [], "notes": [], "errors": [], "repo": "o/r"}
    out = await synthesize_node(state, _ctx(llm, events))
    assert "Not found" in out["final_answer"]
    assert "[1]" not in out["final_answer"] and "enough evidence" not in out["final_answer"]
    assert out["citations"] == [] and out["answer_meta"]["evidence_ok"] is False
    assert "Do NOT use [n] citation markers" in llm.prompts[0][0]["content"]


async def test_interrupted_stream_reports_an_error_and_keeps_partial_text():
    events: list[tuple[str, dict[str, Any]]] = []
    llm = _Stream(["Partial answer [1]"], fail=LLMUnavailable("down"))
    state: Any = {"task": "q", "evidence": _web_evidence(), "notes": [], "errors": []}
    out = await synthesize_node(state, _ctx(llm, events))
    assert any(e == "error" for e, _ in events)
    assert "Partial answer" in out["final_answer"] and "interrupted" in out["final_answer"]

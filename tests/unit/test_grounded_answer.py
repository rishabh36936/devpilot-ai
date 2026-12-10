"""Unit tests: grounded answer rules with a fake model (spec 002, slice 2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.answer.grounded import ERROR_TEXT, NOT_FOUND, answer_question, build_messages, check_citations
from backend.docstore.chroma_store import Hit
from backend.retrieve.search import Retrieval


def _hit(n: int, score: float = 0.9) -> Hit:
    return Hit(id="id" + str(n), text="fact " + str(n), file="doc" + str(n) + ".md", page=n, chunk_index=n, score=score)


@dataclass
class FakeResponse:
    content: str


class FakeLLM:
    def __init__(self, reply: str | Exception) -> None:
        self.reply = reply
        self.calls: list[list[dict[str, Any]]] = []

    async def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> FakeResponse:
        self.calls.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return FakeResponse(content=self.reply)


def _grounded(*hits: Hit) -> Retrieval:
    return Retrieval(hits=list(hits), best_score=max(h.score for h in hits), grounded=True)


EMPTY = Retrieval(hits=[], best_score=0.3, grounded=False)


async def test_no_support_never_calls_the_model():
    llm = FakeLLM("should not be used")
    result = await answer_question("anything", EMPTY, llm)
    assert result.status == "not_found"
    assert result.text == NOT_FOUND
    assert llm.calls == []


async def test_valid_citation_is_kept():
    llm = FakeLLM("Refunds take 30 days [S1].")
    result = await answer_question("refunds?", _grounded(_hit(1), _hit(2)), llm)
    assert result.status == "answered"
    assert [c.number for c in result.citations] == [1]
    assert (result.citations[0].file, result.citations[0].page) == ("doc1.md", 1)


async def test_citation_outside_retrieved_set_is_dropped():
    llm = FakeLLM("Fact one [S1] and an invented one [S9].")
    result = await answer_question("q", _grounded(_hit(1)), llm)
    assert result.status == "answered"
    assert [c.number for c in result.citations] == [1]
    assert result.dropped_citations == [9]


async def test_answer_without_valid_citation_is_not_shown():
    llm = FakeLLM("The answer is 42, trust me.")
    result = await answer_question("q", _grounded(_hit(1)), llm)
    assert result.status == "not_found"
    assert result.text == NOT_FOUND


async def test_model_reporting_not_found_is_not_found():
    llm = FakeLLM(NOT_FOUND)
    result = await answer_question("q", _grounded(_hit(1)), llm)
    assert result.status == "not_found"
    assert result.citations == []


async def test_provider_failure_returns_error_state():
    llm = FakeLLM(RuntimeError("upstream 503"))
    result = await answer_question("q", _grounded(_hit(1)), llm)
    assert result.status == "error"
    assert result.text == ERROR_TEXT


def test_prompt_labels_sources_and_question():
    messages = build_messages("What is X?", [_hit(1), _hit(2)])
    assert messages[0]["role"] == "system"
    user = messages[1]["content"]
    assert "[S1] (doc1.md, page 1, chunk 1)" in user
    assert "[S2] (doc2.md, page 2, chunk 2)" in user
    assert user.endswith("QUESTION: What is X?")


def test_check_citations_separates_valid_and_dropped():
    used, dropped = check_citations("A [S2] B [S7] C [S2]", [_hit(1), _hit(2)])
    assert [c.number for c in used] == [2]
    assert dropped == [7]

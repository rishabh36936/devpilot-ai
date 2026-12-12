"""Stripping of reasoning and raw tool-call markup from model output (whole text and streamed chunks)."""

from __future__ import annotations

import pytest

from backend.agents.markup import MarkupStripper, strip_markup


def _stream(text: str, size: int) -> str:
    s = MarkupStripper()
    parts = [s.feed(text[i : i + size]) for i in range(0, len(text), size)]
    return "".join(parts) + s.flush()


TOOL_BLOCK = (
    'Signer.sign wraps the value.\n<tool_call>\n<function name="search_indexed_repository">'
    '<parameter name="query">sign</parameter></function>\n</tool_call>\nSee [1].'
)


def test_strips_tool_call_block_from_whole_text():
    out = strip_markup(TOOL_BLOCK)
    assert "tool_call" not in out and "parameter" not in out and "function" not in out
    assert out.startswith("Signer.sign wraps the value.")
    assert out.endswith("See [1].")


def test_strips_bare_parameter_and_function_tags():
    out = strip_markup('Use <parameter name="q">x</parameter> here.')
    assert out == "Use here."


def test_strips_reasoning_blocks_and_unclosed_leading_tag():
    assert strip_markup("<think>plan it</think>\nAnswer.") == "Answer."
    assert strip_markup("<thinking>We need to answer first") == ""


def test_unclosed_tool_call_is_dropped_to_end():
    assert strip_markup("Answer.\n<tool_call><function name='x'>") == "Answer.\n"


def test_plain_answer_is_unchanged():
    text = "Use `Signer.sign(value)` in signer.py [1]. a < b and x <= y."
    assert strip_markup(text) == text


@pytest.mark.parametrize("size", [1, 2, 3, 5, 7, 50])
def test_streaming_matches_whole_text_for_any_chunk_size(size):
    assert _stream(TOOL_BLOCK, size) == strip_markup(TOOL_BLOCK)


@pytest.mark.parametrize("size", [1, 4])
def test_streaming_plain_text_passes_through_including_lt(size):
    text = "compare a < b, then <b>bold</b> and done"
    assert _stream(text, size) == text


def test_streaming_holds_back_partial_tag_until_resolved():
    s = MarkupStripper()
    assert s.feed("Hello <tool_") == "Hello "  # possible markup start: held
    assert s.feed("call>x</tool_call> world") == "world"


def test_streaming_unresolved_partial_tag_is_released_on_flush():
    s = MarkupStripper()
    assert s.feed("value <to") == "value "
    assert s.flush() == "<to"


def test_streaming_unclosed_block_is_dropped_on_flush():
    s = MarkupStripper()
    out = s.feed("Answer. <tool_call>partial") + s.flush()
    assert out == "Answer. "


async def test_synthesizer_never_emits_tool_markup_as_tokens():
    from backend.agents.synthesizer import synthesize_node
    from tests.agents.test_synth_web import _ctx, _Stream, _web_evidence

    events: list[tuple[str, dict]] = []
    # the tool-call block is split across several model chunks
    parts = ["Python is a language [1]. ", "<tool_", "call>\n<function name='x'>", "<parameter name='q'>",
             "</parameter></function></tool_call>", " Docs are at [2]."]
    state: dict = {"task": "what is python?", "evidence": _web_evidence(), "notes": [], "errors": []}
    out = await synthesize_node(state, _ctx(_Stream(parts), events))  # type: ignore[arg-type]
    streamed = "".join(d["text"] for e, d in events if e == "token")
    assert "tool_call" not in streamed and "parameter" not in streamed
    assert "tool_call" not in out["final_answer"] and "parameter" not in out["final_answer"]
    assert "[1]" in out["final_answer"] and "[2]" in out["final_answer"]

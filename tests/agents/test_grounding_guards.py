"""Grounding and error-surface guards: no raw exception text in streams, no false index claims when retrieval is empty."""

from __future__ import annotations

from typing import Any

from backend.agents.runtime import friendly_tool_error
from backend.agents.synthesizer import REPO_NO_EVIDENCE_EXTRA, _index_footer, synthesize_node
from tests.agents.test_synth_web import _ctx, _Stream

INDEXED = {
    "branch": "main",
    "indexed_commit": "672971d6aa11",
    "head_commit": "672971d6aa11",
    "stale": False,
}


def test_internal_tool_error_is_not_exposed_raw():
    msg = friendly_tool_error("internal_error: tool 'search_indexed_repository' failed (RuntimeError)")
    assert "RuntimeError" not in msg and "internal_error" not in msg
    assert "failed" in msg


def test_tool_error_categories_are_readable():
    assert "timed out" in friendly_tool_error("timeout")
    assert "refused" in friendly_tool_error("forbidden: no access")
    assert "disabled" in friendly_tool_error("circuit open for 'read_file' after repeated failures")
    assert "not available" in friendly_tool_error("tool 'x' is not available to this agent")
    assert friendly_tool_error("") == "The tool call failed."


def test_footer_does_not_claim_indexed_answer_without_evidence():
    footer = _index_footer({"index_info": INDEXED}, has_evidence=False)
    assert "not grounded in repository code" in footer
    assert "answered from indexed commit" not in footer


def test_footer_cites_commit_when_evidence_exists():
    footer = _index_footer({"index_info": INDEXED}, has_evidence=True)
    assert "answered from indexed commit `672971d6`" in footer


async def test_repo_without_evidence_forbids_naming_repo_files():
    events: list[tuple[str, dict[str, Any]]] = []
    llm = _Stream(["It lives in src/itsdangerous/signer.py [1]."])
    state: Any = {
        "task": "where is signing?",
        "evidence": [],
        "notes": [],
        "errors": [],
        "repo": "pallets/itsdangerous",
        "branch": "main",
        "index_info": INDEXED,
    }
    out = await synthesize_node(state, _ctx(llm, events))
    system = llm.prompts[0][0]["content"]
    assert REPO_NO_EVIDENCE_EXTRA.strip() in system
    assert "answered from indexed commit" not in out["final_answer"]
    assert "not grounded in repository code" in out["final_answer"]
    assert out["citations"] == []

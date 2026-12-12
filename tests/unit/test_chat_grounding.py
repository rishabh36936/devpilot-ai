from __future__ import annotations

import pytest

from backend.agents import supervisor
from backend.agents.state import RunContext
from backend.agents.synthesizer import _index_footer


class _Emit:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    async def __call__(self, ev: str, data: dict) -> None:
        self.events.append((ev, data))


def _ctx() -> tuple[RunContext, _Emit]:
    emit = _Emit()
    ctx = RunContext(llm=None, toolbox=None, emit=emit, run_id="r", trace_id="t", fast_model="")  # type: ignore[arg-type]
    return ctx, emit


@pytest.mark.asyncio
async def test_unindexed_repo_routes_to_web_general_agent() -> None:
    ctx, _ = _ctx()
    state = {
        "task": "Give me an overview of this repository in detail with its structure and entry points",
        "mode": "chat",
        "repo": "cli/cli",
        "history": [],
        "index_info": {"branch": "trunk", "indexed_commit": ""},
    }
    out = await supervisor.supervisor_node(state, ctx)  # type: ignore[arg-type]
    assert out["plan"] == ["general_knowledge"]
    assert out["route_source"] == "no_index"


def test_web_footer_does_not_claim_index() -> None:
    footer = _index_footer({"route_source": "no_index", "index_info": {"branch": "trunk", "indexed_commit": ""}})
    assert "web search" in footer
    assert "indexed commit" not in footer


def test_indexed_footer_names_commit() -> None:
    footer = _index_footer({"route_source": "llm", "index_info": {"branch": "main", "indexed_commit": "abcdef1234"}})
    assert "abcdef12" in footer

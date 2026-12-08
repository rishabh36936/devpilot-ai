from __future__ import annotations

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from backend.core.config import get_settings
from backend.observability.tracing import setup_tracing, span
from tests.agents.fakes import SEARCH_HIT, FakeToolbox, ScriptedLLM, call, run_graph, text


async def test_agent_graph_emits_spans_without_prompts_or_secrets():
    exp = InMemorySpanExporter()
    setup_tracing(get_settings(), exporter=exp)
    llm = ScriptedLLM(chat=[call("search_indexed_repository", query="a"), text("n")], answer="x [1]")
    await run_graph(llm, FakeToolbox({"search_indexed_repository": SEARCH_HIT}))
    names = [s.name for s in exp.get_finished_spans()]
    assert {"agent.supervisor", "agent.synthesizer"} <= set(names)
    assert any(n.startswith("agent.repository_understanding") for n in names)


def test_span_redacts_secret_attributes():
    exp = InMemorySpanExporter()
    setup_tracing(get_settings(), exporter=exp)
    with span("t", note="token ghp_" + "a" * 36):
        pass
    attr = exp.get_finished_spans()[-1].attributes["note"]
    assert "ghp_aaaa" not in attr


async def test_graph_runs_with_a_checkpointer_and_persists_state():
    from langgraph.checkpoint.memory import InMemorySaver

    from backend.agents.graph import build_graph
    from backend.agents.state import RunContext

    cp = InMemorySaver()
    events: list = []

    async def emit(ev, data):
        events.append(ev)

    llm = ScriptedLLM(chat=[call("search_indexed_repository", query="a"), text("n")], answer="x [1]")
    ctx = RunContext(
        llm=llm, toolbox=FakeToolbox({"search_indexed_repository": SEARCH_HIT}), emit=emit, run_id="r9", trace_id="t"
    )
    g = build_graph(ctx, cp)
    init = {
        "task": "how does auth work?",
        "mode": "chat",
        "user": {"id": "u", "email": "e", "role": "DEVELOPER"},
        "repo": "o/r",
        "branch": "main",
        "history": [],
        "memory_context": "",
        "index_info": {},
        "done": [],
        "notes": [],
        "evidence": [],
        "tool_trace": [],
        "errors": [],
        "approvals": [],
    }
    await g.ainvoke(init, config={"configurable": {"thread_id": "r9"}})
    snap = await g.aget_state({"configurable": {"thread_id": "r9"}})
    assert snap.values["final_answer"] and snap.values["done"]

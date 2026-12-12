"""LangGraph orchestration: supervisor -> (dispatcher loop over needed specialists) -> synthesizer."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from backend.agents.runtime import run_agent_by_name
from backend.agents.state import AgentState, RunContext
from backend.agents.supervisor import supervisor_node
from backend.agents.synthesizer import synthesize_node
from backend.observability.logging import get_logger
from backend.observability.tracing import span

log = get_logger("graph")
Node = Callable[[AgentState], Awaitable[dict[str, Any]]]


def next_agent(state: AgentState) -> str:
    done = set(state.get("done", []))
    for a in state.get("plan", []):
        if a not in done:
            return a
    return "synthesize"


def build_graph(ctx: RunContext, checkpointer: Any = None) -> Any:
    g: StateGraph = StateGraph(AgentState)

    async def sup(state: AgentState) -> dict[str, Any]:
        with span("agent.supervisor", run_id=ctx.run_id):
            return await supervisor_node(state, ctx)

    async def dispatch(state: AgentState) -> dict[str, Any]:
        name = next_agent(state)
        if name == "synthesize":
            return {}
        try:
            with span(f"agent.{name}", run_id=ctx.run_id):
                return await run_agent_by_name(name, state, ctx)
        except Exception as e:  # one failing specialist must not kill the run
            log.warning("agent_failed", agent=name, error=f"{type(e).__name__}: {str(e)[:200]}")
            await ctx.emit("error", {"agent": name, "message": f"The {name} step failed; continuing without it."})
            return {
                "done": [name],
                "errors": [f"{name}: step failed"],
                "notes": [{"agent": name, "summary": "", "tool_calls": 0, "ok": False, "handoff": ""}],
            }

    async def synth(state: AgentState) -> dict[str, Any]:
        with span("agent.synthesizer", run_id=ctx.run_id):
            return await synthesize_node(state, ctx)

    g.add_node("supervisor", sup)
    g.add_node("dispatch", dispatch)
    g.add_node("synthesize", synth)
    g.add_edge(START, "supervisor")
    g.add_edge("supervisor", "dispatch")
    g.add_conditional_edges(
        "dispatch",
        lambda s: "synthesize" if next_agent(s) == "synthesize" else "dispatch",
        {"dispatch": "dispatch", "synthesize": "synthesize"},
    )
    g.add_edge("synthesize", END)
    return g.compile(checkpointer=checkpointer)

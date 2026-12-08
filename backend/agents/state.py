"""Typed LangGraph state + run context (event emission, toolbox, LLM)."""

from __future__ import annotations

import operator
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from backend.agents.mcp_client import Toolbox
from backend.integrations.llm.base import LLMProvider

AGENT_NAMES = (
    "repository_understanding",
    "bug_investigation",
    "code_review",
    "testing",
    "ci_cd_analysis",
    "documentation",
    "security_analysis",
)


class AgentNote(TypedDict):
    agent: str
    summary: str
    tool_calls: int
    ok: bool
    handoff: str


class AgentState(TypedDict, total=False):
    task: str
    mode: str  # chat|bug|review|ci
    user: dict[str, str]  # id, email, role (never tokens)
    repo: str
    branch: str
    history: list[dict[str, str]]
    memory_context: str
    structure_context: str
    index_info: dict[str, Any]  # indexed_commit / head_commit / stale for the selected branch
    plan: list[str]
    route_reason: str
    route_source: str  # llm | heuristic_fallback | forced
    done: Annotated[list[str], operator.add]
    notes: Annotated[list[AgentNote], operator.add]
    evidence: list[dict[str, Any]]  # numbered globally in discovery order
    tool_trace: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[str], operator.add]
    security_findings: list[str]
    approvals: list[dict[str, Any]]
    final_answer: str
    citations: list[dict[str, Any]]
    answer_meta: dict[str, Any]
    step: int
    complexity: str  # simple | lookup | standard (see backend.core.model_routing)
    complexity_reason: str


Emit = Callable[[str, dict[str, Any]], Awaitable[None]]


@dataclass
class RunContext:
    llm: LLMProvider
    toolbox: Toolbox
    emit: Emit
    run_id: str
    trace_id: str
    max_agents: int = 4
    fast_model: str | None = None  # cheap tier for routing / simple answers
    timings: dict[str, int] = field(default_factory=dict)
    models_used: set[str] = field(default_factory=set)

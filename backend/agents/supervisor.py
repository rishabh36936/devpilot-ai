"""Supervisor/Router: decides which specialists are needed (LLM structured output, with a flagged heuristic fallback)."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from backend.agents.specs import SPECS
from backend.agents.state import AgentState, RunContext
from backend.core.model_routing import classify
from backend.observability.logging import get_logger

log = get_logger("supervisor")

AgentLiteral = Literal[
    "repository_understanding",
    "bug_investigation",
    "code_review",
    "testing",
    "ci_cd_analysis",
    "documentation",
    "security_analysis",
    "none",
]


class RoutePlan(BaseModel):
    agents: list[AgentLiteral] = Field(
        min_length=1,
        max_length=3,
        description="Smallest set of specialists needed, in execution order. Use ['none'] for greetings/general questions needing no repository access.",
    )
    reason: str = Field(max_length=300)


ROUTER_PROMPT = """You are the router of an engineering assistant. Choose the SMALLEST set of specialist agents (max 3, ordered) for the user's request.
- repository_understanding: how code is structured / how something works / where something is
- bug_investigation: errors, stack traces, defects, "why does X fail/crash"
- code_review: review a pull request or a change
- testing: write or improve unit tests / coverage
- ci_cd_analysis: GitHub Actions / pipeline / build failures
- documentation: write or update docs/README/docstrings
- security_analysis: vulnerabilities, secrets, unsafe patterns
- none: greetings or general programming questions that need no repository access
A repository is {repo_state}. If no repository is selected, only 'none' makes sense."""

_RULES: list[tuple[str, str]] = [
    (r"workflow|pipeline|github actions|\bci\b|build (?:fail|broke)|run #?\d+", "ci_cd_analysis"),
    (r"traceback|exception|stack ?trace|\berror\b|crash|bug|fails?\b|not working|regression", "bug_investigation"),
    (r"review|pull request|\bpr\b #?\d*|diff|code smell", "code_review"),
    (r"unit test|junit|mockito|pytest|test case|coverage|write tests?", "testing"),
    (r"readme|document|docstring|javadoc|api docs", "documentation"),
    (r"secur|vulnerab|secret|injection|cve|xss|csrf|credential", "security_analysis"),
]


def heuristic_route(task: str, has_repo: bool) -> list[str]:
    if not has_repo:
        return ["none"]
    t = task.lower()
    explanatory = bool(
        re.match(r"\s*(how (?:does|do|is|are)|what (?:is|are|does)|where (?:is|are|does)|explain|describe|which)", t)
    )
    picked = [
        agent
        for rx, agent in _RULES
        if re.search(rx, t)
        and not (
            explanatory
            and agent == "bug_investigation"
            and not re.search(r"traceback|stack ?trace|crash|fails?\b|not working|regression", t)
        )
    ]
    return list(dict.fromkeys(picked))[:2] or ["repository_understanding"]


FORCED = {"bug": ["bug_investigation"], "review": ["code_review", "security_analysis"], "ci": ["ci_cd_analysis"]}


async def supervisor_node(state: AgentState, ctx: RunContext) -> dict[str, object]:
    await ctx.emit("agent_start", {"agent": "supervisor", "title": "Supervisor"})
    has_repo = bool(state.get("repo"))
    source = "llm"
    mode = state.get("mode", "chat")
    cx = classify(state["task"], has_repo=has_repo, mode=mode, history_turns=len(state.get("history", [])))
    if mode in FORCED and has_repo:
        plan, reason, source = FORCED[mode], f"{mode} workflow selected by the user", "forced"
    elif cx.tier == "simple":  # zero-token routing: no router call, no agents
        plan, reason, source = ["none"], f"{cx.reason}; answered directly by the fast model", "rule"
    else:
        try:
            rp = await ctx.llm.structured(
                [
                    {
                        "role": "system",
                        "content": ROUTER_PROMPT.format(repo_state="selected" if has_repo else "NOT selected"),
                    },
                    {"role": "user", "content": state["task"][:1500]},
                ],
                RoutePlan,
                model=ctx.fast_model,  # routing is a cheap classification task
                max_tokens=250,
                purpose="route",
            )
            plan, reason = [a for a in rp.agents], rp.reason
        except Exception as e:
            log.warning("router_llm_failed", error=f"{type(e).__name__}: {str(e)[:150]}")
            plan, reason, source = (
                heuristic_route(state["task"], has_repo),
                "LLM router unavailable; keyword fallback used",
                "heuristic_fallback",
            )
    plan = [a for a in dict.fromkeys(plan) if a in SPECS or a == "none"]
    if "none" in plan or not has_repo:
        plan = []
    plan = plan[: ctx.max_agents] or ([] if not has_repo else ["repository_understanding"])
    await ctx.emit(
        "route",
        {
            "plan": plan,
            "reason": reason,
            "source": source,
            "complexity": cx.tier,
            "complexity_reason": cx.reason,
            "answer_tier": "fast" if cx.use_fast_answer and ctx.fast_model else "standard",
        },
    )
    await ctx.emit("agent_done", {"agent": "supervisor", "ms": 0, "ok": True})
    return {
        "plan": plan,
        "route_reason": reason,
        "route_source": source,
        "step": 0,
        "complexity": cx.tier,
        "complexity_reason": cx.reason,
    }

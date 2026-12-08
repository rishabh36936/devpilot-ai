"""Pick the cheapest tier that can do the job. No LLM call: a deterministic classifier so routing itself costs 0 tokens.

simple   greetings/thanks/small talk, and short general programming questions with no repository selected.
          -> no router LLM call, no agents, answered by the fast model.
lookup   short "where/which/list/show" questions about a selected repo -> normal agents, fast-model synthesis.
standard everything else (bug/review/CI workflows, long or code-heavy prompts, multi-step reasoning).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SMALLTALK = re.compile(
    r"^\s*(hi|hello|hey|yo|thanks?|thank you|thx|ok(ay)?|cool|great|nice|good (morning|evening|afternoon)|bye|"
    r"who are you|what can you do|help)\b[\s!.?]*$",
    re.I,
)
_HEAVY = re.compile(
    r"\b(design|architect|refactor|migrate|optimi[sz]e|debug|investigate|root cause|compare|trade-?offs?|"
    r"review|security|vulnerab|performance|why (does|is|did)|step by step|implement|write (a|the|me)|generate|"
    r"unit tests?|race condition|deadlock)\b",
    re.I,
)
_CODEY = re.compile(r"```|traceback|exception in|\bat [\w.$]+\(|\.(java|py|ts|js|go|rs|kt)\b:\d+")
_LOOKUP = re.compile(r"^\s*(where|which|list|show|find|what (file|class|module|function|version))\b", re.I)


@dataclass(frozen=True)
class Complexity:
    tier: str  # simple | lookup | standard
    reason: str

    @property
    def use_fast_answer(self) -> bool:
        return self.tier in ("simple", "lookup")


def classify(task: str, *, has_repo: bool, mode: str = "chat", history_turns: int = 0) -> Complexity:
    t = task.strip()
    if mode != "chat":
        return Complexity("standard", f"{mode} workflow needs the full agent stack")
    if _CODEY.search(t) or len(t) > 400:
        return Complexity("standard", "long or code-heavy request")
    if _SMALLTALK.match(t):
        return Complexity("simple", "small talk")
    if _HEAVY.search(t):
        return Complexity("standard", "needs multi-step reasoning")
    if not has_repo and len(t) <= 280:
        return Complexity("simple", "short general question, no repository")
    if has_repo and len(t) <= 180 and _LOOKUP.match(t):
        return Complexity("lookup", "short repository lookup")
    return Complexity("standard", "default")

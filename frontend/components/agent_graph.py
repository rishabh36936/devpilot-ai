"""Live LangGraph run diagram: START -> supervisor -> specialist agents (dispatch loop) -> synthesizer -> END."""

from __future__ import annotations

_COLORS = {
    "pending": ("#f1f3f5", "#868e96", "#495057"),
    "active": ("#fff3bf", "#f59f00", "#664d03"),
    "done": ("#d3f9d8", "#2f9e44", "#1b4d2a"),
    "failed": ("#ffe3e3", "#e03131", "#7a1c1c"),
}


def _node(nid: str, label: str, state: str) -> str:
    fill, line, font = _COLORS[state]
    return f'"{nid}" [label="{label}", style="filled,rounded", shape=box, fillcolor="{fill}", color="{line}", fontcolor="{font}"];'


def build_dot(plan: list[str], states: dict[str, str], titles: dict[str, str] | None = None) -> str:
    """states: node id -> pending|active|done|failed. Node ids: supervisor, <agent names>, synthesizer."""
    titles = titles or {}
    lines = ["digraph G {", "rankdir=LR;", 'bgcolor="transparent";', 'node [fontname="Helvetica", fontsize=11];']
    lines.append('"START" [shape=circle, label="", width=0.15, style=filled, fillcolor="#495057"];')
    lines.append('"END" [shape=doublecircle, label="", width=0.15, style=filled, fillcolor="#495057"];')
    lines.append(_node("supervisor", "Supervisor\\n(route)", states.get("supervisor", "pending")))
    chain = ["supervisor"]
    for a in plan:
        lines.append(_node(a, titles.get(a, a.replace("_", " ").title()), states.get(a, "pending")))
        chain.append(a)
    lines.append(_node("synthesizer", "Synthesizer\\n(answer)", states.get("synthesizer", "pending")))
    chain.append("synthesizer")
    lines.append('"START" -> "supervisor";')
    for a, b in zip(chain, chain[1:], strict=False):
        lines.append(f'"{a}" -> "{b}";')
    lines.append('"synthesizer" -> "END";')
    lines.append("}")
    return "\n".join(lines)

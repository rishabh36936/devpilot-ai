"""Trace a pasted error or stack trace to likely locations in the repository.

Candidates are repo files and lines that a trace frame points at, innermost call first. Nothing is executed. When no
frame maps to a repo file, the result says so instead of guessing.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from backend.analysis.scanner import scan_text
from backend.services.stacktrace import match_frame_to_path, normalise_signature, parse_stack_trace


@dataclass
class Candidate:
    path: str
    line: int
    function: str
    frame_raw: str
    snippet: str
    rule_hits: list[str] = field(default_factory=list)
    confidence: float = 0.5
    explanation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Investigation:
    language: str
    exception: str
    message: str
    signature: str
    frames_total: int
    frames_in_repo: int
    candidates: list[Candidate]
    unmapped_files: list[str]
    note: str

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "candidates": [c.to_dict() for c in self.candidates]}


def _window(text: str, line: int, context: int) -> str:
    lines = text.splitlines()
    lo, hi = max(1, line - context), min(len(lines), line + context)
    return "\n".join(f"{n:>5}  {lines[n - 1]}" for n in range(lo, hi + 1))


def investigate(
    trace_text: str,
    indexed_paths: list[str],
    read_text: Callable[[str], str | None],
    context: int = 3,
    max_candidates: int = 8,
) -> Investigation:
    """Map frames to repo files, innermost first, and show the code around each mapped line."""
    parsed = parse_stack_trace(trace_text)
    sig = normalise_signature(parsed.exception, parsed.message, parsed.frames) if parsed.exception else ""
    cands: list[Candidate] = []
    unmapped: list[str] = []
    seen: set[tuple[str, int]] = set()
    in_repo = 0
    for rank, fr in enumerate(reversed(parsed.frames)):
        path = match_frame_to_path(fr, indexed_paths)
        if path is None:
            if fr.file not in unmapped:
                unmapped.append(fr.file)
            continue
        in_repo += 1
        if (path, fr.line) in seen or len(cands) >= max_candidates:
            continue
        seen.add((path, fr.line))
        text = read_text(path)
        if text is None:
            continue
        hits = [f"{f.rule_id}: {f.title}" for f in scan_text(path, text) if f.line == fr.line]
        conf = 0.6 if rank == 0 else 0.4
        if hits:
            conf = min(0.9, conf + 0.2)
        cands.append(
            Candidate(
                path=path,
                line=fr.line,
                function=fr.function,
                frame_raw=fr.raw,
                snippet=_window(text, fr.line, context),
                rule_hits=hits,
                confidence=round(conf, 2),
                explanation=(
                    "Innermost frame in the repository: the exception was raised at or below this line."
                    if rank == 0
                    else "Outer frame in the repository on the call path. Check whether it passed bad input down."
                ),
            )
        )
    if not parsed.frames:
        note = "No stack frames found in the text. Paste a full trace, or describe the error in the question."
    elif in_repo == 0:
        note = (
            "No frame maps to a file in the indexed repository. The failure may be in a dependency or another service."
        )
    else:
        note = "Candidates are locations the trace points at. They are not a proven root cause."
    return Investigation(
        language=parsed.language,
        exception=parsed.exception,
        message=parsed.message,
        signature=sig,
        frames_total=len(parsed.frames),
        frames_in_repo=in_repo,
        candidates=cands,
        unmapped_files=unmapped,
        note=note,
    )

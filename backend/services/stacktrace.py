"""Deterministic stack-trace parsing (Python / Java / JS-Node). No code is executed."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field


@dataclass
class Frame:
    file: str
    line: int
    function: str
    raw: str
    qualified: str = ""  # Java: package.Class.method


@dataclass
class ParsedTrace:
    language: str
    exception: str
    message: str
    frames: list[Frame] = field(default_factory=list)
    caused_by: list[str] = field(default_factory=list)


_PY_FRAME = re.compile(r'^\s*File "(?P<f>[^"]+)", line (?P<l>\d+), in (?P<fn>\S+)')
_PY_EXC = re.compile(r"^(?P<t>[A-Za-z_][\w.]*(?:Error|Exception|Warning|Exit|Interrupt))(?::\s*(?P<m>.*))?$")
_JAVA_FRAME = re.compile(r"^\s*at\s+(?P<q>[\w.$<>]+)\((?P<f>[\w$.]+\.(?:java|kt|scala|groovy)):(?P<l>\d+)\)")
_JAVA_EXC = re.compile(
    r"^(?:Exception in thread \"[^\"]+\"\s+|Caused by:\s*)?(?P<t>[\w.$]+(?:Exception|Error|Throwable))(?::\s*(?P<m>.*))?$"
)
_JS_FRAME = re.compile(
    r"^\s*at\s+(?:(?P<fn>[^\s(]+)\s+\()?(?P<f>[^():\s]+\.(?:js|ts|jsx|tsx|mjs|cjs)):(?P<l>\d+)(?::\d+)?\)?"
)
_JS_EXC = re.compile(r"^(?P<t>(?:\w+Error|Error|AssertionError|UnhandledPromiseRejection\w*))(?::\s*(?P<m>.*))?$")


def parse_stack_trace(text: str) -> ParsedTrace:
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    frames: list[Frame] = []
    exc, msg, lang = "", "", ""
    caused: list[str] = []
    for ln in lines:
        if m := _PY_FRAME.match(ln):
            lang = lang or "python"
            frames.append(Frame(m["f"], int(m["l"]), m["fn"], ln.strip()))
        elif m := _JAVA_FRAME.match(ln):
            lang = lang or "java"
            q = m["q"]
            frames.append(Frame(m["f"], int(m["l"]), q.rsplit(".", 1)[-1], ln.strip(), qualified=q))
        elif m := _JS_FRAME.match(ln):
            lang = lang or "javascript"
            frames.append(Frame(m["f"], int(m["l"]), m["fn"] or "<anonymous>", ln.strip()))
    candidates = lines if lang in ("java", "javascript") else list(reversed(lines))
    for ln in candidates:
        s = ln.strip()
        if s.startswith("at ") or s.startswith("File "):
            continue
        rx = {"python": _PY_EXC, "java": _JAVA_EXC, "javascript": _JS_EXC}.get(lang)
        for r in [rx] if rx else [_PY_EXC, _JAVA_EXC, _JS_EXC]:
            m = r.match(s) if r else None
            if m:
                exc, msg = m["t"], (m["m"] or "").strip()
                break
        if exc:
            break
    for ln in lines:
        if ln.strip().startswith("Caused by:"):
            caused.append(ln.strip()[10:].strip()[:300])
    return ParsedTrace(lang or "unknown", exc, msg[:500], frames, caused)


def match_frame_to_path(fr: Frame, indexed_paths: list[str]) -> str | None:
    """Map a trace frame to an indexed repo path (suffix match; Java also uses the package directory)."""
    f = fr.file.replace("\\", "/")
    base = posixpath.basename(f)
    cands = [p for p in indexed_paths if posixpath.basename(p) == base]
    if not cands:
        return None
    if fr.qualified:  # com.acme.svc.Foo.bar -> com/acme/svc/Foo.java
        pkg = "/".join(fr.qualified.split(".")[:-2]) if fr.qualified.count(".") >= 2 else ""
        good = [p for p in cands if pkg and f"{pkg}/{base}" in p]
        if good:
            return good[0]
    f = f.lstrip("./")
    best = max(cands, key=lambda p: _common_suffix(p, f))
    return best if _common_suffix(best, f) >= len(base) else None


def _common_suffix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(reversed(a), reversed(b), strict=False):
        if x != y:
            break
        n += 1
    return n


def normalise_signature(exc: str, msg: str, frames: list[Frame]) -> str:
    """Stable incident signature: exception + message with volatile tokens masked + top frame function."""
    m = re.sub(r"0x[0-9a-fA-F]+|\b\d+\b|[0-9a-f]{8,}", "N", msg.lower())[:120]
    top = frames[-1].function if frames else ""
    return f"{exc}|{m}|{top}"[:290]

"""Language-aware parsing: symbols, imports, dependencies, and semantic chunks.

Python uses the stdlib `ast` (exact). Java/JS/TS use a brace-aware lexical scanner (heuristic; documented
tradeoff vs tree-sitter in docs/rag-design.md). XML via defusedxml; YAML via safe_load; no code is executed.
"""

from __future__ import annotations

import ast
import json
import re
from typing import Any

import yaml
from defusedxml import ElementTree as ET  # noqa: N817

from backend.rag.types import Chunk, ParsedFile, Symbol

MAX_CHARS = 1800
OVERLAP_LINES = 3


# ------------------------------------------------------------------ helpers
def _window(lines: list[str], start: int, base: Chunk, max_chars: int = MAX_CHARS) -> list[Chunk]:
    """Split an oversized block into line windows, keeping symbol metadata. `start` is the 1-based first line."""
    out: list[Chunk] = []
    i = 0
    while i < len(lines):
        j, size = i, 0
        while j < len(lines) and (size + len(lines[j]) + 1 <= max_chars or j == i):
            size += len(lines[j]) + 1
            j += 1
        out.append(
            Chunk(
                "\n".join(lines[i:j]), base.path, base.language, base.chunk_type, base.symbol, start + i, start + j - 1
            )
        )
        if j >= len(lines):
            break
        i = max(j - OVERLAP_LINES, i + 1)
    return out


def _mk(path: str, lang: str, ctype: str, sym: str, lines: list[str], s: int, e: int) -> list[Chunk]:
    block = lines[s - 1 : e]
    text = "\n".join(block)
    if not text.strip():
        return []
    base = Chunk(text, path, lang, ctype, sym, s, e)
    return [base] if len(text) <= MAX_CHARS else _window(block, s, base)


def _strip_comments_and_strings(src: str) -> str:
    """Blank out comments/strings (preserving newlines/length) so brace matching is reliable."""
    out: list[str] = []
    i, n = 0, len(src)
    while i < n:
        c, nx = src[i], src[i + 1] if i + 1 < n else ""
        if c == "/" and nx == "/":
            j = src.find("\n", i)
            j = n if j == -1 else j
            out.append(" " * (j - i))
            i = j
        elif c == "/" and nx == "*":
            j = src.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append("".join(ch if ch == "\n" else " " for ch in src[i:j]))
            i = j
        elif c in "\"'`":
            q, j = c, i + 1
            if q == '"' and src[i : i + 3] == '"""':
                k = src.find('"""', i + 3)
                k = n if k == -1 else k + 3
                out.append("".join(ch if ch == "\n" else " " for ch in src[i:k]))
                i = k
                continue
            while j < n and src[j] != q and (src[j] != "\n" or q == "`"):
                j += 2 if src[j] == "\\" else 1
            j = min(j + 1, n)
            out.append(q + "".join(ch if ch == "\n" else " " for ch in src[i + 1 : j - 1]) + (q if j - i > 1 else ""))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)[:n].ljust(n)


def _match_brace(clean: str, open_idx: int) -> int:
    depth = 0
    for k in range(open_idx, len(clean)):
        ch = clean[k]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return k
    return len(clean) - 1


def _line_of(src: str, idx: int) -> int:
    return src.count("\n", 0, idx) + 1


# ------------------------------------------------------------------ Python
def parse_python(path: str, src: str) -> ParsedFile:
    pf = ParsedFile(path, "python")
    lines = src.splitlines()
    try:
        tree = ast.parse(src)
    except SyntaxError:
        pf.chunks = parse_text(path, src, "python").chunks
        return pf
    covered: list[tuple[int, int]] = []

    def sig(n: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        try:
            return ("async " if isinstance(n, ast.AsyncFunctionDef) else "") + f"def {n.name}({ast.unparse(n.args)})"
        except Exception:
            return f"def {n.name}(...)"

    def start_of(n: ast.AST) -> int:
        decos = getattr(n, "decorator_list", [])
        return min([n.lineno, *[d.lineno for d in decos]])  # type: ignore[attr-defined]

    for node in tree.body:
        if isinstance(node, ast.Import):
            pf.imports += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            pf.imports.append(f"{'.' * node.level}{node.module or ''}")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            s, e = start_of(node), node.end_lineno or node.lineno
            pf.symbols.append(Symbol(node.name, "function", s, e, sig(node)))
            pf.chunks += _mk(path, "python", "function", node.name, lines, s, e)
            covered.append((s, e))
        elif isinstance(node, ast.ClassDef):
            s, e = start_of(node), node.end_lineno or node.lineno
            pf.symbols.append(Symbol(node.name, "class", s, e, f"class {node.name}"))
            methods = [m for m in node.body if isinstance(m, ast.FunctionDef | ast.AsyncFunctionDef)]
            first_m = min((start_of(m) for m in methods), default=e + 1)
            pf.chunks += _mk(path, "python", "class", node.name, lines, s, min(first_m - 1, e))
            for m in methods:
                ms, me = start_of(m), m.end_lineno or m.lineno
                qn = f"{node.name}.{m.name}"
                pf.symbols.append(Symbol(qn, "method", ms, me, sig(m)))
                pf.chunks += _mk(path, "python", "method", qn, lines, ms, me)
            covered.append((s, e))
    # module-level residue (constants, top-level code, docstring)
    rest = [i for i in range(1, len(lines) + 1) if not any(a <= i <= b for a, b in covered)]
    if rest:
        block = [lines[i - 1] for i in rest]
        if "".join(block).strip():
            pf.chunks += (
                _window(block, rest[0], Chunk("", path, "python", "module", "<module>", 0, 0))
                if len("\n".join(block)) > MAX_CHARS
                else [Chunk("\n".join(block), path, "python", "module", "<module>", rest[0], rest[-1])]
            )
    return pf


# ------------------------------------------------------------------ Java / JS / TS
_JAVA_TYPE = re.compile(r"\b(class|interface|enum|record|@interface)\s+([A-Za-z_]\w*)")
_JAVA_METHOD = re.compile(
    r"(?m)^[ \t]*(?:@\w+(?:\([^)]*\))?\s*)*(?:(?:public|protected|private|static|final|abstract|synchronized|default|native)\s+)*"
    r"(?:<[^>\n]+>\s+)?(?:[\w.$<>\[\]?,]+\s+)?([A-Za-z_]\w*)\s*\([^;{}()]*(?:\([^)]*\)[^;{}()]*)*\)\s*(?:throws\s+[\w.,\s]+)?\{"
)
_JAVA_KEYWORDS = {
    "if",
    "for",
    "while",
    "switch",
    "catch",
    "return",
    "new",
    "else",
    "try",
    "synchronized",
    "do",
    "throw",
}

_JS_TYPE = re.compile(r"\b(class|interface|enum)\s+([A-Za-z_$][\w$]*)")
_JS_FUNC = re.compile(
    r"(?m)^[ \t]*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\("
)
_JS_ARROW = re.compile(
    r"(?m)^[ \t]*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=\n]+)?=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^=\n{]+)?=>"
)
_JS_METHOD = re.compile(
    r"(?m)^[ \t]*(?:(?:public|private|protected|static|readonly|async|override|get|set)\s+)*([A-Za-z_$#][\w$]*)\s*(?:<[^>]*>)?\s*\([^)]*\)\s*(?::\s*[^{;=]+)?\{"
)


def _brace_lang(path: str, src: str, lang: str) -> ParsedFile:
    pf = ParsedFile(path, lang)
    lines = src.splitlines()
    clean = _strip_comments_and_strings(src)
    if lang == "java":
        pf.imports = re.findall(r"(?m)^\s*import\s+(?:static\s+)?([\w.*]+)\s*;", clean)
        type_re, meth_re = _JAVA_TYPE, _JAVA_METHOD
    else:
        pf.imports = re.findall(r"(?m)^\s*import\s+(?:.+?\s+from\s+)?['\"]([^'\"]+)['\"]", src) + re.findall(
            r"require\(\s*['\"]([^'\"]+)['\"]\s*\)", src
        )
        type_re, meth_re = _JS_TYPE, _JS_METHOD
    types: list[tuple[str, int, int, int]] = []  # name, start_line, end_line, body_open_idx
    for m in type_re.finditer(clean):
        brace = clean.find("{", m.end())
        semi = clean.find(";", m.end())
        if brace == -1 or (0 <= semi < brace):
            continue
        end = _match_brace(clean, brace)
        types.append((m.group(2), _line_of(clean, m.start()), _line_of(clean, end), brace))
    covered: list[tuple[int, int]] = []
    method_spans: list[tuple[str, int, int, str, str]] = []
    for tname, ts, te, tbrace in types:
        body_end = _match_brace(clean, tbrace)
        body = clean[tbrace + 1 : body_end]
        for m in meth_re.finditer(body):
            name = m.group(1)
            if name in _JAVA_KEYWORDS or name == "function":
                continue
            abs_open = tbrace + 1 + m.end() - 1
            # skip methods that are nested inside another method (depth > 1 relative to the type body)
            depth = clean.count("{", tbrace + 1, abs_open) - clean.count("}", tbrace + 1, abs_open)
            if depth != 0:
                continue
            end = _match_brace(clean, abs_open)
            ms = _line_of(clean, tbrace + 1 + m.start() + (len(m.group(0)) - len(m.group(0).lstrip())))
            method_spans.append((f"{tname}.{name}", ms, _line_of(clean, end), "method", lines[ms - 1].strip()[:200]))
        first_m = min((a for q, a, _, _, _ in method_spans if q.startswith(tname + ".")), default=te + 1)
        pf.symbols.append(Symbol(tname, "class", ts, te, lines[ts - 1].strip()[:200]))
        pf.chunks += _mk(path, lang, "class", tname, lines, ts, min(first_m - 1, te))
        covered.append((ts, te))
    for q, s, e, k, sg in method_spans:
        pf.symbols.append(Symbol(q, k, s, e, sg))
        pf.chunks += _mk(path, lang, "method", q, lines, s, e)
    if lang != "java":  # top-level functions / arrow functions
        for rx in (_JS_FUNC, _JS_ARROW):
            for m in rx.finditer(clean):
                s = _line_of(clean, m.start() + (len(m.group(0)) - len(m.group(0).lstrip())))
                if any(a <= s <= b for a, b in covered):
                    continue
                brace = clean.find("{", m.end())
                nl = clean.find("\n", m.end())
                if rx is _JS_ARROW and (brace == -1 or (0 <= nl < brace and clean[m.end() : nl].strip())):
                    e = _line_of(clean, nl if nl != -1 else len(clean) - 1)  # expression-bodied arrow
                else:
                    e = _line_of(clean, _match_brace(clean, brace)) if brace != -1 else s
                pf.symbols.append(Symbol(m.group(1), "function", s, e, lines[s - 1].strip()[:200]))
                pf.chunks += _mk(path, lang, "function", m.group(1), lines, s, e)
                covered.append((s, e))
    rest = [i for i in range(1, len(lines) + 1) if not any(a <= i <= b for a, b in covered)]
    block = [lines[i - 1] for i in rest]
    if "".join(block).strip():
        base = Chunk("", path, lang, "module", "<module>", rest[0], rest[-1])
        pf.chunks += (
            _window(block, rest[0], base)
            if len("\n".join(block)) > MAX_CHARS
            else [Chunk("\n".join(block), path, lang, "module", "<module>", rest[0], rest[-1])]
        )
    if not pf.chunks:
        pf.chunks = parse_text(path, src, lang).chunks
    return pf


# ------------------------------------------------------------------ Markdown / SQL / YAML / JSON / XML / text
def parse_markdown(path: str, src: str) -> ParsedFile:
    pf = ParsedFile(path, "markdown")
    lines = src.splitlines()
    heads: list[tuple[int, int, str]] = []
    in_fence = False
    for i, text_line in enumerate(lines, 1):
        if text_line.lstrip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else re.match(r"^(#{1,4})\s+(.+?)\s*#*$", text_line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2)))
    if not heads:
        return parse_text(path, src, "markdown")
    stack: list[tuple[int, str]] = []
    bounds = [h[0] for h in heads] + [len(lines) + 1]
    if heads[0][0] > 1:
        pf.chunks += _mk(path, "markdown", "doc_section", "<intro>", lines, 1, heads[0][0] - 1)
    for idx, (ln, lvl, title) in enumerate(heads):
        while stack and stack[-1][0] >= lvl:
            stack.pop()
        stack.append((lvl, title))
        qn = " > ".join(t for _, t in stack)
        e = bounds[idx + 1] - 1
        pf.symbols.append(Symbol(qn, "heading", ln, e, title))
        pf.chunks += _mk(path, "markdown", "doc_section", qn, lines, ln, e)
    return pf


_SQL_NAME = re.compile(
    r"(?is)^\s*(create|alter|drop|insert\s+into|update|delete\s+from|select)\s+(?:or\s+replace\s+)?(?:unique\s+)?"
    r"(?:(table|view|index|function|procedure|trigger|sequence)\s+)?(?:if\s+(?:not\s+)?exists\s+)?([\w.\"`\[\]]+)?"
)


def parse_sql(path: str, src: str) -> ParsedFile:
    pf = ParsedFile(path, "sql")
    lines = src.splitlines()
    clean = _strip_comments_and_strings(re.sub(r"--[^\n]*", lambda m: " " * len(m.group(0)), src))
    start = 0
    stmts: list[tuple[int, int]] = []
    for i, ch in enumerate(clean):
        if ch == ";":
            stmts.append((start, i + 1))
            start = i + 1
    if clean[start:].strip():
        stmts.append((start, len(clean)))
    for a, b in stmts:
        raw = src[a:b]
        if not raw.strip():
            continue
        s = _line_of(src, a + (len(raw) - len(raw.lstrip())))
        e = _line_of(src, b - 1)
        m = _SQL_NAME.match(clean[a:b])
        name = (
            " ".join(x for x in (m.group(1).upper(), (m.group(2) or "").upper(), m.group(3) or "") if x)
            if m
            else "STATEMENT"
        )
        kind = "table" if m and (m.group(2) or "").lower() == "table" else "statement"
        pf.symbols.append(Symbol(name, kind, s, e, raw.strip().splitlines()[0][:200]))
        pf.chunks += _mk(path, "sql", "sql_statement", name, lines, s, e)
    return pf if pf.chunks else parse_text(path, src, "sql")


def parse_yaml(path: str, src: str) -> ParsedFile:
    pf = ParsedFile(path, "yaml")
    lines = src.splitlines()
    try:
        data = yaml.safe_load(src)
    except yaml.YAMLError:
        data = None
    if isinstance(data, dict) and ".github/workflows/" in path:
        for job in data.get("jobs") or {}:
            pf.symbols.append(Symbol(f"job:{job}", "job", 1, len(lines), str(job)))
    # chunk on top-level keys
    tops = [
        i for i, ln in enumerate(lines, 1) if re.match(r"^[A-Za-z_\"'][^\s:#]*\s*:", ln) or re.match(r"^\"?on\"?:", ln)
    ]
    if len(tops) <= 1:
        pf.chunks = parse_text(path, src, "yaml", ctype="config").chunks
        return pf
    tops.append(len(lines) + 1)
    if tops[0] > 1:
        pf.chunks += _mk(path, "yaml", "config", "<header>", lines, 1, tops[0] - 1)
    for a, b in zip(tops, tops[1:], strict=False):
        key = lines[a - 1].split(":")[0].strip().strip("'\"")
        pf.symbols.append(Symbol(key, "key", a, b - 1, lines[a - 1].strip()[:200])) if len(pf.symbols) < 200 else None
        pf.chunks += _mk(path, "yaml", "config", key, lines, a, b - 1)
    return pf


def parse_json(path: str, src: str) -> ParsedFile:
    pf = ParsedFile(path, "json")
    try:
        data: Any = json.loads(src)
    except ValueError:
        return parse_text(path, src, "json", ctype="config")
    if path.endswith("package.json") and isinstance(data, dict):
        for sect in ("dependencies", "devDependencies", "peerDependencies"):
            pf.dependencies += [f"{k}@{v}" for k, v in (data.get(sect) or {}).items()]
        for k in data.get("scripts") or {}:
            pf.symbols.append(Symbol(f"script:{k}", "script", 1, 1, str(data["scripts"][k])[:200]))
    if len(src) <= MAX_CHARS * 2:
        pf.chunks = [Chunk(src, path, "json", "config", "<file>", 1, src.count("\n") + 1)]
    else:
        pf.chunks = parse_text(path, src, "json", ctype="config").chunks
    return pf


def parse_xml(path: str, src: str) -> ParsedFile:
    pf = ParsedFile(path, "xml")
    try:
        root = ET.fromstring(src.encode())
    except Exception:  # malformed or forbidden (entities/DTD)
        return parse_text(path, src, "xml", ctype="config")
    ns_strip = lambda t: t.split("}")[-1]  # noqa: E731
    if path.endswith("pom.xml"):
        for dep in root.iter():
            if ns_strip(dep.tag) == "dependency":
                parts = {ns_strip(c.tag): (c.text or "").strip() for c in dep}
                if parts.get("artifactId"):
                    pf.dependencies.append(
                        f"{parts.get('groupId', '')}:{parts['artifactId']}:{parts.get('version', '')}"
                    )
        for tag in ("groupId", "artifactId"):
            el = next((c for c in root if ns_strip(c.tag) == tag), None)
            if el is not None and el.text:
                pf.symbols.append(Symbol(f"{tag}={el.text.strip()}", "coordinate", 1, 1, ""))
    pf.chunks = parse_text(path, src, "xml", ctype="config").chunks
    return pf


def parse_text(path: str, src: str, lang: str = "text", ctype: str = "text") -> ParsedFile:
    pf = ParsedFile(path, lang)
    lines = src.splitlines()
    if not lines:
        return pf
    pf.chunks = _window(lines, 1, Chunk("", path, lang, ctype, "", 0, 0))
    return pf


PARSERS = {
    "python": parse_python,
    "java": lambda p, s: _brace_lang(p, s, "java"),
    "javascript": lambda p, s: _brace_lang(p, s, "javascript"),
    "typescript": lambda p, s: _brace_lang(p, s, "typescript"),
    "markdown": parse_markdown,
    "sql": parse_sql,
    "yaml": parse_yaml,
    "json": parse_json,
    "xml": parse_xml,
}


def parse_file(path: str, language: str, src: str) -> ParsedFile:
    fn = PARSERS.get(language)
    pf = fn(path, src) if fn else parse_text(path, src, language)
    pf.chunks = [c for c in pf.chunks if c.text.strip()]
    return pf

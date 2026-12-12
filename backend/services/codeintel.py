'''Per-file code intelligence: symbols, inheritance, imports and calls.

Python uses the stdlib ast module (exact). JavaScript, TypeScript and Java use a comment and string stripped regex
scan (approximate: tree-sitter is not a dependency of this repo). Facts carry source lines. The graph layer draws an
edge only where a name resolves to a file or symbol in the repo, so unresolved names are dropped, never guessed.
'''

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

CODE_LANGS = {'python', 'javascript', 'typescript', 'tsx', 'jsx', 'java'}
_BRACE_LANGS = {'javascript', 'typescript', 'tsx', 'jsx', 'java'}
_IDENT = '[A-Za-z_$][A-Za-z0-9_$]*'


@dataclass
class Sym:
    name: str
    kind: str  # class | interface | enum | function | method
    start: int
    end: int
    parent: str = ''
    bases: list[str] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)


@dataclass
class FileFacts:
    path: str
    language: str
    lines: int
    symbols: list[Sym] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    parse_error: str = ''


def strip_comments_and_strings(src: str) -> str:
    '''Blank comments and string bodies, keeping newlines so line numbers and brace matching stay valid.'''
    out: list[str] = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        two = src[i : i + 2]
        if two == '//':
            j = src.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i))
            i = j
        elif two == '/*':
            j = src.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r'[^\n]', ' ', src[i:j]))
            i = j
        elif c in '"\'`':
            j = i + 1
            while j < n and src[j] != c and src[j] != '\n':
                j += 2 if src[j] == '\\' else 1
            j = min(j + 1, n)
            body = re.sub(r'[^\n]', ' ', src[i + 1 : j - 1])
            out.append(c + body + c if j - 1 > i else c)
            i = j
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def _line_of(src: str, idx: int) -> int:
    return src.count('\n', 0, idx) + 1


def _match_brace(clean: str, open_idx: int) -> int:
    depth = 0
    for k in range(open_idx, len(clean)):
        if clean[k] == '{':
            depth += 1
        elif clean[k] == '}':
            depth -= 1
            if depth == 0:
                return k
    return len(clean) - 1


def _parse_python(path: str, src: str) -> FileFacts:
    facts = FileFacts(path=path, language='python', lines=src.count('\n') + 1)
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        facts.parse_error = f'SyntaxError line {e.lineno}'
        return facts
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            facts.imports += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            facts.imports.append('.' * node.level + (node.module or ''))
    facts.imports = sorted(set(facts.imports))

    def callees(fn: ast.AST) -> list[str]:
        names: set[str] = set()
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call):
                f = sub.func
                nm = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else '')
                if nm and nm not in _NOT_CALLS_PY:
                    names.add(nm)
        return sorted(names)

    def visit(body: list[ast.stmt], parent: str) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                bases = [ast.unparse(b).split('.')[-1] for b in node.bases]
                facts.symbols.append(
                    Sym(node.name, 'class', node.lineno, node.end_lineno or node.lineno, parent, bases)
                )
                visit(node.body, node.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = 'method' if parent else 'function'
                facts.symbols.append(
                    Sym(
                        node.name,
                        kind,
                        node.lineno,
                        node.end_lineno or node.lineno,
                        parent,
                        [],
                        callees(node),
                    )
                )

    visit(tree.body, '')
    return facts


_NOT_CALLS_PY = {
    'print', 'len', 'str', 'int', 'float', 'list', 'dict', 'set', 'tuple', 'bool', 'range', 'enumerate',
    'isinstance', 'getattr', 'setattr', 'hasattr', 'sorted', 'min', 'max', 'sum', 'any', 'all', 'open', 'repr', 'type',
    'super',
}  # fmt: skip
_NOT_CALLS = _NOT_CALLS_PY | {
    'if', 'for', 'while', 'switch', 'catch', 'return', 'new', 'function', 'synchronized', 'try', 'else', 'do',
    'throw', 'typeof', 'await', 'yield', 'with', 'assert',
}  # fmt: skip

_JS_IMPORT = re.compile(r'''(?:from|import|require\s*\()\s*['"]([^'"\n]+)['"]''')
_JS_CLASS = re.compile(r'\bclass\s+(' + _IDENT + r')[^{;]*?(?:\bextends\s+([^{]+?))?(?:\bimplements\s+([^{]+?))?\s*\{')
_JS_IFACE = re.compile(r'\binterface\s+(' + _IDENT + r')[^{;]*?(?:\bextends\s+([^{]+?))?\s*\{')
_JS_ENUM = re.compile(r'\benum\s+(' + _IDENT + r')\s*\{')
_JS_FUNC = re.compile(r'\bfunction\s*\*?\s*(' + _IDENT + r')\s*(?:<[^>(]*>)?\s*\(')
_JS_ARROW = re.compile(r'\b(?:const|let|var)\s+(' + _IDENT + r')\s*(?::[^=\n]+)?=\s*(?:async\s*)?\([^)]*\)\s*(?::[^=\n]+)?=>')
_JS_METHOD = re.compile(r'^[ \t]*(?:(?:public|private|protected|static|async|get|set)\s+)*(' + _IDENT + r')\s*\([^;{}]*\)\s*(?::\s*[^{;]+)?\{', re.M)
_JAVA_IMPORT =re.compile(r'^\s*import\s+(?:static\s+)?([A-Za-z_][\w.]*(?:\.\*)?)\s*;', re.M)
_JAVA_TYPE = re.compile(r'\b(class|interface|enum|record)\s+(' + _IDENT + r')')
_JAVA_METHOD = re.compile(r'\b(' + _IDENT + r')\s*\([^;{}()]*\)\s*(?:throws\s[^{;]+)?\{')
_CALL = re.compile(r'\b(' + _IDENT + r')\s*\(')


def _names(text: str | None) -> list[str]:
    """Type names from an extends/implements clause: generics and package qualifiers removed."""
    if not text:
        return []
    out: list[str] = []
    for part in re.sub(r'<[^<>]*>', '', text).split(','):
        m = re.match(r'\s*(' + _IDENT + r'(?:\.' + _IDENT + r')*)', part)
        if m:
            out.append(m.group(1).split('.')[-1])
    return out


def _parse_brace(path: str, src: str, lang: str) -> FileFacts:
    facts = FileFacts(path=path, language=lang, lines=src.count('\n') + 1)
    clean = strip_comments_and_strings(src)
    if lang == 'java':
        facts.imports = sorted({m.group(1) for m in _JAVA_IMPORT.finditer(clean)})
    else:
        # Matched on the raw source: string bodies (the module specifier) are blanked in `clean`.
        facts.imports = sorted({m.group(1) for m in _JS_IMPORT.finditer(src)})
    # (start, end, name) of every type body, so methods can be tagged with their enclosing type.
    types: list[tuple[int, int, str]] = []

    def add(m: re.Match[str], name: str, kind: str, bases: list[str]) -> None:
        open_idx = clean.find('{', m.start())
        end = _match_brace(clean, open_idx) if open_idx >= 0 else m.end()
        types.append((m.start(), end, name))
        facts.symbols.append(Sym(name, kind, _line_of(src, m.start()), _line_of(src, end), '', bases))

    if lang == 'java':
        for m in _JAVA_TYPE.finditer(clean):
            kind = {'class': 'class', 'interface': 'interface', 'enum': 'enum', 'record': 'class'}[m.group(1)]
            brace = clean.find('{', m.end())
            head = clean[m.end() : brace] if brace >= 0 else ''
            ext = re.search(r'\bextends\s+([^{]+?)(?=\bimplements\b|$)', head)
            imp = re.search(r'\bimplements\s+(.+)$', head)
            bases = _names(ext.group(1) if ext else None) + _names(imp.group(1) if imp else None)
            add(m, m.group(2), kind, bases)
    else:
        for m in _JS_CLASS.finditer(clean):
            add(m, m.group(1), 'class', _names(m.group(2)) + _names(m.group(3)))
        for m in _JS_IFACE.finditer(clean):
            add(m, m.group(1), 'interface', _names(m.group(2)))
        for m in _JS_ENUM.finditer(clean):
            add(m, m.group(1), 'enum', [])

    def parent_of(pos: int) -> str:
        inner = [t for t in types if t[0] < pos < t[1]]
        return max(inner, key=lambda t: t[0])[2] if inner else ''

    seen: set[tuple[str, int]] = set()
    fn_matches = []
    if lang == 'java':
        for m in _JAVA_METHOD.finditer(clean):
            if m.group(1) not in _NOT_CALLS:
                fn_matches.append((m, m.group(1)))
    else:
        fn_matches += [(m, m.group(1)) for m in _JS_FUNC.finditer(clean)]
        fn_matches += [(m, m.group(1)) for m in _JS_ARROW.finditer(clean)]
        # class methods (shorthand): only inside a class or interface body, so plain calls are not picked up
        for m in _JS_METHOD.finditer(clean):
            if m.group(1) not in _NOT_CALLS and any(t[0] < m.start() < t[1] for t in types):
                fn_matches.append((m, m.group(1)))
    for m, name in fn_matches:
        line = _line_of(src, m.start())
        if (name, line) in seen:
            continue
        seen.add((name, line))
        # the pattern may already end on the opening brace; otherwise the body starts at the next one
        open_idx = m.end() - 1 if clean[m.end() - 1 : m.end()] == '{' else clean.find('{', m.end())
        end = _match_brace(clean, open_idx) if open_idx >= 0 else m.end()
        parent = parent_of(m.start())
        body = clean[open_idx:end] if open_idx >= 0 else ''
        calls = sorted({c for c in _CALL.findall(body) if c not in _NOT_CALLS and c != name})
        kind = 'method' if parent else 'function'
        facts.symbols.append(Sym(name, kind, line, _line_of(src, end), parent, [], calls))
    return facts


def extract(path: str, language: str, src: str) -> FileFacts:
    """Symbols, imports and calls for one file. Unsupported languages return an empty FileFacts with a reason."""
    if language == 'python':
        return _parse_python(path, src)
    if language in _BRACE_LANGS:
        return _parse_brace(path, src, language)
    return FileFacts(path=path, language=language, lines=src.count('\n') + 1, parse_error='unsupported language')

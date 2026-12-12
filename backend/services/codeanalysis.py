'''Repo-level analysis over per-file facts from codeintel: whole-repo graph, cycles, dead code and impact.

Edges are drawn only when a name resolves to exactly one target. Ambiguous names are skipped, never guessed.
'''

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from backend.services.codegraph import _Resolver
from backend.services.codeintel import FileFacts

KINDS = ('package', 'file', 'class', 'interface', 'enum', 'function', 'method')
EDGE_KINDS = ('contains', 'imports', 'inherits', 'implements', 'calls')


def pkg_of(path: str, depth: int = 2) -> str:
    return '/'.join(path.split('/')[:-1][:depth]) or '(root)'


def sym_id(path: str, name: str, parent: str) -> str:
    return f'{path}::{parent + "." if parent else ""}{name}'


def build_repo_graph(facts: Iterable[FileFacts]) -> dict[str, Any]:
    '''Typed nodes and edges for the whole indexed set (one FileFacts per file).'''
    files = list(facts)
    res = _Resolver([{'path': f.path, 'language': f.language, 'symbols': [], 'imports': f.imports} for f in files])
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def add_edge(kind: str, a: str, b: str) -> None:
        if a != b and (kind, a, b) not in seen:
            seen.add((kind, a, b))
            edges.append({'kind': kind, 'source': a, 'target': b})

    for f in files:
        pid = f'pkg:{pkg_of(f.path)}'
        nodes.setdefault(pid, {'id': pid, 'kind': 'package', 'label': pkg_of(f.path), 'path': pkg_of(f.path), 'line': 0})
        nodes[f.path] = {'id': f.path, 'kind': 'file', 'label': f.path.rsplit('/', 1)[-1], 'path': f.path,
                         'line': 0, 'language': f.language, 'lines': f.lines, 'parse_error': f.parse_error}
        add_edge('contains', pid, f.path)
        for s in f.symbols:
            sid = sym_id(f.path, s.name, s.parent)
            nodes[sid] = {'id': sid, 'kind': s.kind, 'label': s.name, 'path': f.path, 'line': s.start,
                          'end_line': s.end, 'parent': s.parent}
            add_edge('contains', f.path, sid)

    # file-level imports (only resolved internal targets)
    by_path = {f.path: f for f in files}
    for f in files:
        for imp in f.imports:
            tgt = res.resolve({'path': f.path, 'language': f.language}, imp)
            if tgt and tgt in by_path:
                add_edge('imports', f.path, tgt)

    # symbol name index across the repo: a name counts only when it has exactly one definition
    names: dict[str, list[str]] = defaultdict(list)
    for nid, n in nodes.items():
        if n['kind'] in ('class', 'interface', 'enum', 'function', 'method'):
            names[n['label']].append(nid)
    types = {nid for nid, n in nodes.items() if n['kind'] in ('class', 'interface', 'enum')}

    def unique(name: str, pool: list[str] | None = None) -> str | None:
        hits = [h for h in (pool if pool is not None else names.get(name, [])) if h]
        return hits[0] if len(hits) == 1 else None

    for f in files:
        imported = {res.resolve({'path': f.path, 'language': f.language}, imp) for imp in f.imports} - {None}
        for s in f.symbols:
            sid = sym_id(f.path, s.name, s.parent)
            for b in s.bases:
                pool = [t for t in names.get(b, []) if t in types]
                tgt = unique(b, pool)
                if tgt:
                    add_edge('implements' if nodes[tgt]['kind'] == 'interface' else 'inherits', sid, tgt)
            for c in s.calls:
                # prefer a definition in the same file or an imported file, then a unique repo-wide name
                local = [h for h in names.get(c, []) if h.split('::')[0] in imported or h.startswith(f.path + '::')]
                tgt = unique(c, local) or unique(c)
                if tgt:
                    add_edge('calls', sid, tgt)
    return {'nodes': nodes, 'edges': edges, 'files': by_path}


def import_cycles(edges: list[dict[str, str]]) -> list[list[str]]:
    '''Strongly connected components of size > 1 over file import edges (Tarjan, iterative).'''
    adj: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e['kind'] == 'imports':
            adj[e['source']].append(e['target'])
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on: set[str] = set()
    stack: list[str] = []
    out: list[list[str]] = []
    counter = 0
    for root in sorted(adj):
        if root in index:
            continue
        work: list[tuple[str, int]] = [(root, 0)]
        while work:
            v, i = work.pop()
            if i == 0:
                index[v] = low[v] = counter
                counter += 1
                stack.append(v)
                on.add(v)
            children = adj.get(v, [])
            if i < len(children):
                work.append((v, i + 1))
                w = children[i]
                if w not in index:
                    work.append((w, 0))
                elif w in on:
                    low[v] = min(low[v], index[w])
                continue
            for w in children:
                if w in on:
                    low[v] = min(low[v], low[w])
            if low[v] == index[v]:
                comp: list[str] = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1:
                    out.append(sorted(comp))
    return sorted(out, key=lambda c: (-len(c), c[0]))


def impact_of(target: str, edges: list[dict[str, str]], symbol_file: dict[str, str]) -> dict[str, Any]:
    '''Reverse reachability: what depends on `target` (a file path or a symbol id), by depth.

    Walks imports and calls/inheritance backwards. Returns files and symbols that would be affected.'''
    rev: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e['kind'] in ('imports', 'calls', 'inherits', 'implements'):
            rev[e['target']].append(e['source'])
    depth: dict[str, int] = {target: 0}
    frontier = [target]
    while frontier:
        nxt: list[str] = []
        for node in frontier:
            for src in rev.get(node, []):
                if src not in depth:
                    depth[src] = depth[node] + 1
                    nxt.append(src)
        frontier = nxt
    hit = {n: d for n, d in depth.items() if n != target}
    files = sorted({symbol_file.get(n, n) for n in hit} - {target})
    return {
        'target': target,
        'affected_files': len(files),
        'affected_nodes': sorted(hit, key=lambda n: (hit[n], n)),
        'files': files,
        'max_depth': max(hit.values(), default=0),
    }


_ENTRY_NAMES = {'main', 'app', 'create_app', 'render', 'setup', 'teardown', 'handler', 'lambda_handler'}


def dead_code_candidates(nodes: dict[str, dict[str, Any]], edges: list[dict[str, str]]) -> list[dict[str, Any]]:
    '''Functions, methods and classes with no incoming call, inheritance or implementation edge.

    Candidates, not proof: names used by reflection, routers, framework hooks or other repos are invisible here.
    Dunder methods, test code and conventional entry-point names are excluded.'''
    used: set[str] = set()
    for e in edges:
        if e['kind'] in ('calls', 'inherits', 'implements'):
            used.add(e['target'])
    out: list[dict[str, Any]] = []
    for nid, n in nodes.items():
        if n['kind'] not in ('function', 'method', 'class', 'interface', 'enum') or nid in used:
            continue
        name = n['label']
        if name.startswith('__') or name in _ENTRY_NAMES or name.startswith('test_') or name.startswith('Test'):
            continue
        p = n['path'].lower()
        if '/test' in p or p.startswith('test') or 'tests/' in p or 'spec' in p.rsplit('/', 1)[-1]:
            continue
        out.append({'id': nid, 'name': name, 'kind': n['kind'], 'path': n['path'], 'line': n['line']})
    return sorted(out, key=lambda d: (d['path'], d['line']))

"""Dependency graph built from the index (file paths + parsed imports). No GitHub calls, no LLM.

Internal imports are resolved to files; unresolved ones are counted as external packages. Two views:
`file` (one node per file, capped to the most connected) and `package` (one node per directory).
"""

from __future__ import annotations

import posixpath
from collections import Counter, defaultdict
from typing import Any

_DOTTED = {"python": ".py", "java": ".java", "kotlin": ".kt", "scala": ".scala", "groovy": ".groovy"}
_JS_LANGS = {"javascript", "typescript", "tsx", "jsx"}
_JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
_STRIP_PREFIX = ("src/main/java/", "src/main/kotlin/", "src/test/java/", "src/", "lib/")


def _group(path: str, depth: int = 2) -> str:
    parts = path.split("/")[:-1]
    return "/".join(parts[:depth]) or "(root)"


def _dotted_keys(path: str) -> list[str]:
    """Every dotted suffix a file can be imported as: a/b/c.py -> ['c', 'b.c', 'a.b.c'] (__init__ -> package)."""
    stem = path.rsplit(".", 1)[0]
    parts = stem.split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return [".".join(parts[i:]) for i in range(len(parts)) if parts[i:]]


class _Resolver:
    def __init__(self, files: list[dict[str, Any]]):
        self.paths = {f["path"] for f in files}
        self.dotted: dict[str, dict[str, str]] = defaultdict(dict)  # language -> dotted name -> path
        for f in files:
            lang = f["language"]
            if lang in _DOTTED:
                # prefer the shortest path on collisions (stable, deterministic)
                for k in _dotted_keys(f["path"]):
                    cur = self.dotted[lang].get(k)
                    if cur is None or (len(f["path"]), f["path"]) < (len(cur), cur):
                        self.dotted[lang][k] = f["path"]

    def has_package(self, dotted: str) -> bool:
        needle = dotted.replace(".", "/") + "/"
        return any(needle in p for p in self.paths)

    def resolve(self, f: dict[str, Any], imp: str) -> str | None:
        lang, path = f["language"], f["path"]
        if lang in _JS_LANGS:
            return self._js(path, imp)
        if lang not in _DOTTED:
            return None
        table = self.dotted[lang]
        if lang == "python" and imp.startswith("."):
            dots = len(imp) - len(imp.lstrip("."))
            base = path.split("/")[:-1]
            if dots > 1:
                base = base[: len(base) - (dots - 1)]
            rest = imp.lstrip(".")
            cand = "/".join(base + (rest.split(".") if rest else []))
            for c in (f"{cand}.py", f"{cand}/__init__.py"):
                if c in self.paths and c != path:
                    return c
            return None
        name = imp.removesuffix(".*")
        parts = name.split(".")
        # longest prefix wins: a.b.C.Inner / a.b.C.method -> a.b.C
        for n in range(len(parts), 0, -1):
            hit = table.get(".".join(parts[:n]))
            if hit:
                return hit if hit != path else None
        return None

    def _js(self, path: str, imp: str) -> str | None:
        if not imp.startswith("."):
            return None
        base = posixpath.normpath(posixpath.join(posixpath.dirname(path), imp))
        for c in (base, *(base + e for e in _JS_EXT), *(f"{base}/index{e}" for e in _JS_EXT)):
            if c in self.paths and c != path:
                return c
        return None


def _external_name(f: dict[str, Any], imp: str) -> str:
    if f["language"] in _JS_LANGS:
        return "/".join(imp.split("/")[:2]) if imp.startswith("@") else imp.split("/")[0]
    if f["language"] == "java":
        return ".".join(imp.split(".")[:2])
    return imp.split(".")[0]


def build_graph(
    files: list[dict[str, Any]], *, level: str = "file", max_nodes: int = 150, include_tests: bool = True
) -> dict[str, Any]:
    if not include_tests:
        files = [f for f in files if not _is_test(f["path"])]
    res = _Resolver(files)
    by_path = {f["path"]: f for f in files}
    edges: Counter[tuple[str, str]] = Counter()
    external: Counter[str] = Counter()
    for f in files:
        seen: set[str] = set()
        for imp in f.get("imports") or []:
            if not isinstance(imp, str) or imp in seen:
                continue
            seen.add(imp)
            tgt = res.resolve(f, imp)
            if tgt:
                edges[(f["path"], tgt)] += 1
            elif imp.endswith(".*") and res.has_package(imp[:-2]):
                continue  # wildcard import of an internal package: no single target file
            else:
                external[_external_name(f, imp)] += 1

    indeg: Counter[str] = Counter()
    outdeg: Counter[str] = Counter()
    for (a, b), _w in edges.items():
        outdeg[a] += 1
        indeg[b] += 1

    hubs = [{"path": p, "in": n, "out": outdeg[p]} for p, n in indeg.most_common(10)]
    stats = {
        "files": len(files),
        "edges": len(edges),
        "orphans": sum(1 for p in by_path if not indeg[p] and not outdeg[p]),
        "top_imported": hubs,
        "top_importers": [{"path": p, "out": n, "in": indeg[p]} for p, n in outdeg.most_common(5)],
        "external": [{"name": n, "count": c} for n, c in external.most_common(15)],
        "languages": dict(Counter(f["language"] or "other" for f in files).most_common()),
    }

    if level == "package":
        return {"level": "package", **_package_view(by_path, edges, indeg, outdeg, max_nodes), "stats": stats}

    # Most connected files first; isolated files (no resolved imports, nothing imports them) fill any remaining
    # budget in path order so the graph shows the whole indexed set when it fits under max_nodes.
    ranked = sorted(by_path, key=lambda p: (-(indeg[p] + outdeg[p]), p))
    keep = set(ranked[:max_nodes])
    nodes = [
        {
            "id": p,
            "label": p.rsplit("/", 1)[-1],
            "group": _group(p),
            "language": by_path[p]["language"],
            "in": indeg[p],
            "out": outdeg[p],
            "symbols": len(by_path[p].get("symbols") or []),
        }
        for p in sorted(keep)
    ]
    links = [{"source": a, "target": b, "weight": w} for (a, b), w in edges.items() if a in keep and b in keep]
    return {
        "level": "file",
        "nodes": nodes,
        "edges": links,
        "truncated": len(by_path) > len(keep),
        "stats": stats,
    }


def _is_test(path: str) -> bool:
    low = path.lower()
    return (
        "/test/" in low or "/tests/" in low or low.startswith(("test/", "tests/")) or "test_" in low.rsplit("/", 1)[-1]
    )


def _package_view(
    by_path: dict[str, dict[str, Any]],
    edges: Counter[tuple[str, str]],
    indeg: Counter[str],
    outdeg: Counter[str],
    max_nodes: int,
) -> dict[str, Any]:
    def pkg(p: str) -> str:
        return "/".join(p.split("/")[:-1]) or "(root)"

    sizes: Counter[str] = Counter(pkg(p) for p in by_path)
    pe: Counter[tuple[str, str]] = Counter()
    for (a, b), w in edges.items():
        pa, pb = pkg(a), pkg(b)
        if pa != pb:
            pe[(pa, pb)] += w
    degree: Counter[str] = Counter()
    for (a, b), w in pe.items():
        degree[a] += w
        degree[b] += w
    keep = {p for p, _ in degree.most_common(max_nodes)}
    nodes = [
        {
            "id": p,
            "label": p.rsplit("/", 1)[-1] or p,
            "group": "/".join(p.split("/")[:2]),
            "files": sizes[p],
            "weight": degree[p],
        }
        for p in sorted(keep)
    ]
    links = [{"source": a, "target": b, "weight": w} for (a, b), w in pe.items() if a in keep and b in keep]
    return {"nodes": nodes, "edges": links, "truncated": len(degree) > len(keep)}


def structure_summary(g: dict[str, Any]) -> str:
    """Compact, prompt-sized orientation text derived from a file-level graph (counts + paths only; no file content)."""
    st = g["stats"]
    if not st["files"]:
        return ""
    lines = [
        f"{st['files']} indexed files, {st['edges']} internal import links; languages: "
        + ", ".join(f"{k} {v}" for k, v in list(st["languages"].items())[:5])
    ]
    if st["top_imported"]:
        lines.append("Most imported files: " + "; ".join(f"{h['path']} (<-{h['in']})" for h in st["top_imported"][:6]))
    if st["top_importers"]:
        lines.append("Largest importers: " + "; ".join(f"{h['path']} (->{h['out']})" for h in st["top_importers"][:4]))
    if st["external"]:
        lines.append("Top external deps: " + ", ".join(f"{e['name']}" for e in st["external"][:8]))
    return "\n".join(lines)

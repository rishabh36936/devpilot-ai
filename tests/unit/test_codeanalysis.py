"""Code intelligence on the fixture repo: symbols, inheritance, calls, import cycles, dead code and impact."""

from __future__ import annotations

import os
from pathlib import Path

from backend.rag.filters import detect_language
from backend.services.codeanalysis import build_repo_graph, dead_code_candidates, impact_of, import_cycles
from backend.services.codeintel import extract

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "explorer_repo"


def _facts():
    out = []
    for root, _dirs, names in os.walk(FIXTURE):
        for name in names:
            full = Path(root) / name
            rel = full.relative_to(FIXTURE).as_posix()
            lang = detect_language(rel)
            if lang:
                out.append(extract(rel, lang, full.read_text(encoding="utf-8")))
    return out


def _graph():
    return build_repo_graph(_facts())


def test_python_symbols_and_inheritance():
    g = _graph()
    assert "app/models.py::User" in g["nodes"]
    assert g["nodes"]["app/models.py::User.save"]["kind"] == "method"
    inherits = {(e["source"], e["target"]) for e in g["edges"] if e["kind"] == "inherits"}
    assert ("app/models.py::User", "app/models.py::Base") in inherits


def test_python_calls_resolve_to_unique_targets():
    g = _graph()
    calls = {(e["source"], e["target"]) for e in g["edges"] if e["kind"] == "calls"}
    assert ("app/models.py::User.save", "app/models.py::helper") in calls
    assert ("app/service.py::make", "app/models.py::User") in calls  # instantiation counts as a call


def test_typescript_inheritance_and_method_calls():
    g = _graph()
    inherits = {(e["source"], e["target"]) for e in g["edges"] if e["kind"] == "inherits"}
    assert ("web/src/dog.ts::Dog", "web/src/lib/animal.ts::Animal") in inherits
    calls = {(e["source"], e["target"]) for e in g["edges"] if e["kind"] == "calls"}
    assert ("web/src/dog.ts::Dog.bark", "web/src/lib/animal.ts::sound") in calls


def test_file_imports_only_internal_targets():
    g = _graph()
    imports = {(e["source"], e["target"]) for e in g["edges"] if e["kind"] == "imports"}
    assert ("app/service.py", "app/models.py") in imports
    assert ("web/src/dog.ts", "web/src/lib/animal.ts") in imports


def test_import_cycle_detected():
    cycles = import_cycles(_graph()["edges"])
    assert ["app/service.py", "app/util.py"] in cycles


def test_dead_code_candidates():
    dead = {d["id"] for d in dead_code_candidates(_graph()["nodes"], _graph()["edges"])}
    assert "app/service.py::unused_fn" in dead
    assert "app/service.py::make" not in dead  # called from util.py
    assert "app/models.py::helper" not in dead  # called from User.save
    assert not any("test_" in d for d in dead)


def test_impact_reverse_reachability():
    g = _graph()
    symbol_file = {nid: n["path"] for nid, n in g["nodes"].items()}
    res = impact_of("app/models.py", g["edges"], symbol_file)
    assert "app/service.py" in res["files"]
    assert "tests/service_check.py" in res["files"]
    assert res["max_depth"] >= 1

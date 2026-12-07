from __future__ import annotations

from backend.rag.filters import should_index
from backend.rag.parsing import parse_file

PY = '''"""mod doc"""
import os
from .util import helper

API_URL = "x"

def top(a, b=1):
    return a + b

class UserService:
    """Service."""
    limit = 3

    def __init__(self, repo):
        self.repo = repo

    async def find(self, uid: int) -> dict:
        return await self.repo.get(uid)
'''

JAVA = """package com.acme;
import java.util.List;
import static org.junit.Assert.*;

/** Orders */
public class OrderService {
    private final Repo repo;

    public OrderService(Repo repo) { this.repo = repo; }

    @Transactional
    public Order create(String id, List<Item> items) throws IOException {
        if (items.isEmpty()) { throw new IllegalArgumentException("{ no braces in strings }"); }
        for (Item i : items) { repo.save(i); }
        return new Order(id);
    }

    private static int total(List<Item> items) {
        return items.size();
    }
}
interface Payable { void pay(); }
"""

TS = """import { a } from "./a";
const x = require("fs");
export class Svc {
  private n = 0;
  async load(id: string): Promise<void> {
    await fetch(id);
  }
}
export const sum = (a: number, b: number) => a + b;
export function plain(x: number) {
  return x * 2;
}
"""


def names(pf):
    return {s.name for s in pf.symbols}


def test_python_symbols_and_chunks():
    pf = parse_file("app/svc.py", "python", PY)
    assert {"top", "UserService", "UserService.find", "UserService.__init__"} <= names(pf)
    assert "os" in pf.imports and ".util" in pf.imports
    m = next(c for c in pf.chunks if c.symbol == "UserService.find")
    assert "async def find" in m.text and m.chunk_type == "method" and m.start_line == 17
    assert any(c.chunk_type == "module" and "API_URL" in c.text for c in pf.chunks)


def test_java_methods_classes_imports():
    pf = parse_file("src/OrderService.java", "java", JAVA)
    assert {"OrderService", "OrderService.create", "OrderService.total", "Payable"} <= names(pf)
    assert "java.util.List" in pf.imports
    create = next(c for c in pf.chunks if c.symbol == "OrderService.create")
    assert "@Transactional" in create.text and "return new Order" in create.text
    assert not any(s.name.endswith(".if") or s.name.endswith(".for") for s in pf.symbols)


def test_typescript():
    pf = parse_file("src/svc.ts", "typescript", TS)
    assert {"Svc", "Svc.load", "sum", "plain"} <= names(pf)
    assert "./a" in pf.imports and "fs" in pf.imports


def test_markdown_headings_hierarchy():
    pf = parse_file("README.md", "markdown", "# A\nintro\n## B\ntext\n```\n# not a heading\n```\n## C\nmore\n")
    assert {"A", "A > B", "A > C"} <= names(pf)


def test_sql_statements():
    pf = parse_file("db/schema.sql", "sql", "CREATE TABLE users (id int);\n-- c\nCREATE INDEX ix ON users(id);\n")
    assert any("TABLE users" in s.name for s in pf.symbols) and len(pf.chunks) == 2


def test_pom_dependencies_and_xxe_safe():
    pom = "<project><dependencies><dependency><groupId>org.x</groupId><artifactId>lib</artifactId><version>1.0</version></dependency></dependencies></project>"
    assert parse_file("pom.xml", "xml", pom).dependencies == ["org.x:lib:1.0"]
    evil = '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>'
    pf = parse_file("evil.xml", "xml", evil)  # must not raise or expand the entity
    assert all("root:" not in c.text for c in pf.chunks)


def test_package_json_and_workflow_yaml():
    pj = parse_file("package.json", "json", '{"dependencies":{"react":"^18"},"scripts":{"test":"jest"}}')
    assert pj.dependencies == ["react@^18"]
    wf = parse_file(
        ".github/workflows/ci.yml", "yaml", "name: CI\non: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n"
    )
    assert "job:build" in names(wf)


def test_long_function_is_windowed_with_symbol():
    body = "\n".join(f"    x{i} = {i}" for i in range(400))
    pf = parse_file("big.py", "python", f"def big():\n{body}\n")
    cs = [c for c in pf.chunks if c.symbol == "big"]
    assert len(cs) > 1 and all(len(c.text) <= 1900 for c in cs)


def test_filters():
    ok = lambda p, s=100: should_index(p, s, 300_000)[0]  # noqa: E731
    assert ok("src/Main.java") and ok("README.md")
    assert not ok("node_modules/x/index.js") and not ok("logo.png") and not ok(".env") and not ok("keys/server.pem")
    assert (
        not ok("package-lock.json") and not ok("a.min.js") and not ok("big.py", 400_000) and not ok("target/Foo.java")
    )


def test_module_residue_chunks_have_truthful_contiguous_ranges():
    src = "import os\nA = 1\n\ndef f():\n    return 2\n\nB = 3\nC = 4\n"
    pf = parse_file("m.py", "python", src)
    mods = [c for c in pf.chunks if c.chunk_type == "module"]
    assert [(c.start_line, c.end_line) for c in mods] == [(1, 3), (6, 8)]
    f = next(c for c in pf.chunks if c.symbol == "f")
    assert not any(m.start_line <= f.start_line and f.end_line <= m.end_line for m in mods)

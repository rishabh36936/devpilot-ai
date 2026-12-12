from backend.services.codegraph import build_graph


def F(path, lang, imports):
    return {"path": path, "language": lang, "imports": imports, "symbols": []}


def test_python_absolute_relative_and_external():
    files = [
        F("src/pkg/__init__.py", "python", [".core", "os"]),
        F("src/pkg/core.py", "python", ["pkg.util", "requests", ".", "..other"]),
        F("src/pkg/util.py", "python", []),
    ]
    g = build_graph(files)
    e = {(x["source"], x["target"]) for x in g["edges"]}
    assert ("src/pkg/__init__.py", "src/pkg/core.py") in e
    assert ("src/pkg/core.py", "src/pkg/util.py") in e
    assert {x["name"] for x in g["stats"]["external"]} >= {"os", "requests"}


def test_java_fqn_with_inner_and_wildcard():
    files = [
        F("src/main/java/a/b/Foo.java", "java", ["a.c.Bar", "a.c.*", "java.util.List"]),
        F("src/main/java/a/c/Bar.java", "java", ["a.b.Foo.Inner"]),
    ]
    g = build_graph(files)
    e = {(x["source"], x["target"]) for x in g["edges"]}
    assert e == {
        ("src/main/java/a/b/Foo.java", "src/main/java/a/c/Bar.java"),
        ("src/main/java/a/c/Bar.java", "src/main/java/a/b/Foo.java"),
    }
    assert g["stats"]["external"][0]["name"] == "java.util"


def test_js_relative_and_index_and_package_view():
    files = [
        F("web/src/App.tsx", "typescript", ["./components/Chat", "react", "../lib"]),
        F("web/src/components/Chat.tsx", "typescript", []),
        F("web/lib/index.ts", "typescript", []),
    ]
    g = build_graph(files)
    assert len(g["edges"]) == 2
    p = build_graph(files, level="package")
    assert p["level"] == "package" and len(p["edges"]) == 2


def test_cap_and_tests_filter():
    files = [F(f"s/m{i}.py", "python", [f"m{i + 1}"]) for i in range(30)] + [F("tests/test_x.py", "python", ["m1"])]
    assert len(build_graph(files, max_nodes=10)["nodes"]) == 10
    assert build_graph(files, include_tests=False)["stats"]["files"] == 30


def test_isolated_files_are_included_after_connected_ones():
    files = [
        F("a.py", "python", ["b"]),
        F("b.py", "python", []),
        F("lonely.py", "python", ["os"]),
        F("README", "text", []),
    ]
    g = build_graph(files, max_nodes=10)
    ids = {n["id"] for n in g["nodes"]}
    assert ids == {"a.py", "b.py", "lonely.py", "README"}  # isolated files are part of the graph
    assert g["truncated"] is False and g["stats"]["orphans"] == 2
    capped = build_graph(files, max_nodes=2)
    assert {n["id"] for n in capped["nodes"]} == {"a.py", "b.py"} and capped["truncated"] is True

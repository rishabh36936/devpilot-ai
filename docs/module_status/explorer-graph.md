# Explorer and code graph: module status

Branch `agent/explorer-graph` (base `devpilot-redesign` a9f3e75). This run delivered the analysis backend only.
The two Streamlit pages and the explorer API routes are NOT done.

## Done (real, tested)

| Item | Where | Notes |
|---|---|---|
| Per-file symbols, inheritance, imports, calls | `backend/services/codeintel.py` | Python via stdlib `ast` (exact). JS, TS, JSX, Java via comment and string stripped regex (approximate, no tree-sitter in repo). |
| Whole-repo typed graph (package, file, class, interface, enum, function, method; contains, imports, inherits, implements, calls) | `backend/services/codeanalysis.py` `build_repo_graph` | Edges only when a name resolves uniquely. Ambiguous names are dropped. |
| Import cycle detection | `codeanalysis.import_cycles` | Tarjan SCC over file import edges. |
| Dead-code candidates | `codeanalysis.dead_code_candidates` | Candidates, not proof. Excludes dunders, tests, entry names. |
| Impact analysis (reverse reachability) | `codeanalysis.impact_of` | Walks imports, calls and inheritance backwards. |
| Churn and ownership from sampled commits | `backend/services/explorer_metrics.py` `hotspots` | Counts only the commits passed in. |
| Language breakdown, security-path rules, test-path classification | `explorer_metrics.py` | Path-based heuristics. |
| Contributors fetch | `backend/integrations/github/client.py` `get_contributors` | Calls GitHub `/repos/{o}/{n}/contributors`. Not yet exercised against a live repo. |
| Fixture repo (Python and TS, cycle, dead code, inheritance) | `tests/fixtures/explorer_repo/` | |
| Unit tests | `tests/unit/test_codeanalysis.py` (7), `tests/unit/test_explorer_metrics.py` (3) | All pass. |

## Missing (not built in this run)

- Explorer API routes in a new module (`backend/api/explorer.py`) and registration in `backend/main.py`. Nothing is wired to HTTP yet.
- Dependency health (outdated and vulnerable). Planned: PyPI JSON, npm registry, OSV. Not implemented, so no data is shown.
- Test coverage signals. Planned: parse `coverage.xml` or `lcov.info` from the index. Not implemented.
- Issue and PR signals wiring (`GitHubClient.get_issues` and `get_pull_requests` exist; no route yet).
- AI explanation per file and ask-about-this-file chat. Planned on `OpenRouterProvider.chat` via `container.llm`. Not implemented.
- `frontend/pages/repo_explorer.py` rewrite. Unchanged from the base.
- `frontend/pages/code_graph.py` and `frontend/components/code_graph.py` rewrite (zoom, search, filters, click-through, export). Unchanged; still shows the import-only graph.
- Lazy loading of large repos, PNG/SVG/JSON export, and file content fetch for the symbol graph (needs blob reads via `GitHubClient.read_blob`, bounded and cached).
- Streamlit AppTest on both pages, and a backend run on a spare port. Not run.
- Java and JS method call resolution is approximate. Dynamic dispatch and re-exports are not followed.

## Commands and results

```
ruff check .                                   -> All checks passed!
mypy backend frontend                          -> Success: no issues found in 134 source files
pytest -q -m "not live" -p no:cacheprovider    -> 400 passed, 6 deselected, 1 warning
pytest tests/unit/test_codeanalysis.py tests/unit/test_explorer_metrics.py tests/rag/test_codegraph.py -> 15 passed
```

## Fixes made during the run

- Method call bodies were empty for brace-ending regex matches (the search started at the next brace). Fixed in `codeintel._parse_brace`.
- JS import specifiers were read from comment-stripped text, which blanks string bodies. Imports now match on the raw source.
- Python instantiation (`User()`) is recorded as a call edge, by design.

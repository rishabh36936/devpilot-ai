# Explorer and code graph: module status

Branch `agent/explorer-graph`. This document is updated as work lands; anything not listed under Done is not built.

## Done

| Item | Where | State |
|---|---|---|
| Per-file symbols, inheritance, imports, calls | `backend/services/codeintel.py` | Python via `ast` (exact). JS, TS, JSX, Java via regex on comment-stripped source (approximate). |
| Whole-repo typed graph (files, classes, interfaces, enums, functions, methods; contains, imports, inherits, implements, calls) | `backend/services/codeanalysis.py` | Calls drawn only for unique name resolution. |
| Import cycles, dead-code candidates, impact | `codeanalysis.py` | Dead code is a candidate list, not proof. |
| Hotspots (churn, ownership) from sampled commits | `backend/services/explorer_metrics.py` | Counts only sampled commits. |
| Explorer routes under `/api/v1/repos/{owner}/{name}/explorer/` | `backend/api/explorer.py`, registered in `backend/main.py` | overview, graph, hotspots, contributors, signals, impact, ask (POST). Blob reads capped per request; facts cached by blob SHA. |
| Code graph page (filters, search, click-through to code, impact, cycles, dead code, JSON export; PNG/SVG via Plotly toolbar) | `frontend/pages/code_graph.py`, `frontend/components/code_graph.py` (`render_symbol_graph`) | Import-map tab kept (`render_graph`, used by the chat page too). |
| Explorer page tabs: Overview, History and signals, Ask about a file | `frontend/pages/repo_explorer.py` | |
| Unit tests | `tests/unit/test_codeanalysis.py` (7), `tests/unit/test_explorer_metrics.py` (3), `tests/unit/test_explorer_api_helpers.py` (3) | |
| Fixture repo | `tests/fixtures/explorer_repo/` | |

## Not implemented (shown in the UI as explicit states)

- Dependency health (outdated and vulnerable): UI shows "not implemented yet". No lookups exist.
- Coverage numbers: overview reports only whether a coverage file is in the index. Percentages are not parsed.
- Architecture summary and "where to start" guide: not generated. Overview lists entry points and manifests only.
- Lazy loading beyond the per-request file cap: not implemented; the cap is the only bound.
- PNG and SVG export: browser-side through the Plotly toolbar only (no server rendering; kaleido is not installed).
- Java and JS call resolution: approximate.

## Known defect (existing indexer, not changed here)

`backend/services/indexing.py` drops a file silently when its blob fetch fails (rate limit or network), and the run still ends as `done`. Observed on `pallets/itsdangerous` with no GitHub token: 42 candidate files, 17 indexed, no Python files. Explorer views then show an incomplete repository. Needs a fix in the indexer (count and report fetch failures).

## Verification

Recorded in the sections below as each gate runs. Results from this commit:

- `ruff check .` and `mypy backend frontend`: passed after the last edit (135 source files).
- Unit tests for the new modules: 16 passed.
- Full non-live pytest: last run before the API and page changes (400 passed); re-run required for this commit.
- Live backend: started on port 8765 with a private SQLite database under `.devpilot_dev/`. Index run on `pallets/itsdangerous` completed with fetch failures (see defect). Explorer routes returned 200 for overview, graph (0 code files, because of the defect), and impact (path not indexed); hotspots, contributors and signals returned 429 from GitHub (anonymous rate limit, no token in this environment).
- Streamlit AppTest on both pages: not run yet.

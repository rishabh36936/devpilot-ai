# Tasks 001 (draft)

Written for: team members picking up a slice. Each task ends with a runnable check.

- [x] T1 Local stack starts from the README (`scripts/dev_up.sh` with a Qdrant container). Check: `/health` reports `ok` for database and vector DB.
- [x] T2 Unit tests pass (`pytest -m "not live"`). Check: 232 passed.
- [x] T3 Fix `ruff` (1 fixable issue) and `mypy` (8 errors in 3 files) so the README verify step passes. Check: `ruff check .` and `mypy backend mcp_server frontend` exit 0.
- [ ] T4 Confirm stack and knowledge-base decisions with instructors (see `spec.md` open decisions).
- [ ] T5 If a document source is required: add a document parser and ingest one sample PDF or Markdown set. Check: a question only the documents answer is cited correctly.
- [ ] T6 If chunking must match the guide: add a 300–800-token window chunker with overlap. Check: chunk sizes are in range in a test.
- [ ] T7 Update deployment docs for SnapDeploy. Check: `docs/deployment.md` names the actual hosts.

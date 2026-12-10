# PROGRESS

Branch: devpilot-redesign (branched from feature/docpilot, which holds the document-RAG slices 1 to 4).

## Done (committed on feature/docpilot)
- Slice 1: document ingestion (parsers, chunker, stable IDs, idempotent upsert). Commit 794a9bc.
- Slice 2: retrieval with a relevance gate, grounded and cited answers. Commit 140c05f.
- Slice 3: tools and the agent loop (calculator, read_document, document_metadata, get_weather). Commit f8031fb.
- Slice 4: knowledge-base API with streamed ask, auth, and upload limits. Commit 2f5918e.

## Slice 5 (committed as cd8b5ba, partly verified)
- React UI in web/ (shell, chat, knowledge base, overview, tools, history, settings).
  Builds with vite. Backend serves web/dist at /app. Browser checks are partial (see below).

## Since the last update (2026-12-10)
- Public GitHub access no longer depends on a valid token. A rejected token falls back to anonymous (commit 28df1db).
- Grounded chat over the existing index verified end to end, with citations (see TEST_REPORT.md).
- Non-live suite: 312 passed. Web build passes. Details in TEST_REPORT.md.
- Blocker still open: the configured GitHub token is expired, so private repos and live indexing need a new token (BLOCKERS.md).

## Decisions
- Vector store: the brief lists Qdrant. Document vectors were built on Chroma (slices 1 to 4).
  Plan: migrate document vectors to Qdrant, which DevPilot already runs. Tracked as a task.
- Chat LLM: existing OpenRouter provider (no new key).

## Next
1. Platform UI: Streamlit (decided by the user, 2026-12-10). The React app in web/ is not the platform UI. Document upload, library, and grounded ask are now in frontend/pages/documents.py.
2. Replace the expired GitHub token in the local `.env`, then re-run connect and index for a private repo.
3. Playwright checks for upload, tool-call cards, history, and 768/1280/1920 px.
4. Ollama and an OpenTelemetry collector in docker-compose (both listed in the brief, neither present).
5. Remaining deliverables: FINAL_REPORT.md, docs/DEMO.md, docs/CODE_TOUR.md.

## Verified in browser (Chrome via Playwright, local backend on SQLite fallback)
- Sign-in page renders dark theme; no console errors.
- Dev sign-in as viewer, then chat: question with no documents returns "I couldn't find this in the knowledge base."
- 375px: no horizontal overflow on the shell.
- Not yet verified: upload flow in the browser, tool-call cards in the UI, responsive at 768/1280/1920, drawer, history, KB page.

## Session update (2026-12-10)
- Migrated document vectors to Qdrant (commit e52f804). Non-live suite: 231 passed in the feature set.
- Repo-wide non-live baseline: 310 passed, 6 deselected.
- docs/AUDIT.md written: existing LangGraph supervisor, MCP server, Qdrant hybrid retrieval, RBAC, and Streamlit pages already exist.
- Gaps: Ollama and an OTel collector are not in compose; no live run of GitHub or LLM; Postgres credentials rejected.
- Decision needed: Streamlit (brief) vs React for the platform UI. The React app currently covers only the document knowledge base.

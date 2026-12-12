# DevPilot AI Constitution (v2)

Written for: capstone reviewers and every team member, who must be able to explain any part of the system.

## Principles
1. **Grounded answers.** Every answer about a repository cites the chunks it used (path, line range, snippet, commit). If evidence is missing, the system says so. It never guesses.
2. **Repeatable ingestion.** Re-indexing never duplicates data. Chunk IDs are deterministic (`uuid5` over repo, branch, path, chunk index) and writes are upserts. A failed run never leaves a file without its chunks silently.
3. **Tools act only through MCP.** The model decides when to call a tool. Every tool call and its result is visible to the user. Write actions are off by default and need explicit approval.
4. **Secrets stay out of git and out of the browser.** Keys live in `.env` (git-ignored) or the host dashboard. `.env.example` documents every variable. Nothing secret is sent to the frontend or appears in a response.
5. **No fabricated data.** Every metric comes from a backend endpoint. Missing data shows a clear empty state, never placeholder numbers.
6. **Small verified slices.** Each change runs end to end before the next starts. A failure that repeats twice is a stop-and-ask event.
7. **Runnable from the README.** A new user clones the repo and runs it locally in under ten minutes.
8. **Design tokens, not ad hoc styles.** Colours, spacing, radii, and type come from one token file. Components are reusable. Dark-first.
9. **Responsive by design.** Layouts are designed for 375, 768, 1280, and 1920 px. Mobile gets an overlay drawer and full-width chat. No horizontal page overflow.

## Constraints
- Backend: Python 3.12, FastAPI, LangGraph, FastMCP. Backend logic is preserved; features are not removed.
- Frontend (decided in `specs/002-platform-redesign-and-capstone/plan.md`): React + TypeScript + Vite, calling the existing FastAPI endpoints. Streamlit stays running until the new app reaches parity, then it is retired.
- Knowledge base (decided): GitHub repositories only. Document ingestion is a documented limitation.
- Vector store (unchanged): Qdrant. Embeddings: local fastembed BGE-small. Recorded in `plan.md`; not changed silently.
- Dependencies: add only when a feature needs them. Prefer the platform's own features over new libraries.

## Open items
- Instructor confirmation of stack and knowledge-base scope (see `specs/001-devpilot-rag/spec.md`). Current choices stand unless the instructor objects.

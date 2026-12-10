# Test report (devpilot-redesign)

Date: 2026-12-10. Commit under test: 28df1db.

## Run

| Check | Command | Result |
|---|---|---|
| Non-live Python suite | `pytest -m "not live"` | 312 passed, 6 deselected |
| GitHub token fallback | `pytest tests/unit/test_github_token_fallback.py` | 2 passed (included above) |
| Lint of changed GitHub files | `ruff check` | Passed |
| Web build | `npm run build` in web/ | Builds (vite, 1.0 s). Warning about chunk size, not an error |
| Live GitHub read (public repo) | Branches, ref resolve, shallow clone of pallets/itsdangerous | Passed, using anonymous access after the configured token was rejected |
| Grounded chat over existing index | Streamed `/chat/stream` on a local backend | Passed: tool and retrieval events, citations to src/itsdangerous/signer.py and docs/signer.rst |

## Not run

- Live LLM runs through OpenRouter (the `live` marker tests). Not verified in this session.
- Playwright end-to-end tests at 375, 768, 1280 and 1920 px. Only the 375 px shell check has been done.
- Browser checks of upload, tool-call cards, history and the knowledge-base page.
- Qdrant server mode, Postgres, the Docker Compose stack, the OpenTelemetry collector, and Ollama.

## Known limits

- The configured GitHub token is expired. Requests fall back to anonymous access, so private repositories are not reachable until a valid token is set (see BLOCKERS.md).

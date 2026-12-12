# Settings and conversation history: module status

Branch `agent/settings-history`, base `a9f3e75`.

## What is real

Settings page (`frontend/pages/settings.py`)
- Account and health: name, email, role, backend URL. Health and version come from `GET /healthz`. An unreachable backend shows an explicit status pill.
- Providers: configured or not configured per provider, from server settings only. Test connection calls the provider's model-list endpoint and reports status and latency. The model preference order is shown: OpenRouter free models first, then Groq.
- GitHub access: a personal access token is checked against GitHub (`GET /user`), then stored encrypted (Fernet, key derived from the server signing key) in `user_settings`. The token is never returned; only `set` and `set_at` are exposed. Remove deletes it.
- Preferences: theme (system, light, dark) and density (comfortable, compact) are saved per user. Compact density applies immediately. The existing memory-preference form is kept.
- Data: JSON export of the signed-in user's conversations, messages, memories and preferences (never the token). Delete requires a checkbox and typing DELETE. Audit rows and LLM usage totals are kept.
- Approvals: behaviour unchanged, now with empty states.
- ADMIN only: users and roles (existing `/admin/users` routes), backups (status, create, restore with typed RESTORE confirmation and an automatic safety backup), repository access, audit log.

History page (`frontend/pages/history.py`)
- Search across titles and message content; filter by repository and by date range.
- Grouped by repository, then by day of last update. Pinned conversations sort first.
- Rename, pin or unpin, delete one, delete all.
- Export Markdown or JSON for one conversation (secrets redacted in the output).
- Reopen in chat restores the conversation's repository, branch and mode, then switches to the chat page.
- Long-term memory tab kept as before.

Backend
- New routes in `backend/api/settings_history.py` (registered in `backend/main.py`). Owner-scoped by user id: a foreign conversation id returns 404 for read, rename, pin, delete and export.
- Backups and restore are ADMIN only (403 for DEVELOPER and VIEWER).
- New service `backend/services/settings_history.py`.
- Migration `infrastructure/alembic/versions/0005_settings_history.py` (revision 0005, down_revision 0004): `conversations.pinned`, table `user_settings`. Not run on this branch: revision 0004 is owned by another agent and is not on this branch. Upgrade and downgrade must be verified after the chain is merged.
- `Settings` gained `groq_api_key` and `groq_models`. `cryptography==51.0.1` was added to pyproject (already installed in the venv).

## What is missing or partial

- Per-user GitHub token is validated and stored, but repository calls still use the server's `GITHUB_TOKEN`. The GitHub client (`backend/integrations/github/`) takes its token from global settings and is owned by another agent, so it was not changed. Higher rate limits and private-repo access for individual users are therefore not yet effective.
- Groq is configured and testable, and it appears in the model order. The LLM provider in `backend/integrations/llm/` does not call Groq yet, so no chat request uses it. The order is shown as the intended preference.
- Provider keys are never sent to the browser, masked or otherwise. The Show toggle reveals only whether a key is set on the server. The brief asked for masked keys; this deviates on purpose.
- Theme: the interface is dark-only, so the light and system choices are stored but have no visual effect yet.
- Backups are SQLite-only (file copy with the sqlite3 backup API). On PostgreSQL the page reports backups as unavailable.
- Restore swaps the live SQLite file and disposes the engine. Other in-flight requests during a restore are not coordinated.
- Model pricing and usage per model are not on this page (existing Usage page).

## Verification (commands and results)

- `.venv/bin/ruff check .` gives `All checks passed!`
- `.venv/bin/mypy backend frontend` gives `Success: no issues found in 133 source files`
- `PYTHONPATH=$PWD .venv/bin/pytest -q -m "not live" -p no:cacheprovider` gives `405 passed, 6 deselected, 1 warning in 120.30s`. The new tests are `tests/security/test_settings_history_rbac.py` (owner isolation, ADMIN-only backups, restore confirmation and path check, owner-scoped export and delete) and `tests/unit/test_settings_history_service.py`.
- Live backend on a spare port (8765) with a private SQLite DB under `.devpilot_dev/`, `DEVPILOT_ENV=development AUTH_MODE=dev QDRANT_URL=`. Started and stopped by this agent only.
  - As DEVELOPER: settings read and write, invalid theme gives 422, backups give 403, export works.
  - As ADMIN: backups list, create (201), restore round trip (200, with a safety backup), users list.
- Streamlit AppTest through `frontend/app.py`, `FRONTEND_AUTH_MODE=dev`, `BACKEND_URL` pointing at the live backend:
  - DEVELOPER settings: 0 exceptions, tabs Account, Providers, GitHub, Preferences, Data, Approvals.
  - DEVELOPER history: 0 exceptions.
  - ADMIN settings: 0 exceptions, adds Users & roles, Backups, Repository access, Audit log.
  - ADMIN history: 0 exceptions.
  - Total exception count: 0.
  - History interaction with two seeded conversations: rows render, opening one shows the reopen button and the title input, 0 exceptions.
- Migration `0005_settings_history.py` (down_revision `0004`) was not run on this branch because `0004` is owned by another agent and is not on this branch. An earlier scratch check of the same migration under the old `0004` name passed upgrade, downgrade, and re-upgrade on a throwaway SQLite file. The rename happened after that check, so the chain still needs verifying once `0004` is merged.

# BLOCKERS

1. Postgres credentials in .env are rejected (password authentication failed for user "devpilot").
   Workaround: local run uses DATABASE_URL=sqlite+aiosqlite:////tmp/dp_app.db (labelled local fallback).
   Needed: the correct DATABASE_URL, or confirmation to keep the SQLite fallback for the demo.
2. Docker compose and Ollama are not verified in this environment yet.
3. Stopping a stale backend process was denied by the auto-mode classifier. No orphan process is known to be running.

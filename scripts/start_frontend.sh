#!/usr/bin/env bash
# Render entrypoint for the Streamlit frontend. Streamlit's native Google login only reads secrets.toml, so build it
# at boot from environment variables (nothing secret is committed; the file is mode 600 and never leaves the instance).
# Google sign-in is OPTIONAL: without OIDC_REDIRECT_URI/GOOGLE_CLIENT_SECRET the UI offers admin username+password only.
set -euo pipefail
mkdir -p .streamlit
umask 077
python - <<'PY' > .streamlit/secrets.toml
import json, os

e = os.environ
q = json.dumps  # TOML basic strings accept JSON string escaping
print(f'BACKEND_URL = {q(e["BACKEND_URL"])}')
print(f'FRONTEND_AUTH_MODE = {q(e.get("FRONTEND_AUTH_MODE", "oidc"))}')
if all(e.get(k) for k in ("OIDC_REDIRECT_URI", "COOKIE_SECRET", "OIDC_CLIENT_ID", "GOOGLE_CLIENT_SECRET")):
    print(f"""
[auth]
redirect_uri = {q(e["OIDC_REDIRECT_URI"])}
cookie_secret = {q(e["COOKIE_SECRET"])}
expose_tokens = ["id"]

[auth.google]
client_id = {q(e["OIDC_CLIENT_ID"])}
client_secret = {q(e["GOOGLE_CLIENT_SECRET"])}
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
client_kwargs = {{ prompt = "select_account" }}""")
PY
exec streamlit run frontend/app.py --server.port "${PORT:-8501}" --server.address 0.0.0.0 --server.headless true

#!/usr/bin/env bash
# One-time: write .streamlit/secrets.toml (gitignored, mode 600) for "Sign in with Google".
# Usage: bash scripts/setup_google_auth.sh [redirect_uri]     (default http://localhost:8501/oauth2callback)
# The client secret is read silently from the terminal and never echoed or passed on a command line.
set -euo pipefail
REDIRECT="${1:-http://localhost:8501/oauth2callback}"
mkdir -p .streamlit
if [ -f .streamlit/secrets.toml ]; then read -r -p ".streamlit/secrets.toml exists; overwrite? [y/N] " a; [ "$a" = y ] || exit 1; fi
read -r -p "Google OAuth client ID: " CID
read -r -s -p "Google OAuth client secret (hidden): " CSEC; echo
[ -n "$CID" ] && [ -n "$CSEC" ] || { echo "both are required"; exit 1; }
COOKIE="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
umask 077
CID="$CID" CSEC="$CSEC" COOKIE="$COOKIE" REDIRECT="$REDIRECT" python3 - <<'PY' > .streamlit/secrets.toml
import os
e = os.environ
print(f'''BACKEND_URL = "http://localhost:8000"
FRONTEND_AUTH_MODE = "oidc"

[auth]
redirect_uri = "{e['REDIRECT']}"
cookie_secret = "{e['COOKIE']}"
expose_tokens = ["id"]

[auth.google]
client_id = "{e['CID']}"
client_secret = "{e['CSEC']}"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
client_kwargs = {{ prompt = "select_account" }}''')
PY
chmod 600 .streamlit/secrets.toml
echo "Wrote .streamlit/secrets.toml. Next: source scripts/dev_google_env.sh && bash scripts/dev_up.sh, then restart streamlit."

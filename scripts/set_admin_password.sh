#!/usr/bin/env bash
# Create/replace the admin username+password. Password is read hidden, hashed with argon2id, and only the hash
# is stored (.devpilot_dev/admin.env, gitignored, mode 600). Usage: bash scripts/set_admin_password.sh [username]
set -euo pipefail
cd "$(dirname "$0")/.."
USER_NAME="${1:-admin}"
read -r -s -p "New admin password for '$USER_NAME' (min 12 chars): " PW; echo
read -r -s -p "Repeat: " PW2; echo
[ "$PW" = "$PW2" ] || { echo "passwords differ"; exit 1; }
[ "${#PW}" -ge 12 ] || { echo "too short (min 12)"; exit 1; }
mkdir -p .devpilot_dev; umask 077
HASH="$(PW="$PW" .venv/bin/python -c 'import os;from argon2 import PasswordHasher;print(PasswordHasher().hash(os.environ["PW"]))')"
printf "export ADMIN_USERNAME='%s'\nexport ADMIN_PASSWORD_HASH='%s'\n" "$USER_NAME" "$HASH" > .devpilot_dev/admin.env
chmod 600 .devpilot_dev/admin.env
echo "Saved. Restart with: source scripts/dev_google_env.sh && bash scripts/dev_up.sh"

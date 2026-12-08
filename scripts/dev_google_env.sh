# Source me instead of dev_env.sh to run with real Google sign-in (needs scripts/setup_google_auth.sh first).
# Optional: export OIDC_ALLOWED_DOMAINS=yourco.com  (or OIDC_ALLOWED_EMAILS=a@x.com,b@y.com) to restrict who may sign in.
source "$(dirname "${BASH_SOURCE[0]}")/dev_env.sh"
[ -f .streamlit/secrets.toml ] || { echo "run scripts/setup_google_auth.sh first"; return 1; }
export OIDC_CLIENT_ID="$(python3 -c 'import tomllib;print(tomllib.load(open(".streamlit/secrets.toml","rb"))["auth"]["google"]["client_id"])')"
export AUTH_MODE=oidc FRONTEND_AUTH_MODE=oidc OIDC_ISSUER=https://accounts.google.com
unset DEV_AUTH_SECRET
export DEFAULT_ROLE=${DEFAULT_ROLE:-DEVELOPER}   # any Google user can chat and connect public repos; ADMIN_EMAILS / admin login get ADMIN
unset OIDC_ALLOWED_DOMAINS OIDC_ALLOWED_EMAILS   # open to any verified Google account (set them yourself to restrict)
[ -f .devpilot_dev/admin.env ] && source .devpilot_dev/admin.env && echo "Admin username/password login enabled for '$ADMIN_USERNAME'"
echo "Google sign-in mode: backend audience=$OIDC_CLIENT_ID admin_emails=$ADMIN_EMAILS (edit ADMIN_EMAILS to your Google address)"

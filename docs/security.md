# Security

- **Identity** only from the verified OIDC token (RS256/JWKS) – request bodies with `user_id`/`role` are rejected (422).
  Dev auth is a separate HS256 issuer, mounted only when `AUTH_MODE=dev` in development/test; the app refuses to boot otherwise.
- **RBAC** (ADMIN/DEVELOPER/VIEWER) is enforced by backend dependencies; **repo ACL** is re-checked on every API request
  and every MCP tool call, so a revoked grant takes effect on the next request (tested).
- **Secrets**: env/Streamlit secrets only; log + span redaction; never in LLM context, history or the frontend (tested by grep).
- **Untrusted content**: repo files, issues and CI logs are wrapped as untrusted data, scanned for injection patterns and
  secrets; path-traversal/ref validation; size limits; only github.com URLs accepted (reduced to owner/name).
- **No code execution**, no shell from the model, no repo writes without an approved, parameter-bound approval.
- Rate limiting, timeouts, retries with backoff, circuit breakers (LLM, MCP tools), audit log.
- **Observability** never records prompts or chain-of-thought; OpenTelemetry spans carry names/timings/token counts.

## Email one-time-code login (`AUTH_MODE=otp`)

Alternative to Google OIDC that needs no OAuth client: the user enters an email, receives a 6-digit code, and enters it to get an 8-hour session token.

- Codes are random (`secrets`), stored only as an HMAC-SHA256 (keyed by `OTP_SESSION_SECRET`), expire after `OTP_TTL_S` (10 min), are single use, and a new request invalidates the previous one.
- Brute force: `OTP_MAX_ATTEMPTS` wrong tries kill the code; requests are limited per email and per IP per hour, with a resend cooldown.
- No enumeration: `/auth/otp/request` returns the same response whether or not the address is allowed (`OTP_ALLOWED_DOMAINS` / `OTP_ALLOWED_EMAILS`); verification failures are a generic 401.
- Roles: new users get `DEFAULT_ROLE`; addresses in `ADMIN_EMAILS` become ADMIN.
- Production requires `SMTP_HOST` + `SMTP_FROM` (startup refuses otherwise). In development without SMTP the code is written to the API log instead of emailed.
- Set `FRONTEND_AUTH_MODE=otp` on the Streamlit side.

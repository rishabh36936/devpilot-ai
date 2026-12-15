"""Central configuration. Secrets come only from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    # --- runtime / auth ---------------------------------------------------
    devpilot_env: Literal["development", "test", "production"] = "production"
    auth_mode: Literal["oidc", "dev", "otp"] = "oidc"
    oidc_issuer: str = "https://accounts.google.com"
    oidc_client_id: str = ""  # expected `aud` of the ID token
    oidc_jwks_url: str = ""  # default: discovered from issuer
    oidc_allowed_domains: str = (
        ""  # comma list (e.g. yourco.com). With OIDC_ALLOWED_EMAILS empty => any verified Google account
    )
    oidc_allowed_emails: str = ""  # comma list of exact addresses
    dev_auth_secret: SecretStr = SecretStr("")
    internal_signing_key: SecretStr = SecretStr("")  # signs MCP context tokens
    admin_emails: str = ""
    # --- admin username + password login (works alongside Google SSO; leave empty to disable) ---
    admin_username: str = ""
    admin_password_hash: SecretStr = SecretStr("")  # argon2id hash; create with scripts/set_admin_password.sh
    # --- email one-time-code login (AUTH_MODE=otp) ---
    otp_session_secret: SecretStr = SecretStr(
        ""
    )  # signs session tokens + hashes codes; falls back to INTERNAL_SIGNING_KEY
    otp_ttl_s: int = 600
    otp_max_attempts: int = 5
    otp_resend_cooldown_s: int = 60
    otp_requests_per_hour: int = 6  # per email and per client IP
    otp_session_ttl_s: int = 8 * 3600
    otp_allowed_emails: str = ""  # comma list; with OTP_ALLOWED_DOMAINS empty => any email may request a code
    otp_allowed_domains: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = ""
    smtp_starttls: bool = True
    default_role: Literal["ADMIN", "DEVELOPER", "VIEWER"] = "VIEWER"
    cors_origins: str = ""
    rate_limit_per_minute: int = 120

    # --- storage ----------------------------------------------------------
    database_url: str = "sqlite+aiosqlite:///./devpilot.db"
    qdrant_url: str = ""  # empty => local-path mode
    qdrant_api_key: SecretStr = SecretStr("")
    qdrant_local_path: str = "./.qdrant_data"
    otel_service_name: str = "devpilot-backend"
    otel_exporter_otlp_endpoint: str = ""  # empty = spans are created but not exported
    qdrant_collection: str = "devpilot_chunks"

    # --- LLM (OpenRouter) ---------------------------------------------------
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    llm_fallback_models: str = "nvidia/nemotron-3.5-lightning:free,nvidia/nemotron-3.5-super-vl:free,nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free,meta/muse-ember-1.1:free"
    # Fast tier: cheap/quick model (reasoning disabled) for routing, query rewriting, greetings and simple lookups.
    llm_fast_model: str = "nvidia/nemotron-3.5-super-vl:free"
    llm_fast_fallback_models: str = "meta/muse-ember-1.1:free,nvidia/nemotron-3.5-lightning:free"
    llm_fast_reasoning_off: bool = True
    llm_daily_token_budget: int = 0  # 0 = no budget shown/enforced; used for the usage meter only (soft limit)
    llm_temperature: float = 0.1
    llm_max_tokens: int = 2048
    llm_reasoning_effort: str = (
        "low"  # low|medium|high; empty = do not send. Limits hidden 'thinking' tokens on reasoning models.
    )
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2
    # Groq (OpenAI-compatible). Optional second provider; models are tried after the OpenRouter free models.
    groq_api_key: SecretStr = SecretStr("")
    groq_models: str = "llama-3.3-70b-versatile,llama-3.1-8b-instant"
    llm_referer: str = "https://github.com/devpilot-ai"
    llm_app_title: str = "DevPilot AI"

    # --- embeddings / rerank ----------------------------------------------
    embedding_provider: Literal["fastembed", "openrouter"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    sparse_model: str = "Qdrant/bm25"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    fastembed_cache_dir: str = ""
    fastembed_batch_size: int = Field(default=64, ge=1, le=256)

    # --- document knowledge base (spec 002) --------------------------------
    # Chroma persists on the backend host disk. Uploaded files are stored under docs_dir.
    qdrant_docs_path: str = "data/qdrant"
    # Empty = embedded local mode (no server). Set to a Qdrant server URL to use one.
    qdrant_docs_url: str = ""
    docs_dir: str = "data/docs"
    docs_collection: str = "documents"

    # --- GitHub -------------------------------------------------------------
    github_token: SecretStr = SecretStr("")
    github_api_url: str = "https://api.github.com"
    allowed_repo_owners: str = ""  # comma list; empty = any owner the PAT can see
    max_file_bytes: int = 300_000
    max_files_per_index: int = 3000
    clone_dir: str = "./.clones"

    # --- MCP ----------------------------------------------------------------
    mcp_server_url: str = "http://127.0.0.1:8001/mcp"
    mcp_timeout_s: float = 60.0
    enable_write_tools: bool = False
    # Serve the MCP app inside this API process at /mcp (shares one vector-store client).
    # Needed for embedded Qdrant, which allows a single process per local path.
    mcp_mount_in_process: bool = False

    # --- limits ---------------------------------------------------------------
    max_context_tokens: int = 6000

    @model_validator(mode="after")
    def _guard_auth(self) -> Settings:
        if self.auth_mode == "dev" and self.devpilot_env not in ("development", "test"):
            raise ValueError(
                "AUTH_MODE=dev is only allowed with DEVPILOT_ENV=development|test. "
                "Refusing to start: dev auth must never become production auth."
            )
        if self.auth_mode == "dev" and len(self.dev_auth_secret.get_secret_value()) < 32:
            raise ValueError("AUTH_MODE=dev requires DEV_AUTH_SECRET (>=32 chars).")
        if bool(self.admin_username) != bool(self.admin_password_hash.get_secret_value()):
            raise ValueError("ADMIN_USERNAME and ADMIN_PASSWORD_HASH must be set together.")
        if self.admin_username and not self.admin_password_hash.get_secret_value().startswith("$argon2"):
            raise ValueError("ADMIN_PASSWORD_HASH must be an argon2 hash (run scripts/set_admin_password.sh).")
        if (
            self.admin_username
            and self.devpilot_env == "production"
            and len(self.internal_signing_key.get_secret_value()) < 32
        ):
            raise ValueError("INTERNAL_SIGNING_KEY (>=32 chars) is required for admin login in production.")
        if self.auth_mode == "otp":
            if len(self.otp_secret) < 32:
                raise ValueError("AUTH_MODE=otp requires OTP_SESSION_SECRET (or INTERNAL_SIGNING_KEY), >=32 chars.")
            if self.devpilot_env == "production" and not (self.smtp_host and self.smtp_from):
                raise ValueError("AUTH_MODE=otp in production requires SMTP_HOST and SMTP_FROM to email codes.")
        if self.auth_mode == "oidc" and self.devpilot_env == "production":
            if not self.oidc_client_id:
                raise ValueError("OIDC_CLIENT_ID is required in production.")
            if len(self.internal_signing_key.get_secret_value()) < 32:
                raise ValueError("INTERNAL_SIGNING_KEY (>=32 chars) is required in production.")
        return self

    # helpers
    @property
    def otp_secret(self) -> str:
        return self.otp_session_secret.get_secret_value() or self.internal_signing_key.get_secret_value()

    @staticmethod
    def _allowed(email: str, emails_csv: str, domains_csv: str) -> bool:
        emails = {e.strip().lower() for e in emails_csv.split(",") if e.strip()}
        domains = {d.strip().lower().lstrip("@") for d in domains_csv.split(",") if d.strip()}
        if not emails and not domains:
            return True
        email = email.lower()
        return email in emails or email.rsplit("@", 1)[-1] in domains

    def otp_email_allowed(self, email: str) -> bool:
        return self._allowed(email, self.otp_allowed_emails, self.otp_allowed_domains)

    def oidc_email_allowed(self, email: str) -> bool:
        # admins listed in ADMIN_EMAILS can always sign in (no lock-out)
        return email.lower() in self.admin_email_set or self._allowed(
            email, self.oidc_allowed_emails, self.oidc_allowed_domains
        )

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    @property
    def fallback_models(self) -> list[str]:
        return [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]

    @property
    def fast_fallback_models(self) -> list[str]:
        return [m.strip() for m in self.llm_fast_fallback_models.split(",") if m.strip()]

    @property
    def allowed_owners(self) -> set[str]:
        return {o.strip().lower() for o in self.allowed_repo_owners.split(",") if o.strip()}

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def signing_key(self) -> bytes:
        key = self.internal_signing_key.get_secret_value()
        if not key:  # dev/test only (production validated above)
            key = "dev-only-internal-signing-key-not-for-production"
        return key.encode()


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()

"""Central configuration. Secrets come only from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    # --- runtime / auth ---------------------------------------------------
    devpilot_env: Literal["development", "test", "production"] = "production"
    auth_mode: Literal["oidc", "dev"] = "oidc"
    oidc_issuer: str = "https://accounts.google.com"
    oidc_client_id: str = ""  # expected `aud` of the ID token
    oidc_jwks_url: str = ""  # default: discovered from issuer
    dev_auth_secret: SecretStr = SecretStr("")
    internal_signing_key: SecretStr = SecretStr("")  # signs MCP context tokens
    admin_emails: str = ""
    default_role: Literal["ADMIN", "DEVELOPER", "VIEWER"] = "VIEWER"
    cors_origins: str = ""
    rate_limit_per_minute: int = 120

    # --- storage ----------------------------------------------------------
    database_url: str = "sqlite+aiosqlite:///./devpilot.db"
    qdrant_url: str = ""  # empty => local-path mode
    qdrant_api_key: SecretStr = SecretStr("")
    qdrant_local_path: str = "./.qdrant_data"
    qdrant_collection: str = "devpilot_chunks"

    # --- LLM (OpenRouter) ---------------------------------------------------
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    llm_fallback_models: str = "nvidia/nemotron-3.5-lightning:free,google/gemma-4-31b-it:free"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 2048
    llm_timeout_s: float = 90.0
    llm_max_retries: int = 3
    llm_referer: str = "https://github.com/devpilot-ai"
    llm_app_title: str = "DevPilot AI"

    # --- embeddings / rerank ----------------------------------------------
    embedding_provider: Literal["fastembed", "openrouter"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    sparse_model: str = "Qdrant/bm25"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    fastembed_cache_dir: str = ""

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
        if self.auth_mode == "oidc" and self.devpilot_env == "production":
            if not self.oidc_client_id:
                raise ValueError("OIDC_CLIENT_ID is required in production.")
            if len(self.internal_signing_key.get_secret_value()) < 32:
                raise ValueError("INTERNAL_SIGNING_KEY (>=32 chars) is required in production.")
        return self

    # helpers
    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    @property
    def fallback_models(self) -> list[str]:
        return [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]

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

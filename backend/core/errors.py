from __future__ import annotations


class DevPilotError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str = "", *, detail: dict | None = None) -> None:
        super().__init__(message or self.code)
        self.message = message or self.code
        self.detail = detail or {}


class AuthenticationError(DevPilotError):
    status_code, code = 401, "unauthenticated"


class PermissionDenied(DevPilotError):
    status_code, code = 403, "forbidden"


class NotFound(DevPilotError):
    status_code, code = 404, "not_found"


class ValidationFailed(DevPilotError):
    status_code, code = 422, "validation_failed"


class RateLimited(DevPilotError):
    status_code, code = 429, "rate_limited"


class UpstreamError(DevPilotError):
    status_code, code = 502, "upstream_error"


class LLMUnavailable(UpstreamError):
    code = "llm_unavailable"


class GitHubError(UpstreamError):
    code = "github_error"


class GitHubRateLimited(GitHubError):
    status_code, code = 429, "github_rate_limited"


class ConfigurationError(DevPilotError):
    status_code, code = 503, "not_configured"

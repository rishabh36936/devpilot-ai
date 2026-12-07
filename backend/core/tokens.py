"""Token handling: OIDC ID-token validation, dev tokens, MCP context tokens."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from jwt import PyJWKClient

from backend.core.config import Settings
from backend.core.errors import AuthenticationError

DEV_ISSUER = "devpilot-dev-auth"
CTX_ISSUER = "devpilot-internal"


@dataclass
class Identity:
    issuer: str
    subject: str
    email: str
    name: str = ""
    picture: str = ""
    claims: dict[str, Any] = field(default_factory=dict, repr=False)


_jwks_clients: dict[str, PyJWKClient] = {}
_discovery_cache: dict[str, str] = {}


async def _jwks_url(settings: Settings) -> str:
    if settings.oidc_jwks_url:
        return settings.oidc_jwks_url
    if settings.oidc_issuer in _discovery_cache:
        return _discovery_cache[settings.oidc_issuer]
    url = settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration"
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(url)
        r.raise_for_status()
        jwks = r.json()["jwks_uri"]
    _discovery_cache[settings.oidc_issuer] = jwks
    return jwks


async def verify_oidc_token(token: str, settings: Settings) -> Identity:
    try:
        unverified = jwt.get_unverified_header(token)
        if unverified.get("alg", "none").lower() == "none" or unverified.get("alg") == "HS256":
            raise AuthenticationError("unsupported token algorithm")
        url = await _jwks_url(settings)
        client = _jwks_clients.setdefault(url, PyJWKClient(url, cache_keys=True, lifespan=3600))
        import asyncio

        key = await asyncio.to_thread(client.get_signing_key_from_jwt, token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256", "ES256"],
            audience=settings.oidc_client_id,
            issuer=settings.oidc_issuer,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            leeway=30,
        )
    except AuthenticationError:
        raise
    except (jwt.PyJWTError, httpx.HTTPError, KeyError, ValueError) as e:
        raise AuthenticationError("invalid or expired token") from e
    email = str(claims.get("email", "")).lower()
    if not email or claims.get("email_verified") is False:
        raise AuthenticationError("verified email claim required")
    return Identity(claims["iss"], claims["sub"], email, claims.get("name", ""), claims.get("picture", ""))


def mint_dev_token(settings: Settings, *, email: str, name: str = "", ttl_s: int = 8 * 3600) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "iss": DEV_ISSUER,
            "sub": f"dev:{email.lower()}",
            "email": email.lower(),
            "name": name or email,
            "iat": now,
            "exp": now + ttl_s,
        },
        settings.dev_auth_secret.get_secret_value(),
        algorithm="HS256",
    )


def verify_dev_token(token: str, settings: Settings) -> Identity:
    if settings.auth_mode != "dev":
        raise AuthenticationError("dev tokens are not accepted")
    try:
        claims = jwt.decode(
            token,
            settings.dev_auth_secret.get_secret_value(),
            algorithms=["HS256"],
            issuer=DEV_ISSUER,
            options={"require": ["exp", "sub", "email"]},
        )
    except jwt.PyJWTError as e:
        raise AuthenticationError("invalid or expired dev token") from e
    return Identity(DEV_ISSUER, claims["sub"], claims["email"], claims.get("name", ""))


async def verify_bearer(token: str, settings: Settings) -> Identity:
    if settings.auth_mode == "dev":
        return verify_dev_token(token, settings)
    return await verify_oidc_token(token, settings)


# --- MCP context token: backend -> MCP server, carries authorisation facts, no secrets ------------


def mint_context_token(
    settings: Settings,
    *,
    user_id: str,
    email: str,
    role: str,
    repos: list[str],
    trace_id: str,
    ttl_s: int = 600,
) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "iss": CTX_ISSUER,
            "sub": user_id,
            "email": email,
            "role": role,
            "repos": repos,
            "trace": trace_id,
            "iat": now,
            "exp": now + ttl_s,
        },
        settings.signing_key,
        algorithm="HS256",
    )


def verify_context_token(token: str, settings: Settings) -> dict[str, Any]:
    try:
        return jwt.decode(
            token,
            settings.signing_key,
            algorithms=["HS256"],
            issuer=CTX_ISSUER,
            options={"require": ["exp", "sub", "role"]},
        )
    except jwt.PyJWTError as e:
        raise AuthenticationError("invalid MCP context token") from e

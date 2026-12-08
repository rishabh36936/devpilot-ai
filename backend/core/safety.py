"""Path traversal, SSRF and size guards."""

from __future__ import annotations

import ipaddress
import posixpath
import socket
from urllib.parse import urlparse

from backend.core.errors import ValidationFailed

_REPO_NAME_RE = r"^[A-Za-z0-9_.\-]{1,100}$"


def safe_repo_path(path: str) -> str:
    """Normalise a repo-relative path; reject traversal, absolute paths, NULs, backslashes."""
    if path is None:
        raise ValidationFailed("path required")
    if "\x00" in path or "\\" in path:
        raise ValidationFailed("illegal characters in path")
    p = path.strip().lstrip("/")
    if p.startswith("~"):
        raise ValidationFailed("illegal path")
    norm = posixpath.normpath(p) if p else ""
    if norm == ".":
        norm = ""
    if norm.startswith("..") or "/../" in f"/{norm}/" or norm.split("/")[0] == "..":
        raise ValidationFailed("path traversal rejected")
    if len(norm) > 1024:
        raise ValidationFailed("path too long")
    return norm


def normalize_repo_ref(ref: str) -> str:
    """Accept 'owner/name', 'https://github.com/owner/name[.git|/tree/...]' or 'github.com/owner/name'.

    Only github.com is accepted (no SSRF surface: the value is reduced to owner/name, never fetched as a URL).
    """
    import re
    from urllib.parse import urlparse

    ref = ref.strip()
    if re.match(r"^(https?://|github\.com/|www\.github\.com/)", ref, re.I):
        u = urlparse(ref if "://" in ref else "https://" + ref)
        if (u.hostname or "").lower() not in {"github.com", "www.github.com"} or u.username or u.port:
            raise ValidationFailed("only github.com repositories are supported")
        parts = [x for x in u.path.split("/") if x]
        if len(parts) < 2:
            raise ValidationFailed("URL must look like https://github.com/owner/name")
        ref = f"{parts[0]}/{parts[1].removesuffix('.git')}"
    parse_repo_full_name(ref)
    return ref


def parse_repo_full_name(full_name: str) -> tuple[str, str]:
    import re

    parts = full_name.strip().split("/")
    if len(parts) != 2 or not all(re.match(_REPO_NAME_RE, x) for x in parts) or ".." in full_name:
        raise ValidationFailed("repository must be 'owner/name'")
    return parts[0], parts[1]


def validate_ref(ref: str) -> str:
    import re

    if not ref or len(ref) > 200 or not re.match(r"^[A-Za-z0-9_./\-]+$", ref) or ".." in ref or ref.startswith("-"):
        raise ValidationFailed("invalid git ref")
    return ref


def _is_public_ip(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    return not (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified)


def validate_ingest_url(url: str, *, allowed_hosts: set[str] | None = None) -> str:
    """SSRF guard for URL ingestion: https only, allowlisted host, public IPs only."""
    allowed = allowed_hosts or {"github.com", "raw.githubusercontent.com", "gist.githubusercontent.com"}
    u = urlparse(url)
    if u.scheme != "https":
        raise ValidationFailed("only https URLs are allowed")
    if u.username or u.password:
        raise ValidationFailed("credentials in URL are not allowed")
    host = (u.hostname or "").lower()
    if host not in allowed:
        raise ValidationFailed(f"host '{host}' is not in the ingestion allowlist")
    if u.port not in (None, 443):
        raise ValidationFailed("non-standard port rejected")
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise ValidationFailed("host does not resolve") from e
    for info in infos:
        if not _is_public_ip(str(info[4][0])):
            raise ValidationFailed("host resolves to a non-public address")
    return url

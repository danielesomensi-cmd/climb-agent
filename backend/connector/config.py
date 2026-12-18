"""A340 — environment of the connector. Read at startup; the on/off switch and
the allowlist are read at every request."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import FrozenSet
from urllib.parse import urlsplit

#: The one scope a connector token must carry. Clerk grants it to the
#: pre-registered Claude client only (docs/DEPLOYMENT.md).
REQUIRED_SCOPE = "profile"
APP_URL = "https://climbagent.app"
ALLOWED_ORIGINS = ("https://claude.ai", "https://claude.com")


class ConfigError(Exception):
    """The connector cannot start. It stays off; the API is not affected."""


def enabled() -> bool:
    """``MCP_ENABLED``: only the literal ``1`` switches the connector on."""
    return os.environ.get("MCP_ENABLED", "").strip() == "1"


def allowed_user(user_id: str) -> bool:
    """``MCP_ALLOWED_USER_IDS``: internal ids, comma separated. Unset → nobody,
    ``*`` → every account."""
    ids: FrozenSet[str] = frozenset(
        x.strip() for x in os.environ.get("MCP_ALLOWED_USER_IDS", "").split(",") if x.strip())
    return "*" in ids or user_id in ids


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, "") or default)
    except ValueError:
        return default
    return value if value > 0 else default


def rate_limits() -> tuple[int, int]:
    """``(per minute, per day)`` calls of one user (R10)."""
    return _positive_int("MCP_RATE_PER_MIN", 30), _positive_int("MCP_RATE_PER_DAY", 300)


@dataclass(frozen=True)
class Config:
    public_url: str  # canonical resource URL = the audience of every token
    host: str
    issuer: str


def load() -> Config:
    url = os.environ.get("MCP_PUBLIC_URL", "").strip()
    parts = urlsplit(url)
    local = parts.hostname in ("localhost", "127.0.0.1")
    if parts.path != "/mcp" or parts.query or parts.fragment or not parts.hostname or parts.username:
        raise ConfigError("MCP_PUBLIC_URL must be https://<host>/mcp, without a trailing slash")
    if parts.scheme != "https" and not (local and parts.scheme == "http"):
        raise ConfigError("MCP_PUBLIC_URL must be https")
    from backend.api import auth

    if not auth.is_clerk_configured():
        raise ConfigError("CLERK_JWKS_URL is not set: no token could be verified")
    try:
        issuer = auth.clerk_issuer()
    except Exception as exc:
        raise ConfigError(str(exc)) from None
    return Config(public_url=url, host=parts.netloc, issuer=issuer)

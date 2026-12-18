"""Clerk JWT verification and user lookup.

Flow:
1. Frontend sends Authorization: Bearer <clerk_jwt>
2. Backend verifies signature via Clerk JWKS
3. Extracts clerk_user_id from JWT 'sub' claim
4. Looks up user_id in Supabase via clerk_id column
5. If not found → creates new user (generates UUID, links clerk_id)

When CLERK_JWKS_URL is not set (dev/test), this module is a no-op
and deps.py falls back to X-User-ID header.
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from functools import lru_cache
from typing import Optional

import jwt
from jwt import PyJWKClient

from backend.engine import storage
from backend.engine.log_utils import mask_uid

logger = logging.getLogger(__name__)

CLERK_JWKS_URL = os.environ.get("CLERK_JWKS_URL", "")


def is_clerk_configured() -> bool:
    """Return True if Clerk env vars are set (production)."""
    return bool(CLERK_JWKS_URL)


@lru_cache(maxsize=1)
def _get_jwk_client() -> PyJWKClient:
    return PyJWKClient(CLERK_JWKS_URL)


_JWKS_SUFFIX = "/.well-known/jwks.json"

#: Clerk tags every JWT class it signs with the instance key in the protected
#: `cat` header; this is the session-token class. Same constant, same rule as
#: Clerk's own SDKs (@clerk/backend >= 3.28.0 jwtCategories.ts; the Python SDK's
#: TokenCategory.SESSION_TOKEN). It is checked by value, never by presence.
SESSION_TOKEN_CATEGORY = "cl_B7d4PD111AAA"

#: Claims of the OTHER tokens of the instance that a Clerk session token does not
#: carry: `client_id` (mandatory in an OAuth access token, RFC 9068) and `scope`;
#: `aud` (mandatory in an OIDC ID token) and `at_hash`. Second lock, independent
#: of `cat` and `typ`. NB: adding a custom session claim with one of these names
#: in the Clerk dashboard would lock everybody out.
_NON_SESSION_CLAIMS = ("aud", "client_id", "scope", "at_hash")


class NotASessionTokenError(jwt.InvalidTokenError):
    """Validly signed by our Clerk instance, but not a session token."""


def clerk_issuer() -> str:
    """The instance's issuer (= Frontend API URL), derived from CLERK_JWKS_URL.

    Raises when it cannot be derived: no issuer means no token is accepted.
    """
    if not CLERK_JWKS_URL.endswith(_JWKS_SUFFIX):
        raise jwt.InvalidIssuerError("CLERK_JWKS_URL must end with " + _JWKS_SUFFIX)
    return CLERK_JWKS_URL[: -len(_JWKS_SUFFIX)]


def _assert_session_token(header: dict, payload: dict) -> None:
    """Reject every Clerk JWT that is not an active user session.

    Runs on a VERIFIED header and payload. Unknown extra headers and claims are
    ignored on purpose: Clerk adds some over time.
    """
    if header.get("typ") != "JWT" or header.get("cat") != SESSION_TOKEN_CATEGORY:
        reason = "header"
    elif not payload["sub"].startswith("user_"):
        reason = "sub"
    elif payload.get("sts", "active") != "active":
        reason = "sts"
    elif any(claim in payload for claim in _NON_SESSION_CLAIMS):
        reason = "claims"
    else:
        return
    logger.warning("S1: Clerk token refused, not an active session token (%s)", reason)
    raise NotASessionTokenError("not an active session token")


def verify_clerk_token(token: str) -> dict:
    """Verify a Clerk SESSION token and return its payload.

    Raises jwt.exceptions.PyJWTError if the token is invalid or is any other
    kind of token signed by the same instance (OAuth access token, OIDC ID
    token, machine token, JWT template).
    """
    signing_key = _get_jwk_client().get_signing_key_from_jwt(token)
    decoded = jwt.decode_complete(
        token,
        signing_key.key,
        algorithms=["RS256"],
        issuer=clerk_issuer(),
        options={
            "require": ["exp", "iat", "iss", "sub", "sid"],
            "verify_aud": False,  # a session token has no `aud`: refused below when present
        },
    )
    _assert_session_token(decoded["header"], decoded["payload"])
    return decoded["payload"]


def get_clerk_user_id(token: str) -> str:
    """Extract the Clerk user ID (sub claim) from a JWT."""
    payload = verify_clerk_token(token)
    return payload["sub"]


_clerk_id_cache: dict[str, tuple[str, float]] = {}  # {clerk_id: (user_id, timestamp)}
_CACHE_TTL = 300  # 5 minutes


def lookup_or_create_user(clerk_id: str) -> str:
    """Find the internal user_id for a clerk_id, or create a new user.

    Results are cached in-memory for _CACHE_TTL seconds — the mapping
    clerk_id → user_id is immutable after creation, so this is safe.
    """
    now = time.time()
    cached = _clerk_id_cache.get(clerk_id)
    if cached and now - cached[1] < _CACHE_TTL:
        return cached[0]

    from backend.engine.storage_supabase import _sb

    result = _sb().table("users").select("user_id").eq("clerk_id", clerk_id).execute()
    if result.data:
        user_id = result.data[0]["user_id"]
        _clerk_id_cache[clerk_id] = (user_id, now)
        return user_id

    # New user — generate UUID + bootstrap empty state
    new_user_id = str(uuid.uuid4())
    _sb().table("users").insert({
        "user_id": new_user_id,
        "clerk_id": clerk_id,
        "state": {},
    }).execute()
    # B285/SEC-4: identifiers are masked — a full internal UUID in the log
    # stream is an account-recovery vector, not a debugging aid.
    logger.info(
        "Created new user %s for clerk_id %s",
        mask_uid(new_user_id), mask_uid(clerk_id),
    )
    _clerk_id_cache[clerk_id] = (new_user_id, now)
    return new_user_id

"""A340 — who is calling ``/mcp``.

Two separate steps:

- :class:`ClerkAccessTokenVerifier` (the HTTP layer, 401/403/503): the bearer
  token is an OAuth access token of our Clerk instance issued FOR this server.
  The mirror of ``backend.api.auth.verify_clerk_token``, which accepts session
  tokens only: no token is valid on both sides.
- :func:`find_user` (the tool layer, a tool error): the climb-agent account of
  that Clerk user. Lookup only — the connector never creates an account (R6).
"""
from __future__ import annotations

import http.client
import logging
import time
from typing import Any, Optional

import anyio.to_thread
import jwt

from backend.api import auth as clerk
from backend.connector.config import Config

logger = logging.getLogger(__name__)

_ACCESS_TOKEN_TYPES = ("at+jwt", "application/at+jwt")
#: A token signed with a key we do not know makes us read Clerk's keys again
#: (they may have rotated), at most this often whoever asks.
_REFRESH_S = 10.0


class AuthUnavailable(Exception):
    """Clerk's keys cannot be read: we do not know who is calling. A 503, never
    a 401 — a 401 would make the client throw its tokens away and ask the user
    to sign in again."""


class ClerkAccessTokenVerifier:
    """``mcp.server.auth.provider.TokenVerifier`` on PyJWT + the app's JWKS
    client (no Clerk secret needed)."""

    def __init__(self, config: Config) -> None:
        self._config = config
        self._refreshed = float("-inf")

    async def verify_token(self, token: str) -> Optional[Any]:
        from mcp.server.auth.provider import AccessToken

        try:
            claims = await anyio.to_thread.run_sync(self._verify, token)
        except (jwt.PyJWTError, RecursionError) as exc:
            logger.warning("mcp token refused: %s", type(exc).__name__)
            return None
        return AccessToken(
            token=token,
            client_id=claims["client_id"],
            scopes=str(claims.get("scope") or "").split(),
            expires_at=int(claims["exp"]),
            resource=self._config.public_url,  # the verified audience
            subject=claims["sub"],
            claims={"iss": claims["iss"], "sub": claims["sub"]},
        )

    async def check_keys(self, token: str) -> None:
        """Raise :class:`AuthUnavailable` when the signing key of *token* cannot
        be fetched. Any other problem is ``verify_token``'s to judge."""
        try:
            await anyio.to_thread.run_sync(self._key, token)
        except (jwt.PyJWTError, RecursionError):
            return

    def _key(self, token: str) -> Any:
        kid = jwt.get_unverified_header(token).get("kid")
        client = clerk._get_jwk_client()
        try:
            key = client.match_kid(client.get_signing_keys(), kid)
            if key is None and time.monotonic() - self._refreshed >= _REFRESH_S:
                self._refreshed = time.monotonic()
                key = client.match_kid(client.get_signing_keys(refresh=True), kid)
        except (jwt.exceptions.PyJWKClientError, jwt.exceptions.PyJWKSetError, OSError, ValueError,
                http.client.HTTPException) as exc:
            # Clerk is down or answers something else than its keys. Caught
            # here, or it would read as a bad token (these are PyJWTErrors).
            raise AuthUnavailable(type(exc).__name__) from None
        if key is None:
            raise jwt.InvalidTokenError("unknown signing key")
        return key

    def _verify(self, token: str) -> dict:
        decoded = jwt.decode_complete(
            token,
            self._key(token).key,
            algorithms=["RS256"],
            issuer=self._config.issuer,
            audience=self._config.public_url,
            options={"require": ["exp", "iat", "iss", "sub", "aud", "client_id"]},
        )
        header, claims = decoded["header"], decoded["payload"]
        if (
            str(header.get("typ") or "").lower() not in _ACCESS_TOKEN_TYPES
            or "cat" in header  # Clerk tags its session and ID tokens with it
            or "sid" in claims
            or not str(claims["sub"]).startswith("user_")
            or not claims["client_id"]
        ):
            raise jwt.InvalidTokenError("not an OAuth access token of a user")
        return claims


def find_user(clerk_id: str) -> Optional[str]:
    """Internal id of an existing account, else ``None``. One SELECT: it never
    creates a row and never touches the REST cache of ``lookup_or_create_user``
    (a cached miss would lock out somebody who signs up a minute later). A
    database failure propagates: "I could not look" is not "no account"."""
    from backend.engine import storage_supabase as sb

    rows = sb._retry(
        lambda: sb._sb().table("users").select("user_id").eq("clerk_id", clerk_id).limit(1).execute(),
        what="connector_find_user",
    ).data
    return rows[0]["user_id"] if rows else None

"""A340 — the MCP server and its mount.

``install(app)`` registers four exact routes answered by :data:`gate`;
``gate.run(app)`` starts the server inside the app's lifespan. With
``MCP_ENABLED`` unset the routes answer the same 404 as any unknown path and
the MCP SDK is never imported. A wrong configuration is logged and leaves the
connector off: it never stops the API.
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from typing import Any, Awaitable, Callable, Dict, Optional

from starlette.routing import Route

from backend.connector import config
from backend.connector.auth import AuthUnavailable, ClerkAccessTokenVerifier, find_user
from backend.connector.errors import ConnectorError
from backend.connector.instructions import INSTRUCTIONS
from backend.connector.internal import InternalApi
from backend.connector.limits import RateLimiter
from backend.engine.log_utils import mask_uid

logger = logging.getLogger(__name__)

MCP_PATH = "/mcp"
METADATA_PATH = "/.well-known/oauth-protected-resource"
PATHS = (MCP_PATH, f"{MCP_PATH}/", METADATA_PATH, f"{METADATA_PATH}{MCP_PATH}")
_MAX_BODY = 256 * 1024

_UNSURE = ("Something went wrong while saving: it is not certain whether the change was made. Read the week again "
           "with get_week before trying again.")


class Runtime:
    """What every tool call goes through: who, how often, one at a time, and
    one log line."""

    def __init__(self, app: Any, *, find_user: Callable[[str], Optional[str]] = find_user) -> None:
        self.api = InternalApi(app)
        self._find_user = find_user
        self._limiter = RateLimiter()
        self._locks: Dict[str, asyncio.Lock] = {}
        self._writing: set = set()

    def writing(self) -> None:
        """From here on a failure may have saved something."""
        self._writing.add(asyncio.current_task())

    async def _user(self) -> str:
        import anyio.to_thread
        from mcp.server.auth.middleware.auth_context import get_access_token

        token = get_access_token()
        if token is None or not token.subject:  # unreachable behind the bearer check
            raise ConnectorError("no_login", "Sign in again.")
        self._limiter.hit(token.subject)
        user_id = await anyio.to_thread.run_sync(self._find_user, token.subject)
        if user_id is None:
            raise ConnectorError("no_account", "There is no climb-agent account for this login. Create it at "
                                               f"{config.APP_URL} first.")
        if not config.allowed_user(user_id):
            raise ConnectorError("not_allowed", "The connector is not open to this account yet.")
        return user_id

    async def run(self, tool: str, fn: Callable[[str], Awaitable[str]], *, dry_run: Optional[bool] = None) -> Any:
        from mcp.types import CallToolResult, TextContent

        started, user_id, outcome = time.perf_counter(), None, "ok"
        task = asyncio.current_task()
        try:
            user_id = await self._user()
            # One call at a time per user: a GET of the week may save it, and
            # it does so outside the app's write lock.
            async with self._locks.setdefault(user_id, asyncio.Lock()):
                text = await fn(user_id)
        except ConnectorError as exc:
            outcome, text = exc.code, exc.message
            if exc.status is not None and exc.status >= 500 and task in self._writing:
                text = _UNSURE
        except Exception as exc:
            logger.error("mcp tool=%s failed: %s", tool, type(exc).__name__, exc_info=True)
            outcome = "error"
            text = _UNSURE if task in self._writing else "climb-agent had a problem. Nothing was changed. Try again later."
        finally:
            self._writing.discard(task)
        # WARNING on purpose: INFO lines do not reach the production log.
        logger.warning("mcp tool=%s user=%s dry_run=%s outcome=%s ms=%d", tool, mask_uid(user_id), dry_run, outcome,
                       (time.perf_counter() - started) * 1000)
        return CallToolResult(content=[TextContent(type="text", text=text)], is_error=outcome != "ok")


def build(app: Any, cfg: config.Config, verifier: Any, runtime: Runtime) -> Any:
    """``(mcp server, its ASGI app)``."""
    from mcp.server import MCPServer
    from mcp.server.auth.settings import AuthSettings
    from mcp.server.transport_security import TransportSecuritySettings

    from backend.connector import tools_read, tools_write

    mcp = MCPServer(
        name="climb-agent", title="climb-agent", version="0.1.0", instructions=INSTRUCTIONS,
        website_url=config.APP_URL, token_verifier=verifier,
        auth=AuthSettings(issuer_url=cfg.issuer, resource_server_url=cfg.public_url,
                          required_scopes=[config.REQUIRED_SCOPE], validate_token_resource=True),
        # The SDK's default (INFO) reconfigures the whole process's logging and
        # would print storage URLs with full user ids.
        log_level="WARNING", subscriptions=False,
    )
    tools_read.register(mcp, runtime)
    tools_write.register(mcp, runtime)
    asgi = mcp.streamable_http_app(
        streamable_http_path=MCP_PATH, stateless_http=True, json_response=True, max_request_body_size=_MAX_BODY,
        transport_security=TransportSecuritySettings(
            allowed_hosts=[cfg.host, f"{cfg.host}:*"], allowed_origins=list(config.ALLOWED_ORIGINS)))
    # The SDK serves the metadata under the resource path only; some clients
    # read the root one.
    document = next(r for r in asgi.routes if getattr(r, "path", "") == f"{METADATA_PATH}{MCP_PATH}")
    asgi.router.routes.append(Route(METADATA_PATH, endpoint=document.app, methods=["GET", "OPTIONS"]))
    return mcp, asgi


class ConnectorGate:
    """The ASGI endpoint of the four routes."""

    def __init__(self) -> None:
        self._asgi: Any = None
        self._verifier: Any = None

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        path = scope["path"]
        if self._asgi is None or not config.enabled() or path not in PATHS or path.endswith("/"):
            return await _json(send, 404, b'{"detail":"Not Found"}')
        if path == MCP_PATH:
            token = _bearer(scope)
            if token is not None:
                if scope["method"] != "POST":
                    # Stateless: no stream to open, no session to delete.
                    return await _json(send, 405, b'{"detail":"Method Not Allowed"}', (b"allow", b"POST"))
                try:
                    await self._verifier.check_keys(token)
                except AuthUnavailable:
                    logger.error("mcp: Clerk's signing keys are unreachable")
                    return await _json(send, 503, b'{"detail":"Sign-in is temporarily unavailable"}',
                                       (b"retry-after", b"30"))
        await self._asgi(scope, receive, send)

    @asynccontextmanager
    async def run(self, app: Any, *, verifier: Any = None, runtime: Optional[Runtime] = None):
        """Run the server for the life of *app*. ``verifier`` and ``runtime``
        are replaced in tests only."""
        if not config.enabled():
            yield
            return
        try:
            cfg = config.load()
            verifier = verifier or ClerkAccessTokenVerifier(cfg)
            mcp, asgi = build(app, cfg, verifier, runtime or Runtime(app))
        except Exception as exc:
            logger.error("MCP connector NOT started, the API is unaffected: %s", exc,
                         exc_info=not isinstance(exc, config.ConfigError))
            yield
            return
        async with mcp.session_manager.run():
            self._asgi, self._verifier = asgi, verifier
            logger.warning("MCP connector on at %s", cfg.public_url)
            try:
                yield
            finally:
                self._asgi = self._verifier = None


def _bearer(scope: Any) -> Optional[str]:
    for key, value in scope["headers"]:
        if key == b"authorization" and value[:7].lower() == b"bearer ":
            return value[7:].decode("latin-1")
    return None


async def _json(send: Any, status: int, body: bytes, *headers: tuple) -> None:
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *headers]})
    await send({"type": "http.response.body", "body": body})


gate = ConnectorGate()


def install(app: Any) -> None:
    """Exact paths, so no other route of the API changes its 404 or 405. An
    instance (not a function) is a raw ASGI endpoint for Starlette."""
    for path in PATHS:
        app.router.routes.append(Route(path, endpoint=gate, methods=None, include_in_schema=False,
                                       name="mcp-connector"))

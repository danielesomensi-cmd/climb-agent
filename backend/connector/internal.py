"""A340 — the ONE door between the tools and the app (R1).

A tool names an operation of :data:`OPS` and typed parameters; it can never
pass a method, a path or a URL. The call is an in-process ASGI request into the
app itself, so middleware, subscription check, validation, the per-user write
lock and the error mapping are the app's own — nothing is duplicated and
nothing leaves the process.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import httpx

from backend.api.internal_identity import SCOPE_KEY, InternalIdentity
from backend.connector.errors import ConnectorError

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _iso(v: Any) -> str:
    if not isinstance(v, str) or not _DATE.fullmatch(v):
        raise ValueError(f"not an ISO date: {v!r}")
    return v


def _int(v: Any) -> str:
    if type(v) is not int:
        raise ValueError(f"not an int: {v!r}")
    return str(v)


def _location(v: Any) -> str:
    if v not in ("home", "gym"):
        raise ValueError(f"unknown location: {v!r}")
    return v


@dataclass(frozen=True)
class Operation:
    method: str
    template: str
    path: Mapping[str, Callable[[Any], str]] = field(default_factory=dict)
    query: Mapping[str, Callable[[Any], str]] = field(default_factory=dict)
    #: ``/events`` is many operations behind one URL: the event types are part
    #: of the surface, or a tool could mark done, remove or add customs.
    event_types: frozenset = frozenset()


OPS: Mapping[str, Operation] = {
    "week": Operation("GET", "/api/week/{week_num}", path={"week_num": _int}, query={"today": _iso}),
    "weekly_report": Operation("GET", "/api/reports/weekly", query={"week_start": _iso}),
    "outdoor_sessions": Operation("GET", "/api/outdoor/sessions", query={"since": _iso}),
    "suggest": Operation("GET", "/api/replanner/suggest-sessions",
                         query={"target_date": _iso, "location": _location}),
    "events": Operation("POST", "/api/replanner/events", event_types=frozenset(
        {"move_session", "mark_skipped", "mark_planned", "undo_auto_reschedule"})),
    "quick_add": Operation("POST", "/api/replanner/quick-add"),
    "edit_exercise": Operation("POST", "/api/session/edit-exercise"),
}


def _error(status: int, body: Any) -> ConnectorError:
    """The app's refusal. A stale-plan 409 carries the whole plan: dropped."""
    body = body if isinstance(body, dict) else {}
    detail = body.get("detail")
    if status == 402:
        return ConnectorError("subscription_required",
                              "A climb-agent subscription is required — open https://climbagent.app.", status=402)
    if status == 409 and body.get("code") == "stale_plan":
        return ConnectorError("stale_plan", "The plan changed since the preview: preview again.", status=409)
    if status >= 500:
        return ConnectorError("app_error", "climb-agent had a temporary problem. Try again in a minute.",
                              status=status)
    if isinstance(detail, dict):
        if detail.get("paused"):
            return ConnectorError("plan_paused", "The plan is paused: resume it in the app first.", status=status)
        return ConnectorError(str(detail.get("error") or f"http_{status}"),
                              str(detail.get("message") or "Refused by the app."), status=status)
    if isinstance(detail, list):  # request validation
        text = "; ".join(f"{'.'.join(str(x) for x in e.get('loc', [])[1:])}: {e.get('msg')}" for e in detail[:3])
        return ConnectorError("invalid_request", text, status=status)
    return ConnectorError(f"http_{status}", str(detail or "Refused by the app.")[:500], status=status)


class InternalApi:
    def __init__(self, app: Any) -> None:
        self._app = app

    async def call(self, op: str, user_id: str, *, path: Optional[dict] = None,
                   query: Optional[dict] = None, body: Optional[dict] = None) -> dict:
        spec = OPS[op]  # KeyError: not an operation of the connector
        path, query = dict(path or {}), {k: v for k, v in (query or {}).items() if v is not None}
        if set(path) != set(spec.path) or not set(query) <= set(spec.query):
            raise ValueError(f"{op}: unexpected parameters")
        if (body is None) != (spec.method == "GET"):
            raise ValueError(f"{op}: body mismatch")
        if spec.event_types:
            types = {e.get("event_type") for e in body.get("events") or [{}]}
            if not types <= spec.event_types:
                raise ValueError(f"{op}: event types not allowed: {sorted(map(str, types - spec.event_types))}")
        url = spec.template.format(**{k: spec.path[k](v) for k, v in path.items()})
        params = {k: spec.query[k](v) for k, v in query.items()}
        identity = InternalIdentity(user_id)  # raises without a user, before the app runs

        async def identified(scope, receive, send):
            scope[SCOPE_KEY] = identity
            await self._app(scope, receive, send)

        # raise_app_exceptions=False: the app's own 500 handler answers (and
        # logs) instead of the raw exception reaching the tool.
        transport = httpx.ASGITransport(app=identified, raise_app_exceptions=False, client=("mcp-connector", 0))
        async with httpx.AsyncClient(transport=transport, base_url="http://mcp-connector",
                                     headers={"accept-encoding": "identity"}) as client:
            response = await client.request(spec.method, url, params=params, json=body)
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.status_code >= 400:
            raise _error(response.status_code, data)
        return data

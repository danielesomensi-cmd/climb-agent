"""A340 — shared by the connector tests: a local signing key in place of
Clerk's, an athlete whose plan covers the real today, and a client that speaks
MCP to the real app (``/mcp`` → tools → in-process call → routers → file
storage in ``tmp_path``)."""
from __future__ import annotations

import json
import time
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Optional

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

UID = "11111111-1111-4111-8111-111111111111"
CLERK_ID = "user_athlete"
ISSUER = "https://clerk.example.test"
URL = "https://api.example.test/mcp"
KEY = rsa.generate_private_key(65537, 2048)
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "test_user_state.json"

TODAY = datetime.now(timezone.utc).date()
MONDAY = TODAY - timedelta(days=TODAY.weekday())


def iso(d: date) -> str:
    return d.isoformat()


def token(*, typ: str = "at+jwt", key: Any = KEY, header: Optional[dict] = None, **claims: Any) -> str:
    """An OAuth access token shaped like Clerk's. A claim given as None is left out."""
    now = int(time.time())
    base = {"iss": ISSUER, "iat": now, "nbf": now - 10, "exp": now + 3600, "sub": CLERK_ID, "aud": URL,
            "client_id": "https://claude.ai/oauth/mcp-oauth-client-metadata", "jti": "oat_1",
            "scope": "profile offline_access"}
    payload = {k: v for k, v in (base | claims).items() if v is not None}
    return jwt.encode(payload, key, "RS256", headers={"kid": "k", "typ": typ, **(header or {})})


def jwks() -> dict:
    return {"keys": [json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k", "use": "sig"}]}


def athlete_state(start: Optional[date] = None) -> Dict[str, Any]:
    """The suite's fixture athlete, with a training cycle that started two
    weeks ago, so last, this and next week are all inside it."""
    from backend.engine.macrocycle_v1 import generate_macrocycle

    state = json.loads(FIXTURE.read_text(encoding="utf-8"))
    start = start or MONDAY - timedelta(days=14)
    state["macrocycle"] = generate_macrocycle(state["goal"], state["assessment"]["profile"], state,
                                              start.isoformat(), 12)
    state["trips"] = []
    return state


class Mcp:
    """JSON-RPC over the test client, as a stateless MCP client sends it."""

    def __init__(self, client: Any, bearer: Optional[str] = None) -> None:
        self.client = client
        self.bearer = token() if bearer is None else bearer

    def post(self, method: str, params: Optional[dict] = None, *, bearer: Optional[str] = None, **headers: str):
        bearer = self.bearer if bearer is None else bearer
        return self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                                headers={"host": "api.example.test", "accept": "application/json, text/event-stream",
                                         "mcp-protocol-version": "2025-06-18",
                                         **({"authorization": f"Bearer {bearer}"} if bearer else {}), **headers})

    def call(self, tool: str, **arguments: Any) -> SimpleNamespace:
        r = self.post("tools/call", {"name": tool, "arguments": arguments})
        assert r.status_code == 200, (r.status_code, r.text)
        result = r.json()["result"]
        text = result["content"][0]["text"]
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        return SimpleNamespace(error=bool(result.get("isError")), text=text, data=data)

    def ok(self, tool: str, **arguments: Any) -> Any:
        r = self.call(tool, **arguments)
        assert not r.error, r.text
        return r.data if r.data is not None else r.text

    def refused(self, tool: str, **arguments: Any) -> str:
        r = self.call(tool, **arguments)
        assert r.error, r.text
        return r.text

    def apply(self, tool: str, **arguments: Any) -> Any:
        """Preview, then confirm."""
        preview = self.ok(tool, **arguments)
        return self.ok(tool, **arguments, dry_run=False, preview_code=preview["preview_code"])


def days(plan: dict) -> list:
    return [d for w in plan.get("weeks") or [] for d in w.get("days") or []]


def frozen(state: dict) -> dict:
    """Everything R3 protects: the days before today, every session done or
    skipped, and the logs."""
    plans = deepcopy(state.get("week_plans") or {})
    today = iso(TODAY)
    return {
        "past": {d["date"]: d for p in plans.values() for d in days(p) if d["date"] < today},
        "closed": [(d["date"], s) for p in plans.values() for d in days(p) for s in d.get("sessions") or []
                   if s.get("status") in ("done", "skipped")],
        **{k: deepcopy(state.get(k) or None) for k in ("session_completion_log", "feedback_log", "outdoor_log",
                                               "working_loads")},
    }

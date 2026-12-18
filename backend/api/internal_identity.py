"""A340 — identity of an in-process call (MCP connector → our own routes).

Not a header on purpose. An ASGI server builds ``scope`` itself: everything a
client controls ends up inside ``headers`` / ``path`` / ``query_string`` /
body as *bytes or str*, never as a new top-level key and never as a Python
object of a class of ours. So there is no secret to leak and nothing to strip
at the edge.
"""
from __future__ import annotations

from typing import Any, Mapping, MutableMapping, Optional

SCOPE_KEY = "climb_agent.internal_identity"


class InternalIdentity:
    __slots__ = ("user_id",)

    def __init__(self, user_id: str) -> None:
        if not user_id or not isinstance(user_id, str):
            raise ValueError("internal call without a user")
        self.user_id = user_id

    def __repr__(self) -> str:  # never the id in a log line (B285)
        return "InternalIdentity(***)"


def stamp(scope: MutableMapping[str, Any], user_id: str) -> None:
    scope[SCOPE_KEY] = InternalIdentity(user_id)


def internal_user_id(scope: Mapping[str, Any]) -> Optional[str]:
    ident = scope.get(SCOPE_KEY)
    return ident.user_id if type(ident) is InternalIdentity else None

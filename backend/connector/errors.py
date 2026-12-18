"""A340 — the one exception a tool turns into an answer."""
from __future__ import annotations

from typing import Optional


class ConnectorError(Exception):
    """A refusal the user can be told. ``code`` is for the log and for our own
    branches, ``message`` is what the model reads."""

    def __init__(self, code: str, message: str, *, status: Optional[int] = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.status = code, message, status

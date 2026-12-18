"""A340 — calls per user (R10), separate from the REST limiter.

In memory, like ``backend.api.rate_limit``: one process serves production, and
a restart that forgets the counters only gives calls back.
"""
from __future__ import annotations

import math
import time
from collections import deque
from typing import Callable, Deque, Dict

from backend.connector.config import rate_limits
from backend.connector.errors import ConnectorError

_MINUTE, _DAY = 60.0, 86400.0


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._calls: Dict[str, Deque[float]] = {}

    def hit(self, key: str) -> None:
        """Count one call of *key* or raise ``rate_limited``. A refused call is
        not counted."""
        now, (per_min, per_day) = self._clock(), rate_limits()
        calls = self._calls.setdefault(key, deque())
        while calls and now - calls[0] >= _DAY:
            calls.popleft()
        if len(calls) >= per_day:
            wait = _DAY - (now - calls[-per_day])
            raise ConnectorError("rate_limited", f"Daily limit of {per_day} calls reached. "
                                                 f"Try again in {math.ceil(wait / 3600)} h.")
        if len(calls) >= per_min and now - calls[-per_min] < _MINUTE:
            wait = _MINUTE - (now - calls[-per_min])
            raise ConnectorError("rate_limited", f"Too many calls: {per_min} per minute. "
                                                 f"Try again in {math.ceil(wait)} s.")
        calls.append(now)

"""B421 (D289-1) — the wording of the alert text the athlete reads.

Guard alerts (``guards_v1``) and key-session conflicts / hints
(``key_sessions_v1``) carry a ``message`` the app shows as is. Before B421 they
spoke in ISO dates ("on 2026-12-13"), "within 1 day(s)" and raw session ids
("custom_cs_51b1b0cf"). These helpers word the MESSAGE only: codes, dates,
ids and every structured field keep their machine form.

Pure and deterministic: no locale (``strftime('%a')`` depends on it), no clock.
The day format is the app's own ``shortDay`` ("Sun 13 Dec").
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Mapping, Optional, Union

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

DayLike = Union[str, date, None]


def _as_date(value: DayLike) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def short_day(value: DayLike) -> str:
    """``2026-12-13`` → ``Sun 13 Dec``. Anything that is not an ISO day comes
    back as it was (never raises)."""
    d = _as_date(value)
    if d is None:
        return str(value or "")
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"


def day_span(first: DayLike, last: DayLike) -> str:
    """``Sat 12 Dec – Sun 13 Dec`` (one day → that day)."""
    a, b = short_day(first), short_day(last)
    return a if a == b else f"{a} – {b}"


def days_text(n: int) -> str:
    """``within {days_text(n)}``: ``a day`` / ``2 days``."""
    return "a day" if int(n) == 1 else f"{int(n)} days"


def relative_days(n: int, side: str) -> str:
    """Distance in days, said the way one says it: ``the day after`` /
    ``2 days after`` / ``the day before`` / ``2 days before``; 0 → ``the same
    day as``. *side* is ``after`` or ``before``."""
    n = abs(int(n))
    if n == 0:
        return "the same day as"
    return f"the day {side}" if n == 1 else f"{n} days {side}"


def humanize_id(session_id: Any) -> str:
    """A session id made readable when nothing better is known:
    ``strength_long`` → ``Strength long``; an opaque custom id
    (``custom_cs_51b1b0cf``) → ``Custom session`` — never the id itself."""
    sid = str(session_id or "").strip()
    if not sid:
        return "Session"
    if sid.startswith("custom_"):
        return "Custom session"
    return sid.replace("_", " ").strip().capitalize()


def session_label(s: Optional[Mapping[str, Any]]) -> str:
    """A session for the reader: its own name (a custom's, a slot's), else its
    id made readable (``humanize_id``)."""
    s = s or {}
    name = s.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return humanize_id(s.get("session_id"))


def ref_text(ref: Any) -> str:
    """A ``"<date> <session_id>"`` reference (``key_sessions_v1`` ``tests`` /
    ``with`` strings) for the reader: ``Test max hang 5s on Tue 15 Dec``."""
    d, _, sid = str(ref or "").partition(" ")
    if not sid:
        return short_day(d)
    return f"{humanize_id(sid)} on {short_day(d)}"


__all__ = ["day_span", "days_text", "humanize_id", "ref_text", "relative_days", "session_label", "short_day"]

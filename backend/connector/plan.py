"""A340 — the checks every tool shares, made on a fresh read of the plan.

They are not a copy of the engine's: for a past day, or for a session already
done or skipped, the engine answers 200 to a skip, a restore, an add and an edit
(the app never sends those). Here they are refused before the engine is called.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, List, Literal, Mapping, Optional, Tuple

from backend.connector.context import Account
from backend.connector.errors import ConnectorError
from backend.connector.internal import InternalApi
from backend.connector.projections import OPEN, plan_days, session_ref

_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
Slot = Literal["morning", "lunch", "evening"]
SLOTS = ("morning", "lunch", "evening")


def parse_day(value: Any, name: str) -> date:
    try:
        if _ISO.fullmatch(str(value)):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise ConnectorError("invalid_date", f"{name} must be a date like 2026-12-31, not {str(value)[:40]!r}.")


def server_today() -> date:
    return datetime.now(timezone.utc).date()


def athlete_today(today: Optional[str]) -> str:
    """R8: the user's local date, trusted within a day of the server's."""
    server = server_today()
    if today is None:
        return server.isoformat()
    day = parse_day(today, "today")
    if abs((day - server).days) > 1:
        raise ConnectorError("invalid_date", f"today={today} is not the current date: the server's is {server}.")
    return day.isoformat()


def require_open_dates(today: str, **dates: str) -> None:
    """R3: nothing before today changes — the later of the user's and the
    server's date, so a wrong ``today`` cannot open yesterday."""
    floor = max(today, server_today().isoformat())
    for name, value in dates.items():
        if parse_day(value, name).isoformat() < floor:
            raise ConnectorError("past_day", f"{value} is in the past: past days cannot be changed.")


def require_active_plan(account: Account) -> None:
    if account.paused:
        raise ConnectorError("plan_paused", "The plan is paused: resume it in the app first.")


def monday(day: str) -> date:
    d = date.fromisoformat(day)
    return d - timedelta(days=d.weekday())


async def week_of(api: InternalApi, user_id: str, day: str, today: str) -> dict:
    """``GET /api/week`` for the week that contains *day*.

    The endpoint counts weeks from 1 and reads 0 as "the current one", so a
    naive ``current + offset`` could silently answer with another week: the
    number comes from the dates, and the answer's own date is checked."""
    answer = await api.call("week", user_id, path={"week_num": 0}, query={"today": today})
    start = (answer.get("week_plan") or {}).get("start_date") or monday(today).isoformat()
    wanted = monday(day)
    offset = (wanted - date.fromisoformat(start)).days // 7
    if offset:
        number = int(answer["week_num"]) + offset
        if number < 1:
            raise ConnectorError("outside_cycle", "That week is before the current training cycle.")
        try:
            answer = await api.call("week", user_id, path={"week_num": number}, query={"today": today})
        except ConnectorError as exc:
            if exc.status != 404:
                raise
            raise ConnectorError("outside_cycle", "That week is after the end of the training cycle. A new cycle "
                                                  "starts in the app.") from None
    plan = answer.get("week_plan")
    if not plan:
        raise ConnectorError("no_week", "No plan is stored for that week.")
    if plan.get("start_date") != wanted.isoformat():
        raise ConnectorError("outside_cycle", "That week is outside the training cycle.")
    return answer


def find_day(plan: Mapping[str, Any], day: str) -> dict:
    for d in plan_days(plan):
        if d.get("date") == day:
            return d
    raise ConnectorError("no_day", f"{day} is not in the plan.")


def find_session(plan: Mapping[str, Any], day: str, ref: Optional[str], slot: Optional[str]) -> Tuple[int, dict]:
    """``(index in the day, session)`` — exactly one, or a refusal that lists
    what is there."""
    sessions = find_day(plan, day).get("sessions") or []
    hits = [(i, s) for i, s in enumerate(sessions)
            if (ref is None or ref in (session_ref(s), s.get("session_id"))) and (slot is None or s.get("slot") == slot)]
    if len(hits) == 1:
        return hits[0]
    there = ", ".join(f"{s.get('slot')} {session_ref(s)}" for s in sessions) or "no session"
    if hits:
        raise ConnectorError("ambiguous_session", f"More than one session matches on {day}: {there}. "
                                                  "Give slot and session_ref.")
    raise ConnectorError("no_session", f"No such session on {day}. That day has: {there}.")


def require_open_session(s: Mapping[str, Any]) -> None:
    if s.get("status") == "skipped":
        raise ConnectorError("closed_session", "That session is skipped: restore it first with restore_session.")
    if s.get("status") not in OPEN:
        raise ConnectorError("closed_session", f"That session is already {s.get('status')}: it cannot be changed.")


def free_slots(day: Mapping[str, Any]) -> List[str]:
    from backend.engine.other_activity_v1 import other_activity_slots

    taken = [s.get("slot") for s in day.get("sessions") or []] + other_activity_slots(dict(day))
    return [x for x in SLOTS if x not in taken + [day.get("outdoor_slot")]]


def require_free_slot(day: Mapping[str, Any], slot: str) -> None:
    """The engine would replace what is there without a word."""
    free = free_slots(day)
    if slot not in free:
        raise ConnectorError("slot_taken", f"{day.get('date')} {slot} is already taken. Free that day: "
                                           f"{', '.join(free) or 'none'}.")


def rescheduled_by_skip(plan: Mapping[str, Any], day: str, stub: Mapping[str, Any]) -> List[dict]:
    """The automatic re-schedules (A315) the skip of *stub* caused: the records
    right after it in the plan's own log, each followed by its own event."""
    log = [a for a in plan.get("adaptations") or [] if isinstance(a, Mapping)]
    start = None
    for i, a in enumerate(log):
        ev = a.get("event") or {}
        if (ev.get("event_type") == "mark_skipped" and ev.get("date") == day
                and ev.get("slot") in (None, stub.get("slot")) and ev.get("session_ref") in (None, session_ref(stub))):
            start = i + 1
    out: List[dict] = []
    for a in log[start:] if start is not None else []:
        if a.get("type") == "auto_reschedule":
            out.append(dict(a))
        elif not (a.get("event") or {}).get("auto"):
            break
    return out


def open_copies(plan: Mapping[str, Any], records: Iterable[Mapping[str, Any]], today: str) -> List[Tuple[str, dict]]:
    """``(date, session)`` of every session added automatically for the keys of
    *records* that can still be done — wherever it is now: the user may have
    moved it, or skipped it and got another one."""
    keys = {k for r in records for k in r.get("keys") or []}
    same = {a.get("id") for a in plan.get("adaptations") or [] if isinstance(a, Mapping)
            and a.get("type") == "auto_reschedule" and keys & set(a.get("keys") or [])}
    return [(d["date"], s) for d in plan_days(plan) if d["date"] >= today for s in d.get("sessions") or []
            if s.get("auto_reschedule_id") in same and s.get("status") in OPEN]


def can_undo(record_date: Any, day: str, s: Mapping[str, Any]) -> bool:
    """The engine's conditions for ``undo_auto_reschedule``, for an open copy."""
    return record_date == day and not s.get("_user_edited")


def preview_code(tool: str, args: Mapping[str, Any], plan: Mapping[str, Any], effects: Any) -> str:
    """What binds a confirmation to ONE preview: the request, the version of
    the plan and the effects that were shown. The plan revision alone would let
    a preview of A confirm B."""
    seen = [tool, args, plan.get("start_date"), plan.get("plan_revision"), effects]
    return hashlib.sha256(json.dumps(seen, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]

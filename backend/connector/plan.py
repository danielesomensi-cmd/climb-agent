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
    raise ConnectorError("invalid_date", f"{name} must be a date like 2026-12-31, not {value!r}.")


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
    start = (answer.get("week_plan") or {}).get("start_date")
    wanted = monday(day)
    offset = (wanted - date.fromisoformat(start)).days // 7 if start else 0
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
                                                  "Give both slot and session_ref.")
    raise ConnectorError("no_session", f"No such session on {day}. That day has: {there}.")


def require_open_session(s: Mapping[str, Any]) -> None:
    if s.get("status") not in OPEN:
        raise ConnectorError("closed_session", f"That session is already {s.get('status')}: it cannot be changed.")


def require_free_slot(day: Mapping[str, Any], slot: str) -> None:
    """The engine would replace what is there without a word."""
    from backend.engine.other_activity_v1 import other_activity_slots

    taken = [s.get("slot") for s in day.get("sessions") or []] + other_activity_slots(dict(day))
    if day.get("outdoor_slot"):
        taken.append(day["outdoor_slot"])
    if slot in taken:
        free = ", ".join(x for x in SLOTS if x not in taken) or "none"
        raise ConnectorError("slot_taken", f"{day.get('date')} {slot} is already taken. Free that day: {free}.")


def rescheduled_by_skip(plan: Mapping[str, Any], day: str, stub: Mapping[str, Any]) -> List[dict]:
    """The automatic re-schedules (A315) the skip of *stub* caused: the records
    right after it in the plan's own log."""
    log = [a for a in plan.get("adaptations") or [] if isinstance(a, Mapping)]
    refs = {session_ref(stub), stub.get("session_id")}
    start = None
    for i, a in enumerate(log):
        ev = a.get("event") or {}
        if ev.get("event_type") == "mark_skipped" and ev.get("date") == day and (
                ev.get("session_ref") in refs if ev.get("session_ref") else ev.get("slot") == stub.get("slot")):
            start = i + 1
    out: List[dict] = []
    for a in log[start:] if start is not None else []:
        if a.get("type") != "auto_reschedule":
            break
        out.append(dict(a))
    return out


def can_undo_reschedule(plan: Mapping[str, Any], record: Mapping[str, Any], today: str) -> bool:
    """The engine's conditions for ``undo_auto_reschedule``."""
    if str(record.get("date")) < today or any(
            a.get("type") == "auto_reschedule_declined" and a.get("adaptation_id") == record.get("id")
            for a in plan.get("adaptations") or [] if isinstance(a, Mapping)):
        return False
    added = next((s for d in plan_days(plan) if d.get("date") == record.get("date")
                  for s in d.get("sessions") or [] if s.get("auto_reschedule_id") == record.get("id")), None)
    return added is not None and added.get("status") in OPEN and not added.get("_user_edited")


def preview_code(tool: str, args: Mapping[str, Any], plan: Mapping[str, Any], effects: Any) -> str:
    """What binds a confirmation to ONE preview: the request, the version of
    the plan and the effects that were shown. The plan revision alone would let
    a preview of A confirm B."""
    seen = [tool, args, plan.get("start_date"), plan.get("plan_revision"), effects]
    return hashlib.sha256(json.dumps(seen, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def new_warnings(before: Iterable[str], after: Iterable[str]) -> List[str]:
    known = set(before)
    return [m for m in after if m not in known]

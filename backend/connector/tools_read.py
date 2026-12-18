"""A340 — the five read tools."""
from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any, Dict, List, Optional

from mcp.types import CallToolResult, ToolAnnotations
from pydantic import Field

from backend.connector import plan as P
from backend.connector import projections as V
from backend.connector.config import APP_URL
from backend.connector.context import Account, athlete_context, day_limits, read_account
from backend.connector.errors import ConnectorError

Today = Annotated[Optional[str], Field(description="The user's local date, YYYY-MM-DD.")]


def register(mcp: Any, runtime: Any) -> None:
    api = runtime.api

    def tool(title: str):
        return mcp.tool(title=title, structured_output=False,
                        annotations=ToolAnnotations(title=title, read_only_hint=True, open_world_hint=False))

    @tool("Athlete context")
    async def get_athlete_context(
        date: Annotated[Optional[str], Field(description="Day to compute it for, YYYY-MM-DD. Default: today.")] = None,
        today: Today = None,
    ) -> CallToolResult:
        """Who the athlete is right now: position in the training cycle, official maxima, training loads, key
        sessions of the week, recovery limits of the next days, active limitations, recent sessions. Read it before
        giving advice."""
        async def run(user_id: str) -> str:
            now = P.athlete_today(today)
            day = P.parse_day(date, "date").isoformat() if date else now
            if abs((P.parse_day(day, "date") - P.parse_day(now, "today")).days) > 28:
                raise ConnectorError("invalid_date", "date must be within 28 days of today.")
            try:
                # The app builds a week the first time it is read: without
                # this, a Monday morning would show every key session missing.
                await api.call("week", user_id, path={"week_num": 0}, query={"today": now})
            except ConnectorError as exc:
                if exc.status not in (404, 422):  # no such week: the cycle is over
                    raise
            text = await athlete_context(user_id, day)
            return f"{text[:V.MAX_CHARS - 60]}\napp_url: {APP_URL}/today"
        return await runtime.run("get_athlete_context", run)

    @tool("Week plan")
    async def get_week(
        week_offset: Annotated[int, Field(ge=-4, le=2, description="0 = this week, -1 = last, 1 = next.")] = 0,
        today: Today = None,
    ) -> CallToolResult:
        """The training plan of one week: for each day the sessions (slot, session_ref, name, status, minutes,
        place), outdoor days, key sessions and warnings. Use session_ref and slot in the other tools. "not_logged": the
        day is over and the app does not know if the session was done."""
        async def run(user_id: str) -> str:
            now = P.athlete_today(today)
            account = await read_account(user_id)
            day = (P.monday(now) + timedelta(days=7 * week_offset)).isoformat()
            return V.week(await P.week_of(api, user_id, day, now), account, now)
        return await runtime.run("get_week", run)

    @tool("Session details")
    async def get_session(
        date: Annotated[str, Field(description="YYYY-MM-DD")],
        session_ref: Annotated[Optional[str], Field(description="From get_week. Optional if the day has one session.")] = None,
        slot: Annotated[Optional[str], Field(description="From get_week. Needed when the day has the same session twice.")] = None,
        today: Today = None,
    ) -> CallToolResult:
        """The exercises of one session in order: dose, load or grade, rest, note; for a done session also what
        was done and how it felt. `position` identifies an exercise for edit_exercise."""
        async def run(user_id: str) -> str:
            now, day = P.athlete_today(today), P.parse_day(date, "date").isoformat()
            account = await read_account(user_id)
            answer = await P.week_of(api, user_id, day, now)
            return V.session(day, P.find_session(answer["week_plan"], day, session_ref, slot)[1], account, now)
        return await runtime.run("get_session", run)

    @tool("Training history")
    async def get_history(
        days: Annotated[int, Field(ge=1, le=28, description="How many days back, today included.")] = 14,
        today: Today = None,
    ) -> CallToolResult:
        """What was actually done in the last days: sessions done, skipped or not logged, outdoor days with routes
        and top grade. load_score is the app's training-load number, not kilos; felt counts the exercise ratings."""
        async def run(user_id: str) -> str:
            now = P.athlete_today(today)
            account = await read_account(user_id)
            since = (P.parse_day(now, "today") - timedelta(days=days - 1)).isoformat()
            reports, week = [], P.monday(since)
            while week.isoformat() <= now:
                reports.append(await api.call("weekly_report", user_id, query={"week_start": week.isoformat()}))
                week += timedelta(days=7)
            outdoor = await api.call("outdoor_sessions", user_id, query={"since": since})
            return V.history(reports, outdoor.get("sessions") or [], account, since=since, today=now)
        return await runtime.run("get_history", run)

    @tool("Sessions that can be added")
    async def suggest_sessions(
        date: Annotated[str, Field(description="A day of this week, today or later, YYYY-MM-DD.")],
        place: Annotated[Optional[str], Field(description='"home" or a gym id or name. Default: every saved place.')] = None,
        today: Today = None,
    ) -> CallToolResult:
        """Sessions that can be added on a day of this week with add_session, each with the places whose equipment
        fits, plus the free slots and the recovery limits of that day. `extra`: it fits, but the engine did not pick
        it for that day. Minutes are approximate."""
        async def run(user_id: str) -> str:
            now = P.athlete_today(today)
            P.require_open_dates(now, date=date)
            account = await read_account(user_id)
            week = await current_week(api, user_id, date, now)
            places = [account.place(place)] if place else list(account.places.values())
            rows = await addable(api, user_id, account, date, places)
            return V.suggestions(date, rows, P.free_slots(P.find_day(week["week_plan"], date)),
                                 await day_limits(user_id, now, date))
        return await runtime.run("suggest_sessions", run)


async def current_week(api: Any, user_id: str, day: str, today: str) -> dict:
    """The week of *day*, which must be the current one: ``suggest-sessions``
    always reads that week, whatever date it is asked for."""
    answer = await api.call("week", user_id, path={"week_num": 0}, query={"today": today})
    start = (answer.get("week_plan") or {}).get("start_date")
    if start != P.monday(day).isoformat():
        raise ConnectorError("not_this_week", f"Only for the week of {start}: for another week, add it in the "
                             "app.")
    return answer


async def addable(api: Any, user_id: str, account: Account, day: str, places: List[Any]) -> List[Dict[str, Any]]:
    """The app's suggestions for that day, each with the places it fits (R4)."""
    from backend.engine.planner_v2 import _SESSION_META, session_duration_min

    rows: Dict[str, Dict[str, Any]] = {}
    for location in sorted({p.location for p in places}):
        answer = await api.call("suggest", user_id, query={"target_date": day, "location": location})
        for kind in ("suggestions", "supplementary"):
            for s in answer.get(kind) or []:
                sid = s["session_id"]
                meta = _SESSION_META.get(sid) or {}
                fit = [account.label(p) for p in places if p.location == location and account.missing_equipment(sid, p) == set()]
                if not fit:
                    continue
                row = rows.setdefault(sid, V.compact({
                    "session_id": sid, "name": s.get("session_name"), "minutes": session_duration_min(sid),
                    "intensity": meta.get("intensity"), "hard": bool(meta.get("hard")),
                    "finger": bool(meta.get("finger")), "extra": kind == "supplementary", "places": [],
                }))
                row["places"] = row.get("places", []) + fit
    return sorted(rows.values(), key=lambda r: bool(r.get("extra")))

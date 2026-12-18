"""A340 — the five write tools, all through one protocol (W1-W4).

Preview: read the week → checks → the app's own dry run → what would change and
a ``preview_code``. Confirmation: the same three steps again, and the write goes
out only if they give the same code — same request, same version of the plan,
same effects as the ones the user agreed to. ``base_revision`` (the revision
just read) lets the app refuse it if the plan moves in between. Nothing is ever
retried.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Annotated, Any, Awaitable, Callable, Dict, List, Literal, Optional

from mcp.types import CallToolResult, ToolAnnotations
from pydantic import Field

from backend.connector import plan as P
from backend.connector import projections as V
from backend.connector.config import APP_URL
from backend.connector.context import Account, day_limits, read_account
from backend.connector.errors import ConnectorError
from backend.connector.tools_read import addable, current_week

Day = Annotated[str, Field(description="YYYY-MM-DD, today or later.")]
SlotOf = Annotated[str, Field(description="Slot of the session, from get_week.")]
Ref = Annotated[str, Field(description="session_ref from get_week.")]
Today = Annotated[str, Field(description="The user's local date, YYYY-MM-DD.")]
DryRun = Annotated[bool, Field(description="true = preview, nothing is saved. false = apply, with preview_code.")]
Code = Annotated[Optional[str], Field(description="From the preview the user agreed to. Needed when dry_run=false.")]

_NEXT = ("Nothing is saved yet. Tell the user what will change, warnings included. If they agree, repeat the same "
         "call with dry_run=false and this preview_code.")


@dataclass
class Change:
    """One validated request, ready for the app."""
    op: str
    body: Dict[str, Any]
    summary: str
    notes: List[str] = field(default_factory=list)
    #: What the engine advises against on the day the session lands on.
    limits: List[str] = field(default_factory=list)
    #: Extra effects to show, computed on the plan before and after.
    detail: Optional[Callable[[dict, dict], Dict[str, Any]]] = None


def _rescheduled(record: dict, plan: dict, account: Account) -> str:
    replaced = record.get("replaced") or {}
    copy = next((s for d in V.plan_days(plan) for s in d.get("sessions") or []
                 if s.get("auto_reschedule_id") == record.get("adaptation_id")), {})
    place = V.place_name(copy, account)
    return (f"{V.name_of(record.get('session_id'), account)} is added on {record.get('date')} {record.get('slot')}"
            + (f", {place}" if place else "") + ", because the week still needs it"
            + (f"; it replaces {V.name_of(replaced.get('session_id'), account)}." if replaced else "."))


def _lost_keys(before: dict, after: dict) -> List[str]:
    """The key sessions the week is left without. Read from the engine's own
    count before and after, automatic copies included: its ``key_removed``
    looks at the change alone, and is worded for a session that takes
    another's place."""
    from backend.api.auto_reschedule import debts

    was = debts(before.get("key_status"))
    return [f"{r.get('label') or r['key']} is a key session of the week: after this change the week is short of one."
            for r in (after.get("key_status") or {}).get("requirements") or []
            if int(r.get("debt") or 0) > was.get(r["key"], 0)]


def _double_booked(old: dict, new: dict) -> List[str]:
    def twice(plan: dict) -> set:
        busy = Counter((d.get("date"), s.get("slot")) for d in V.plan_days(plan) for s in d.get("sessions") or []
                       if s.get("status") != "skipped")
        return {k for k, n in busy.items() if n > 1}

    return [f"{day} {slot} then has more than one session." for day, slot in sorted(twice(new) - twice(old))]


def _effects(before: dict, answer: dict, account: Account, change: Change) -> Dict[str, Any]:
    from backend.engine.guards_v1 import new_warnings

    # The dry run shows the week with the automatic copies apart.
    after = answer.get("after_auto") or answer
    old, new = before["week_plan"], after["week_plan"]
    auto = answer.get("would_auto_reschedule") or answer.get("auto_reschedules") or []
    alerts = [[*(x.get("guard_warnings") or []), *(x.get("week_guard_warnings") or [])] for x in (before, after)]
    return V.compact({
        "days": V.changed_days(old, new, account),
        **(change.detail(old, new) if change.detail else {}),
        "also_rescheduled": [_rescheduled(a, new, account) for a in auto],
        "key_conflicts": _lost_keys(before, after) + V.messages(
            c for c in answer.get("key_conflicts") or [] if c.get("code") != "key_removed"),
        "new_warnings": V.messages(new_warnings(*alerts)),
        "recovery_limits": change.limits,
        "notes": change.notes + _double_booked(old, new),
    })


async def _run(runtime: Any, user_id: str, tool: str, args: Dict[str, Any], dates: Dict[str, str], *, today: str,
               dry_run: bool, preview_code: Optional[str], current_only: bool = False,
               build: Callable[[str, dict, Account, str], Awaitable[Change]]) -> str:
    api = runtime.api
    today = P.athlete_today(today)
    P.require_open_dates(today, **dates)
    if not dry_run and not preview_code:
        raise ConnectorError("preview_first", "Preview first: call with dry_run=true, tell the user what would "
                                              "change, then repeat with the preview_code.")
    account = await read_account(user_id)
    P.require_active_plan(account)
    day = next(iter(dates.values()))
    week = await (current_week if current_only else P.week_of)(api, user_id, day, today)
    plan = week["week_plan"]
    change = await build(user_id, week, account, today)

    body = {**change.body, "week_plan": plan, "today": today}
    effects = _effects(week, await api.call(change.op, user_id, body={**body, "dry_run": True}), account, change)
    code = P.preview_code(tool, args, plan, effects)
    if dry_run:
        return V.render({"preview": True, "change": change.summary, **effects, "preview_code": code, "next": _NEXT},
                        cut=("new_warnings", "key_conflicts", "days"))
    if preview_code != code:
        raise ConnectorError("preview_mismatch", "Not applied: the plan or the request is no longer the one of that "
                                                 "preview. Preview again and ask the user again.")
    runtime.writing()
    answer = await api.call(change.op, user_id, body={**body, "base_revision": plan.get("plan_revision")})
    return V.render({"done": True, "change": change.summary, **_effects(week, answer, account, change),
                     "app_url": f"{APP_URL}/week"}, cut=("new_warnings", "key_conflicts", "days"))


def register(mcp: Any, runtime: Any) -> None:
    api = runtime.api

    def tool(title: str, *, destructive: bool):
        # For MCP "not destructive" means "only adds": true for add_session alone.
        return mcp.tool(title=title, structured_output=False, annotations=ToolAnnotations(
            title=title, read_only_hint=False, destructive_hint=destructive, idempotent_hint=False,
            open_world_hint=False))

    @tool("Move a session", destructive=True)
    async def move_session(
        from_date: Day, from_slot: SlotOf, session_ref: Ref, to_date: Day,
        to_slot: Annotated[P.Slot, Field(description="A free slot of that day.")],
        today: Today, dry_run: DryRun = True, preview_code: Code = None,
    ) -> CallToolResult:
        """Move a planned session to a free slot of the same week (Monday to Sunday). Two calls: preview, then
        apply after the user agrees."""
        async def build(user_id: str, week: dict, account: Account, now: str) -> Change:
            if P.monday(from_date) != P.monday(to_date):
                raise ConnectorError("other_week", "A session can only move within its own week (Monday to Sunday).")
            s = P.find_session(week["week_plan"], from_date, session_ref, from_slot)[1]
            P.require_open_session(s)
            P.require_free_slot(P.find_day(week["week_plan"], to_date), to_slot)
            return Change("events", {"events": [{
                "event_type": "move_session", "from_date": from_date, "from_slot": from_slot,
                "session_ref": s["session_id"], "to_date": to_date, "to_slot": to_slot}]},
                f"Move {V.session_name(s, account)} from {from_date} {from_slot} to {to_date} {to_slot}.",
                limits=[] if from_date == to_date else await day_limits(
                    user_id, now, to_date, without=(from_date, from_slot, s["session_id"])))

        args = {"from_date": from_date, "from_slot": from_slot, "session_ref": session_ref, "to_date": to_date,
                "to_slot": to_slot}
        return await runtime.run("move_session", lambda user_id: _run(
            runtime, user_id, "move_session", args, {"from_date": from_date, "to_date": to_date}, today=today,
            dry_run=dry_run, preview_code=preview_code, build=build), dry_run=dry_run)

    @tool("Skip a session", destructive=True)
    async def skip_session(
        date: Day, slot: SlotOf, session_ref: Ref, today: Today, dry_run: DryRun = True, preview_code: Code = None,
    ) -> CallToolResult:
        """Skip a planned session. If it was a key session of the week, the engine may add it again on another
        day: the preview says so. Two calls: preview, then apply after the user agrees."""
        async def build(user_id: str, week: dict, account: Account, now: str) -> Change:
            s = P.find_session(week["week_plan"], date, session_ref, slot)[1]
            P.require_open_session(s)
            return Change("events", {"events": [{"event_type": "mark_skipped", "date": date, "slot": slot,
                                                 "session_ref": s["session_id"]}]},
                          f"Skip {V.session_name(s, account)} on {date} {slot}.")

        args = {"date": date, "slot": slot, "session_ref": session_ref}
        return await runtime.run("skip_session", lambda user_id: _run(
            runtime, user_id, "skip_session", args, {"date": date}, today=today, dry_run=dry_run,
            preview_code=preview_code, build=build), dry_run=dry_run)

    @tool("Restore a skipped session", destructive=True)
    async def restore_session(
        date: Day, slot: SlotOf, session_ref: Ref, today: Today, dry_run: DryRun = True, preview_code: Code = None,
    ) -> CallToolResult:
        """Put a skipped session back on the plan, and take away the copy the engine added when it was skipped.
        Two calls: preview, then apply after the user agrees."""
        async def build(user_id: str, week: dict, account: Account, now: str) -> Change:
            plan = week["week_plan"]
            s = P.find_session(plan, date, session_ref, slot)[1]
            if s.get("status") != "skipped":
                raise ConnectorError("not_skipped", f"That session is {s.get('status') or 'planned'}, not skipped.")
            if sum(1 for x in P.find_day(plan, date).get("sessions") or []
                   if x.get("slot") == slot and x.get("status") in ("done", "skipped")) != 1:
                raise ConnectorError("ambiguous_session", "Another done or skipped session is in the same slot: "
                                                          "restore it in the app.")
            if sum(1 for x in P.find_day(plan, date).get("sessions") or []
                   if x.get("status") == "skipped" and V.session_ref(x) == V.session_ref(s)) != 1:
                raise ConnectorError("ambiguous_session", "That session was skipped twice that day: restore it in "
                                                          "the app.")
            # Day and slot only. With the id of the stand-in, the app's log
            # would also lose a session done that day under the same id.
            events = [{"event_type": "mark_planned", "date": date, "slot": slot}]
            records = {r["id"]: r for r in P.rescheduled_by_skip(plan, date, s)}
            notes = []
            for day, copy in P.open_copies(plan, records.values(), now):
                record = records.get(copy["auto_reschedule_id"])
                if record and P.can_undo(record.get("date"), day, copy):
                    events.append({"event_type": "undo_auto_reschedule", "adaptation_id": record["id"]})
                else:
                    notes.append(f"{V.session_name(copy, account)} on {day} {copy.get('slot')}, added automatically "
                                 "for the same key session, stays on the plan.")
            return Change("events", {"events": events},
                          f"Restore {V.session_name(s, account)} on {date} {slot}.", notes)

        args = {"date": date, "slot": slot, "session_ref": session_ref}
        return await runtime.run("restore_session", lambda user_id: _run(
            runtime, user_id, "restore_session", args, {"date": date}, today=today, dry_run=dry_run,
            preview_code=preview_code, build=build), dry_run=dry_run)

    @tool("Add a session", destructive=False)
    async def add_session(
        date: Day, slot: Annotated[P.Slot, Field(description="A free slot of that day.")],
        session_id: Annotated[str, Field(description="From suggest_sessions for that day.")],
        place: Annotated[str, Field(description="One of the places of that session in suggest_sessions.")],
        today: Today, dry_run: DryRun = True, preview_code: Code = None,
    ) -> CallToolResult:
        """Add one of the suggested sessions to a day of this week. To take it away again the user removes it in
        the app. Two calls: preview, then apply after the user agrees."""
        async def build(user_id: str, week: dict, account: Account, now: str) -> Change:
            where = account.place(place)
            P.require_free_slot(P.find_day(week["week_plan"], date), slot)
            row = next((r for r in await addable(api, user_id, account, date, [where])
                        if r["session_id"] == session_id), None)
            if row is None:
                missing = account.missing_equipment(session_id, where)
                raise ConnectorError("not_addable", f"{session_id} cannot be added on {date} at {where.name}"
                                     + (f": missing {', '.join(sorted(missing))}." if missing else
                                        ". Use an id from suggest_sessions for that day and place."))
            return Change("quick_add", {"session_id": session_id, "target_date": date, "slot": slot,
                                        "location": where.location,
                                        "gym_id": where.id if where.location == "gym" else None},
                          f"Add {row.get('name') or session_id} on {date} {slot}, {where.name}.",
                          limits=await day_limits(user_id, now, date))

        args = {"date": date, "slot": slot, "session_id": session_id, "place": place}
        return await runtime.run("add_session", lambda user_id: _run(
            runtime, user_id, "add_session", args, {"date": date}, today=today, dry_run=dry_run,
            preview_code=preview_code, current_only=True, build=build), dry_run=dry_run)

    @tool("Fix a grade or a note", destructive=True)
    async def edit_exercise(
        date: Day, slot: SlotOf, session_ref: Ref,
        exercise_id: Annotated[str, Field(description="From get_session.")],
        today: Today,
        position: Annotated[Optional[int], Field(ge=1, description="From get_session. Needed when the exercise "
                                                                   "appears twice.")] = None,
        suggested_grade: Annotated[Optional[str], Field(max_length=8, description="New grade: French for routes, "
                                                        "Fontainebleau for boulders.")] = None,
        notes: Annotated[Optional[str], Field(max_length=500, description="New note. It replaces the current "
                                                                         "one: to keep that, send both texts.")] = None,
        clear: Annotated[Optional[List[Literal["suggested_grade", "notes"]]], Field(
            description="Take back an earlier fix.")] = None,
        dry_run: DryRun = True, preview_code: Code = None,
    ) -> CallToolResult:
        """Fix the target grade or the note of one exercise of a planned session (not of a custom one). Loads,
        sets and exercises are not changed here. Two calls: preview, then apply after the user agrees."""
        async def build(user_id: str, week: dict, account: Account, now: str) -> Change:
            index, s = P.find_session(week["week_plan"], date, session_ref, slot)
            P.require_open_session(s)
            if s.get("is_custom"):
                raise ConnectorError("custom_session", "Custom sessions are edited in the app.")
            rows = V.exercise_rows(s)
            hits = [n for n, r in enumerate(rows, 1) if r.get("exercise_id") == exercise_id
                    and position in (None, n)]
            if len(hits) != 1:
                where = [n for n, r in enumerate(rows, 1) if r.get("exercise_id") == exercise_id]
                raise ConnectorError("ambiguous_exercise" if where else "no_exercise",
                                     f"{exercise_id} is at positions {where}: give one of them." if where else
                                     f"{exercise_id} is not in that session. Read it with get_session.")
            row = rows[hits[0] - 1]
            if suggested_grade is not None and not V.exercise_grade(row):
                raise ConnectorError("no_grade", f"{row.get('name') or exercise_id} has no target grade to change.")

            def detail(old: dict, new: dict) -> Dict[str, Any]:
                def look(plan: dict) -> Dict[str, Any]:
                    r = V.exercise_rows(P.find_day(plan, date)["sessions"][index])[hits[0] - 1]
                    return V.compact({"grade": V.exercise_grade(r), "note": V.exercise_note(r)})
                a, b = look(old), look(new)
                if a == b:
                    raise ConnectorError("no_change", "Nothing would change: the exercise already reads like that.")
                return {"exercise": {"before": a, "after": b}}

            return Change("edit_exercise", V.compact({
                "date": date, "exercise_id": exercise_id, "suggested_grade": suggested_grade, "notes": notes,
                "clear": clear}) | {"session_index": index, "exercise_index": hits[0] - 1},
                f"Change {row.get('name') or exercise_id} in {V.session_name(s, account)} on {date}.", detail=detail)

        args = {"date": date, "slot": slot, "session_ref": session_ref, "exercise_id": exercise_id,
                "position": position, "suggested_grade": suggested_grade, "notes": notes, "clear": clear}
        return await runtime.run("edit_exercise", lambda user_id: _run(
            runtime, user_id, "edit_exercise", args, {"date": date}, today=today, dry_run=dry_run,
            preview_code=preview_code, build=build), dry_run=dry_run)

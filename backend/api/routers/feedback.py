"""Feedback router — atomic session feedback + closed-loop state updates.

A194: This endpoint is atomic. In a single round-trip, the frontend can submit
feedback and have the backend:
  0. refuse with 409 ``session_not_in_plan`` — before any write — a session
     no longer on that day of the stored plan (B414, the 04/11 orphan)
  1. mark_done on current_week_plan (via apply_events)
  2. append to session_completion_log (with dedup guard)
  3. progression feedback update
  4. closed-loop state update (stimulus recency, fatigue proxy)
  5. actual_exercises persistence into the session slot
  6. adaptive replan check — a suggestion only (B369), never a plan change
  7. save state + return updated week_plan

The updated week_plan is returned in the response so the frontend can call
setQueryData(['week', 0], …) instead of issuing a separate refetch.

Scope note (A194 R6): only current_week_plan is updated inline. Past/future
sessions continue through the legacy flow.
"""

from __future__ import annotations

import logging
from copy import deepcopy
from datetime import date as date_type, datetime, timedelta, timezone
from typing import Optional

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.api.deps import (
    current_phase_and_week,
    get_user_id,
    load_state,
    require_active_subscription,
    save_state,
    week_num_to_phase_context,
)
from backend.api import ladder_archive as _ladder_archive
from backend.api.rate_limit import limiter
from backend.api.models import FeedbackRequest
from backend.api.key_status import resolve_today
from backend.api.plan_revision import (
    REVISION_KEY, compute_played_resolved, freeze_played_customs, read_view, revision_of,
    serialized_by_user, write_played_resolved,
)
from backend.api.routers.replanner import _event_floor, _prev_week_days, persist_week_plan
from backend.engine.session_duration import keep_longest, plausible_duration
from backend.engine.adaptive_replan import (
    append_feedback_log,
    build_adaptive_suggestion,
    check_adaptive_replan,
    load_exercises_by_id,
)
from backend.engine.closed_loop_v1 import apply_day_result_to_user_state
from backend.engine.limit_log import entries_for_session
from backend.engine.load_score import compute_actual_load_score, fatigue_map_by_id
from backend.engine.measured_feedback import (
    derive_session_difficulty,
    feedback_rating,
    limitation_suggestion_for_pain,
    log_contract,
    sanitize_log_entry,
    sanitize_pain,
)
from backend.engine.progression_v1 import apply_feedback
from backend.engine.replanner_v1 import SessionNotInPlan, _find_day, _session_matches, apply_events
from backend.engine.resolve_session import normalize_limitations, _check_exercise_limitation

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


def _monday_for_date(iso_date: str) -> Optional[str]:
    """Return the Monday (YYYY-MM-DD) of the ISO week containing *iso_date*."""
    try:
        d = datetime.strptime(iso_date, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None
    return (d - timedelta(days=d.weekday())).isoformat()


def _is_current_macrocycle_monday(state: dict, candidate_monday: str) -> bool:
    """True iff *candidate_monday* is the Monday of the current macrocycle week.

    B287/R-6: computed through week_num_to_phase_context, which anchors on
    _effective_anchor (start_date + pause offset, A223). The previous inline
    arithmetic used the RAW start_date, so after a pause this never matched and
    current_week_plan was left stale for its readers.
    """
    mc = state.get("macrocycle") or {}
    if not mc.get("phases") or not mc.get("start_date"):
        return False
    try:
        current_start = week_num_to_phase_context(mc, 0)["start_date"]
    except (ValueError, KeyError):
        return False
    return candidate_monday == current_start


def _attach_prescribed_reps(log_entry: dict, state: dict, target_date, target_sid) -> None:
    """B363: copy the prescribed reps of each exercise onto its feedback item.

    Looks the session up in the stored week plan (planned, quick-added and
    custom sessions all live there as ``exercises``), falling back to the
    custom session definition. Best effort: an exercise not found keeps no
    ``prescribed_reps`` and progression uses the catalog default.
    """
    items = (log_entry.get("actual") or {}).get("exercise_feedback_v1") or []
    if not items or not target_date or not target_sid:
        return

    reps_by_id: dict = {}
    # A295: the prescribed sets and work time travel with the reps (same three
    # sources): the double progression and the pull-up step need "all sets
    # done", the hang margin needs the prescribed seconds.
    sets_by_id: dict = {}
    work_by_id: dict = {}

    def _collect(exercises) -> None:
        for ex in exercises or []:
            if not isinstance(ex, dict):
                continue
            eid = ex.get("exercise_id")
            if not eid:
                continue
            presc = ex.get("prescription") or {}
            reps = ex.get("reps")
            if reps is None:
                reps = presc.get("reps")
            if isinstance(reps, (int, float)) and reps > 0 and eid not in reps_by_id:
                reps_by_id[eid] = reps
            sets = ex.get("sets") if ex.get("sets") is not None else presc.get("sets")
            if isinstance(sets, (int, float)) and sets > 0 and eid not in sets_by_id:
                sets_by_id[eid] = sets
            work = ex.get("work_seconds") if ex.get("work_seconds") is not None else presc.get("work_seconds")
            if isinstance(work, (int, float)) and work > 0 and eid not in work_by_id:
                work_by_id[eid] = work

    monday = _monday_for_date(target_date)
    plans = [(state.get("week_plans") or {}).get(monday) if monday else None, state.get("current_week_plan")]
    for plan in plans:
        for week in (plan or {}).get("weeks") or []:
            for day in week.get("days") or []:
                if day.get("date") != target_date:
                    continue
                for s in day.get("sessions") or []:
                    if s.get("session_id") == target_sid:
                        _collect(s.get("exercises"))
                        _collect(s.get("exercise_instances"))
                        # Planned (macrocycle) sessions keep them under resolved.
                        _collect(((s.get("resolved") or {}).get("resolved_session") or {}).get("exercise_instances"))
    if str(target_sid).startswith("custom_"):
        cs_id = str(target_sid)[len("custom_"):]
        for cs in state.get("custom_sessions") or []:
            if isinstance(cs, dict) and cs.get("id") == cs_id:
                _collect(cs.get("exercises"))

    for item in items:
        eid = item.get("exercise_id")
        if eid in reps_by_id and item.get("reps") is None and item.get("prescribed_reps") is None:
            item["prescribed_reps"] = reps_by_id[eid]
        if eid in sets_by_id and item.get("prescribed_sets") is None:
            item["prescribed_sets"] = sets_by_id[eid]
        if eid in work_by_id and item.get("prescribed_work_seconds") is None and item.get("work_seconds") is None:
            item["prescribed_work_seconds"] = work_by_id[eid]


def session_exercise_ids(state: dict, target_date, target_sid, frozen: Optional[dict] = None) -> set:
    """B425 (INBOX-2026-11-09): the exercise ids session *target_sid* has on
    *target_date* in the plan as it is NOW — the union of every copy the
    server holds: the resolution GET served before this request's "done"
    (*frozen*, B413 D2), the stored ``resolved`` (a session edited by the
    coach or the athlete, or already done), the flat ``exercises`` of a
    custom / quick-added slot and, only when none of those exists, the
    custom session's definition. Never what was logged (``actual_exercises``):
    a re-sent log must not whitelist itself.

    Empty = nothing known about the session (an archived week, a pending
    engine session whose freeze failed): the caller checks nothing then."""
    ids: set = set()
    if not target_date or not target_sid:
        return ids

    def _take(exercises) -> None:
        for ex in exercises or []:
            if isinstance(ex, dict):
                eid = str(ex.get("exercise_id") or "").strip()
                if eid:
                    ids.add(eid)

    for key, res in (frozen or {}).items():
        if isinstance(key, tuple) and len(key) == 3 and key[0] == target_date and key[2] == target_sid \
                and isinstance(res, dict):
            _take((res.get("resolved_session") or {}).get("exercise_instances"))
    monday = _monday_for_date(target_date)
    for plan in ((state.get("week_plans") or {}).get(monday) if monday else None, state.get("current_week_plan")):
        for week in (plan or {}).get("weeks") or []:
            for day in week.get("days") or []:
                if day.get("date") != target_date:
                    continue
                for s in day.get("sessions") or []:
                    if not isinstance(s, dict) or s.get("session_id") != target_sid:
                        continue
                    _take(s.get("exercises"))
                    _take(s.get("exercise_instances"))
                    _take(((s.get("resolved") or {}).get("resolved_session") or {}).get("exercise_instances"))
    if not ids and str(target_sid).startswith("custom_"):
        cs_id = str(target_sid)[len("custom_"):]
        for cs in state.get("custom_sessions") or []:
            if isinstance(cs, dict) and cs.get("id") == cs_id:
                _take(cs.get("exercises"))
    return ids


def stale_feedback_ids(log_entry: dict, session_ids: set) -> list:
    """B425: the logged exercise ids the session no longer has (first-seen
    order, no duplicates). Nothing when the session is unknown."""
    if not session_ids:
        return []
    out: list = []
    for item in (log_entry.get("actual") or {}).get("exercise_feedback_v1") or []:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("exercise_id") or "").strip()
        if eid and eid not in session_ids and eid not in out:
            out.append(eid)
    return out


def without_exercises(log_entry: dict, exercise_ids) -> dict:
    """B425: *log_entry* for the progression, without the items of
    *exercise_ids*. A shallow copy: the items left are the same objects (what
    progression writes on them still reaches the feedback log); *log_entry*
    itself is not changed."""
    drop = set(exercise_ids)
    actual = dict(log_entry.get("actual") or {})
    actual["exercise_feedback_v1"] = [
        i for i in actual.get("exercise_feedback_v1") or []
        if not (isinstance(i, dict) and str(i.get("exercise_id") or "").strip() in drop)
    ]
    out = dict(log_entry)
    out["actual"] = actual
    return out


def _limit_summary_for(state: dict, target_date, target_sid) -> list:
    """A296: the limit-log entries this feedback wrote, for the response."""
    if not target_date or not target_sid:
        return []
    out = []
    for e in entries_for_session(state, target_date, target_sid):
        if not e.get("problems") and not e.get("rp_proposal"):
            continue
        row = {
            "exercise_id": e.get("exercise_id"),
            "surface": e.get("surface"),
            "target_grade": e.get("target_grade"),
            "next_target_grade": e.get("next_target_grade"),
            "step": e.get("step"),
            "step_reason": e.get("step_reason"),
            "hard_attempts": e.get("hard_attempts"),
            "qualifies": e.get("qualifies"),
        }
        if e.get("warning"):
            row["warning"] = e["warning"]
        if e.get("rp_proposal"):
            row["rp_proposal"] = e["rp_proposal"]
        out.append(row)
    return out


def _without_revision(plan: dict) -> dict:
    out = deepcopy(plan)
    out.pop(REVISION_KEY, None)
    return out


def _week_objects(state: dict, key: str) -> list:
    """Every stored object of week *key* (the cache entry and, when it is that
    week, the legacy current_week_plan — often the same dict)."""
    objs: list = []
    for p in ((state.get("week_plans") or {}).get(key), state.get("current_week_plan")):
        if isinstance(p, dict) and p.get("start_date") == key and all(p is not o for o in objs):
            objs.append(p)
    return objs


def _snapshot_weeks(state: dict, target_date) -> dict:
    """B371 review: the weeks this request may write, as loaded —
    ``{week_start: (revision, content without revision)}``. Only a week whose
    content changed is saved with a new revision (an idempotent mark_done, a
    feedback outside the plan or a mark_done that landed on another week must
    not bump a week nobody changed: a client holding it would get a 409)."""
    keys = []
    cwp = state.get("current_week_plan")
    if isinstance(cwp, dict) and cwp.get("start_date"):
        keys.append(cwp["start_date"])
    monday = _monday_for_date(target_date) if target_date else None
    if monday and monday not in keys:
        keys.append(monday)
    snap: dict = {}
    for k in keys:
        objs = _week_objects(state, k)
        if objs:
            snap[k] = (revision_of(objs[0]), _without_revision(objs[0]))
    return snap


SESSION_NOT_IN_PLAN = "session_not_in_plan"
SESSION_NOT_IN_PLAN_MESSAGE = "This session is no longer in your plan for that day — nothing was saved."


def _plan_day(plan, target_date) -> Optional[dict]:
    """Day *target_date* of *plan* — searched like apply_events does
    (``_find_day``: every week of the plan) — or None when *plan* does not
    cover it."""
    if not isinstance(plan, dict) or not target_date:
        return None
    try:
        return _find_day(plan, target_date)
    except ValueError:
        return None


def _done_in(plan, target_date, target_sid) -> bool:
    """True when *plan* holds session *target_sid* already done on *target_date*."""
    for _w in (plan or {}).get("weeks") or []:
        for _d in _w.get("days") or []:
            if _d.get("date") != target_date:
                continue
            for _s in _d.get("sessions") or []:
                if _s.get("session_id") == target_sid and _s.get("status") == "done":
                    return True
    return False


def _not_in_plan_detail(day: dict, target_date, target_sid) -> dict:
    """Body of the 409: the day as the server sees it. Never a
    ``current_revision`` — the client would read it as a stale plan (B371)."""
    return {
        "code": SESSION_NOT_IN_PLAN,
        "message": SESSION_NOT_IN_PLAN_MESSAGE,
        "date": target_date,
        "session_id": target_sid,
        "day_sessions": [
            {"session_id": s.get("session_id"), "slot": s.get("slot"),
             "status": s.get("status"), "name": s.get("name")}
            for s in day.get("sessions") or [] if isinstance(s, dict)
        ],
    }


def session_not_in_plan(state: dict, target_date, target_sid) -> Optional[dict]:
    """B414 (INBOX-2026-11-04-ORPHAN, step 27): the 409 detail when the day of
    *target_date* is in a stored plan and *target_sid* is not on it, else None.

    The plan read is the one the inline mark_done below writes:
    ``current_week_plan`` when it covers the date, else ``week_plans[monday]``
    (the B216 rollover) — and the session is found with the same
    ``_session_matches`` apply_events uses, so the check and the mark_done
    never disagree (a pass here that apply_events then refused would write the
    orphan anyway). Unchanged, answered as before: no stored plan covering the
    date (an archived week), a session already done in either copy (the
    /today flow marked it through /events first). A skip stub standing for
    *target_sid* (``skipped_session_id``) is not the session: a skipped
    session is not in the plan."""
    if not target_date or not target_sid:
        return None
    cwp = state.get("current_week_plan")
    monday = _monday_for_date(target_date)
    alt = (state.get("week_plans") or {}).get(monday) if monday else None
    if _done_in(cwp, target_date, target_sid) or _done_in(alt, target_date, target_sid):
        return None
    day = _plan_day(cwp, target_date)
    if day is None:
        day = _plan_day(alt, target_date)
    if day is None:
        return None
    for s in day.get("sessions") or []:
        if not isinstance(s, dict):
            continue
        if s.get("status") == "skipped" and s.get("skipped_session_id") == target_sid:
            continue
        if _session_matches(s, session_ref=target_sid, slot=None):
            return None
    return _not_in_plan_detail(day, target_date, target_sid)


def _raise_not_in_plan(plan, target_date, target_sid) -> None:
    """The 409 when apply_events refuses the inline mark_done (backstop of
    :func:`session_not_in_plan` — nothing is written yet at that point)."""
    day = _plan_day(plan, target_date) or {"sessions": []}
    raise HTTPException(status_code=409, detail=_not_in_plan_detail(day, target_date, target_sid))


@router.post("", dependencies=[Depends(require_active_subscription)])
@limiter.limit("30/minute")
@serialized_by_user
def post_feedback(request: Request, req: FeedbackRequest, user_id: Optional[str] = Depends(get_user_id)):
    """Apply session feedback atomically: mark_done + progression + closed-loop + persist."""
    state = load_state(user_id)

    target_date = req.log_entry.get("date")
    target_sid = req.log_entry.get("session_id")
    # A325: a wall clock that ran for hours past any session (player left
    # open) is not a measure — the feedback is saved without a duration.
    if req.log_entry.get("session_duration_seconds") is not None \
            and plausible_duration(req.log_entry.get("session_duration_seconds")) is None:
        logger.warning("A325 implausible session_duration_seconds dropped: %r (date=%r sid=%r)",
                       req.log_entry.get("session_duration_seconds"), target_date, target_sid)
        req.log_entry.pop("session_duration_seconds", None)
    _week_snap = _snapshot_weeks(state, target_date)
    # B414 (ORPHAN, step 27): a session no longer on that day of the plan
    # (removed or replaced since the phone loaded it) is refused before any
    # write — no completion-log row, feedback_log entry, working_loads move,
    # plan save or revision bump. The player asks the athlete what to do.
    _orphan = session_not_in_plan(state, target_date, target_sid)
    if _orphan is not None:
        logger.warning("B414 orphan feedback refused (409): date=%r sid=%r", target_date, target_sid)
        raise HTTPException(status_code=409, detail=_orphan)
    # B413 (D1): the archived weeks the ladders read — the frozen custom
    # prescription, the feedback base and the response view all step from the
    # same history. A failed read answers 503 before anything is written.
    _ladder = _ladder_archive.load(
        state, user_id,
        [target_date] + _ladder_archive.plan_dates(state.get("current_week_plan")),
        write=True,
    )

    # 1. A194: Apply mark_done inline to current_week_plan (idempotent — safe if
    # frontend already called applyEvents separately, e.g. from /today).
    availability = state.get("availability")
    planning_prefs = state.get("planning_prefs")
    gyms = (state.get("equipment") or {}).get("gyms")
    week_plan = state.get("current_week_plan")
    # B413 (D2): the prescription GET served for the engine session this
    # request marks done — computed on the plan before the "done" and the
    # state before the feedback, written only at step 7b, after the closed loop
    # (every input of the closed loop stays what it was without the freeze).
    _frozen: dict = {}
    _frozen_week: Optional[str] = None

    def _already_done(plan) -> bool:
        # B371 review: the inline mark_done is skipped when the session is
        # already done (the /today flow marks it through /events first) —
        # apply_events would still log an adaptation and move the revision of
        # a week nobody changed.
        return _done_in(plan, target_date, target_sid)

    if week_plan and target_date and target_sid and (
        _already_done(week_plan)
        or _already_done((state.get("week_plans") or {}).get(_monday_for_date(target_date) or ""))
    ):
        pass
    elif week_plan and target_date and target_sid:
        try:
            _before_mark = week_plan
            week_plan = apply_events(
                week_plan,
                [{
                    "event_type": "mark_done",
                    "date": target_date,
                    "session_ref": target_sid,
                }],
                availability=availability,
                planning_prefs=planning_prefs,
                gyms=gyms,
                # B367 inputs; A301: accepted, they no longer change the plan.
                prev_days=_prev_week_days(state, week_plan.get("start_date")),
                today=_event_floor(target_date),
            )
            # B371 review: a custom played here keeps the prescription of the
            # read-time view (the athlete saw it, GET never re-derives it).
            freeze_played_customs(week_plan, _before_mark, state, _ladder.weeks)
            _frozen = compute_played_resolved(week_plan, _before_mark, state,
                                              user_id=user_id, archived_weeks=_ladder.weeks)
            _frozen_week = week_plan.get("start_date")
            state["current_week_plan"] = week_plan
            # Sync to per-week cache so subsequent operations in this request
            # mutate the same object (B136b).
            start_key = week_plan.get("start_date", "")
            if start_key:
                state.setdefault("week_plans", {})[start_key] = week_plan
        except SessionNotInPlan as e:
            # B414 (ORPHAN): the day is in the plan but the session is not
            # (removed / replaced since the client loaded it). Never the B216
            # rollover case: no retry on another week. session_not_in_plan
            # above already refused it; this is the backstop — the same 409,
            # and still nothing written.
            logger.warning("B414 orphan feedback (backstop): %s", e)
            _raise_not_in_plan(week_plan, target_date, target_sid)
        except ValueError as e:
            # B216 Defect B: _find_day raises ValueError when target_date is
            # outside the plan window — typically when current_week_plan is
            # stale at the Monday rollover and the correct plan lives in
            # week_plans[target_monday]. Retry against the date-indexed cache
            # before giving up so mark_done isn't silently dropped.
            target_monday = _monday_for_date(target_date)
            alt_plan = (state.get("week_plans") or {}).get(target_monday) if target_monday else None
            if alt_plan:
                try:
                    _before_alt = alt_plan
                    alt_plan = apply_events(
                        alt_plan,
                        [{
                            "event_type": "mark_done",
                            "date": target_date,
                            "session_ref": target_sid,
                        }],
                        availability=availability,
                        planning_prefs=planning_prefs,
                        gyms=gyms,
                        prev_days=_prev_week_days(state, alt_plan.get("start_date")),  # B367
                        today=_event_floor(target_date),  # B367
                    )
                    freeze_played_customs(alt_plan, _before_alt, state, _ladder.weeks)
                    _frozen = compute_played_resolved(alt_plan, _before_alt, state,
                                                      user_id=user_id, archived_weeks=_ladder.weeks)
                    _frozen_week = alt_plan.get("start_date")
                    state.setdefault("week_plans", {})[target_monday] = alt_plan
                    # If target_monday is the current macrocycle week, also
                    # refresh legacy current_week_plan so downstream readers
                    # (progression, adaptive_replan, persist) use it.
                    if _is_current_macrocycle_monday(state, target_monday):
                        state["current_week_plan"] = alt_plan
                        week_plan = alt_plan
                    logger.info(
                        "B216: mark_done landed in week_plans[%s] (current_week_plan was stale)",
                        target_monday,
                    )
                except SessionNotInPlan as e2:
                    logger.warning(
                        "B414 orphan feedback (backstop): session not in week_plans[%s]: %s",
                        target_monday, e2,
                    )
                    _raise_not_in_plan(alt_plan, target_date, target_sid)
                except ValueError as e2:
                    logger.warning(
                        "B216: mark_done skipped — date not in primary or alt plan: %s (date=%r, sid=%r)",
                        e2, target_date, target_sid,
                    )
            else:
                logger.warning(
                    "A194 mark_done inline skipped: %s (date=%r, sid=%r)",
                    e, target_date, target_sid,
                )
    elif not week_plan:
        logger.warning("post_feedback: no current_week_plan, skipping inline mark_done")
    elif not (target_date and target_sid):
        logger.warning(
            "post_feedback: log_entry missing date/session_id, skipping inline mark_done",
        )

    # 1b. A194: Append to session_completion_log with dedup guard (R3).
    # Skip if an entry with the same date+session_id+status already exists —
    # prevents duplicates when /today handleMarkDone also fired applyEvents.
    if target_date and target_sid:
        completion_log = state.setdefault("session_completion_log", [])
        already_logged = any(
            e.get("date") == target_date
            and e.get("session_id") == target_sid
            and e.get("status") == "done"
            for e in completion_log
        )
        if not already_logged:
            completion_log.append({
                "date": target_date,
                "session_id": target_sid,
                "status": "done",
                "completed_at": datetime.now(timezone.utc).isoformat(),
            })

    # A213: detect body-part sessions so they bypass macrocycle closed-loop.
    # apply_feedback still runs (it only updates working_loads.entries[] for
    # non-test exercises, which is exactly what we want). apply_day_result
    # (stimulus_recency / fatigue_proxy) is skipped — body-part sessions are
    # ad-hoc strength work outside the phase plan.
    _is_body_part_session = False
    if req.resolved_day:
        for _s in req.resolved_day.get("sessions", []):
            if _s.get("session_id") == target_sid and _s.get("build_kind") == "body_parts":
                _is_body_part_session = True
                break

    # A240: adhoc/custom sessions are off-plan support work. They DO write
    # working_loads (apply_feedback below runs unconditionally) but must NEVER
    # feed the macrocycle closed-loop (stimulus_recency / fatigue_proxy). The
    # custom player omits resolved_day, so the resolved_day gate at step 3
    # already skips the closed-loop; this explicit guard enforces the boundary
    # server-side even if a future caller passes resolved_day for a custom
    # session. Mirrors the _is_body_part_session pattern (A213).
    _is_custom_session = str(target_sid or "").startswith("custom_")
    if not _is_custom_session and req.resolved_day:
        for _s in req.resolved_day.get("sessions", []):
            if _s.get("session_id") == target_sid and _s.get("is_custom"):
                _is_custom_session = True
                break

    # B363: tell progression how many reps each set was prescribed — the
    # clients do not send them, and the weighted pull-up max is re-based from
    # (load, reps). Only fills items that carry no reps of their own.
    _attach_prescribed_reps(req.log_entry, state, target_date, target_sid)
    # A298: where each ladder item's dose came from (engine bw_ladder / custom
    # 'ladder' row / 'fixed') — a 'fixed' row with another dose never moves
    # the bodyweight progression.
    from backend.engine import bw_progression as _bwp
    _bwp.attach_feedback_context(req.log_entry, state, target_date, target_sid)
    # A295: the measured-feedback fields are cleaned by hand (the router does
    # not validate the schema): an out-of-range value is dropped with a
    # warning and the request still succeeds, so an outbox retry never sticks.
    for _w in sanitize_log_entry(req.log_entry):
        logger.warning("post_feedback A295 sanitize (date=%r, sid=%r): %s", target_date, target_sid, _w)

    # B425 (INBOX-2026-11-09): an exercise logged on a session whose plan no
    # longer has it (changed while the player was open — 09/11 dumbbell bench
    # swapped for the barbell, its 70 kg saved as kg per dumbbell) is kept in
    # the history as done, but never moves a working load. Checked against the
    # plan as it is now, before any load is written (D172-04 only warned, after).
    _stale_ids = stale_feedback_ids(
        req.log_entry, session_exercise_ids(state, target_date, target_sid, _frozen),
    )
    _progression_entry = req.log_entry
    if _stale_ids:
        logger.warning("B425 feedback: %r not in session %r on %r — no working load moved from them",
                       _stale_ids, target_sid, target_date)
        _progression_entry = without_exercises(req.log_entry, _stale_ids)

    # 2. Apply progression feedback (updates working loads)
    try:
        state = apply_feedback(_progression_entry, state, archived_weeks=_ladder.weeks)
    except Exception as e:
        logger.error("Feedback application failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Feedback application failed. Please try again.")

    # 3. Apply closed-loop state update (stimulus recency, fatigue proxy)
    if req.resolved_day and not _is_body_part_session and not _is_custom_session:
        try:
            state = apply_day_result_to_user_state(
                state,
                resolved_day=req.resolved_day,
                status=req.status,
            )
        except Exception as e:
            logger.error("Closed-loop update failed: %s", e, exc_info=True)
            raise HTTPException(status_code=500, detail="Closed-loop update failed. Please try again.")

    # 4. Append to feedback log (B25)
    exercises_by_id = load_exercises_by_id()
    append_feedback_log(state, req.log_entry, req.resolved_day, exercises_by_id)

    # B156: sanitize exercise-level notes (max 500 chars)
    _fb_items = (req.log_entry.get("actual") or {}).get("exercise_feedback_v1") or []
    for _item in _fb_items:
        _notes = _item.get("notes")
        if _notes is not None:
            _item["notes"] = str(_notes)[:500] if _notes else None

    # 4b. A139 / B217 / A240: Persist raw actual exercise data + the measured
    # session_duration_seconds onto the session slot. Applied to every plan
    # object that could hold the session: the legacy current_week_plan, its
    # week_plans cache entry (B136b, so GET /api/week/0 sees it), AND
    # week_plans[monday(target_date)] — the last covers A240 custom sessions
    # that live in a *future* week, where current_week_plan does not contain
    # them (the B216 mark_done retry already relies on the same cache).
    #
    # Persisting duration here also lets the POST response carry it directly, so
    # the frontend cache after setQueryData isn't forced back onto the hardcoded
    # slot-table (lunch:35/morning:60/evening:90) until the next GET /api/week.
    _dur_new = req.log_entry.get("session_duration_seconds")
    if (_fb_items or _dur_new is not None) and target_date and target_sid:

        _fatigue_map = fatigue_map_by_id(exercises_by_id)

        def _apply_actual_and_dur(plan: dict) -> None:
            for _week_block in plan.get("weeks", []):
                for _day_entry in _week_block.get("days", []):
                    if _day_entry.get("date") != target_date:
                        continue
                    for _sess in _day_entry.get("sessions", []):
                        if _sess.get("session_id") != target_sid:
                            continue
                        if _fb_items:
                            _sess["actual_exercises"] = _fb_items
                            # B312: the load the user actually earned. Skipped
                            # exercises (completed: false, sent by the guided
                            # player) no longer credit their fatigue_cost, so the
                            # weekly report and the heatmap stop showing a full
                            # load for a half-done session. None → no usable
                            # signal, leave the prescribed score alone.
                            # B414 (B312-LOAD-ACTUAL-VS-FROZEN): an engine
                            # session marked done by THIS request is scored
                            # against the prescription GET showed (frozen at
                            # step 1, written at 7b) — a pending engine
                            # session is stored without ``resolved``, so the
                            # stored copy left the guided player's sessions
                            # with no actual load at all. Already done (the
                            # /today flow), custom or body-part: the stored
                            # ``resolved`` as before.
                            _frozen_res = _frozen.get((target_date, _sess.get("slot"), target_sid))
                            _res_src = (
                                _frozen_res if isinstance(_frozen_res, dict)
                                else (_sess.get("resolved") or {})
                            )
                            _actual_load = compute_actual_load_score(
                                _fb_items,
                                (_res_src.get("resolved_session") or {}).get("exercise_instances"),
                                _fatigue_map,
                            )
                            if _actual_load is not None:
                                _sess["session_load_actual"] = _actual_load
                        if _dur_new is not None:
                            # B197-style guard: never regress a measured duration.
                            _prev = _sess.get("session_duration_seconds")
                            _sess["session_duration_seconds"] = keep_longest(_prev, _dur_new)
                        return

        _plans_cache = state.get("week_plans") or {}
        _candidate_plans: list = []
        _seen_plan_ids: set = set()

        def _add_candidate(_p) -> None:
            if isinstance(_p, dict) and _p.get("weeks") and id(_p) not in _seen_plan_ids:
                _seen_plan_ids.add(id(_p))
                _candidate_plans.append(_p)

        _cwp = state.get("current_week_plan") or {}
        _add_candidate(_cwp)
        _cwp_start = _cwp.get("start_date", "")
        if _cwp_start:
            _add_candidate(_plans_cache.get(_cwp_start))
        _target_monday = _monday_for_date(target_date)
        if _target_monday:
            _add_candidate(_plans_cache.get(_target_monday))

        for _p in _candidate_plans:
            _apply_actual_and_dur(_p)

    # 4c. D172-04 → B425: the stale exercises found above, before the
    # progression (the old check ran here, after it, on current_week_plan only).
    stale_exercise_warning: Optional[str] = (
        f"Exercise IDs not found in current session plan: {sorted(_stale_ids)}" if _stale_ids else None
    )

    # 5. Adaptive replanning (B25) — B369: a SUGGESTION only. The plan is
    # never changed after a very_hard / fail ("non facciamo cose automatiche",
    # Daniele 2026-10-05): the response names the session a coach would
    # lighten, and lightening it is the athlete's call (a custom session).
    adaptive_suggestion = None
    plan = state.get("current_week_plan")
    if plan and plan.get("weeks"):
        current_date = target_date or date_type.today().isoformat()
        feedback_history = state.get("feedback_log", [])
        # B367: days before today are past (server clock: /feedback carries no
        # client today; UTC is never ahead of Europe).
        result = check_adaptive_replan(plan, feedback_history, current_date,
                                       today=resolve_today(None),
                                       include_protected=True)
        adaptive_suggestion = build_adaptive_suggestion(result, plan)

    # 6. Limitation severity suggestions (B38)
    limitation_suggestions = []
    limitation_map = normalize_limitations(state)
    if limitation_map:
        exercise_feedback = (req.log_entry.get("actual") or {}).get("exercise_feedback_v1") or []
        _contract = log_contract(req.log_entry)
        for item in exercise_feedback:
            label = feedback_rating(item, _contract)
            if label not in ("hard", "very_hard"):
                continue
            ex_id = str(item.get("exercise_id") or "").strip()
            ex_data = exercises_by_id.get(ex_id, {})
            lim = _check_exercise_limitation(ex_data, limitation_map)
            if lim and lim["severity"] == "monitor":
                limitation_suggestions.append({
                    "exercise_id": ex_id,
                    "zone": lim["zone"],
                    "current_severity": "monitor",
                    "suggested_severity": "active",
                    "reason": f"{label} feedback on exercise with {lim['zone']} contraindication",
                })
    # A295: pain 3/3 → suggest the limitation even when none is set yet.
    _pain_suggestion = limitation_suggestion_for_pain(req.log_entry, limitation_map or {})
    if _pain_suggestion is not None:
        limitation_suggestions.append(_pain_suggestion)

    # 7. Attach feedback to session completion log (B117)
    if target_date and target_sid:
        for entry in reversed(state.get("session_completion_log", [])):
            if entry.get("date") == target_date and entry.get("session_id") == target_sid:
                # A295: the session difficulty comes only from what was
                # rated, and only with ≥ 50 % fatigue-cost coverage — the same
                # value the feedback log gets. A resubmit without a rating
                # never erases a rated one.
                fb_items = (req.log_entry.get("actual") or {}).get("exercise_feedback_v1") or []
                _difficulty = derive_session_difficulty(req.log_entry, exercises_by_id)
                if _difficulty is not None:
                    entry["difficulty"] = _difficulty
                _pain = sanitize_pain(req.log_entry.get("pain"))
                if _pain is not None:
                    entry["pain"] = _pain
                entry["exercise_count"] = len(fb_items)
                # Garmin/health-vault export (2026-08): persist the REAL wall-clock
                # start the guided player already measures. Until now the client
                # computed `now - startedAt` and sent only the delta
                # (session_duration_seconds), throwing the start timestamp away —
                # so the completion log had a real finish (`completed_at`) but no
                # real start. Only guided/timed players send `started_at`; a quick
                # "mark done" has no real start and the field stays absent rather
                # than being faked. `completed_at` (set at append) is the real
                # finish, mirrored here as `finished_at` when we have a real start
                # so the export reads one coherent (start, finish) pair.
                _started_at = req.log_entry.get("started_at")
                if _started_at and not entry.get("started_at"):
                    entry["started_at"] = str(_started_at)
                    if entry.get("completed_at") and not entry.get("finished_at"):
                        entry["finished_at"] = entry["completed_at"]
                duration = req.log_entry.get("session_duration_seconds")
                if duration is not None:
                    # B197 Bug 1: on resubmit, keep the longest duration seen.
                    # Frontend re-runs (e.g. after a /today render race) reset
                    # `startedAt` and submit tiny durations (~30s); without max()
                    # they clobber the real training duration.
                    prev = entry.get("session_duration_seconds")
                    entry["session_duration_seconds"] = keep_longest(prev, duration)
                break

    # 7b. B413 (D2): the engine session marked done above keeps the
    # prescription it was shown (computed before the feedback moved anything).
    # Without it B375 would cache, on the next GET, a resolution derived from
    # the state this feedback just changed (03/11: the dynamic Copenhagen
    # stored in place of the Copenhagen plank that was played).
    # apply_feedback returned a copy of the state: the week is looked up again.
    if _frozen and _frozen_week:
        for _p in _week_objects(state, _frozen_week):
            write_played_resolved(_p, _frozen)

    # 8. A194: Persist via persist_week_plan when we have a current plan —
    # this handles both state["current_week_plan"] and week_plans[start_key]
    # plus save_state in one call. Otherwise, just save_state directly.
    #
    # B371 review: only the weeks whose content this request changed are saved
    # through persist_week_plan, each exactly one revision above the loaded one
    # (apply_events bumps by itself; that in-memory bump is undone first so the
    # stamp is +1, not +2). An unchanged week keeps its revision.
    final_plan = state.get("current_week_plan")
    _persisted = False
    for _key, (_rev0, _content0) in _week_snap.items():
        _objs = _week_objects(state, _key)
        if not _objs:
            continue
        for _o in _objs:
            _o[REVISION_KEY] = _rev0
        if _without_revision(_objs[0]) == _content0:
            continue
        persist_week_plan(_objs[0], state, user_id)
        _persisted = True
    if not _persisted:
        save_state(state, user_id)
    final_plan = state.get("current_week_plan")

    response: dict = {"status": "ok"}
    if final_plan:
        # Same read-time view GET serves (the stored plan stays raw).
        response["week_plan"] = read_view(final_plan, state, _ladder.weeks, user_id=user_id)
    # A296: what the limit log made of this session (target step, the
    # hard-attempts warning, a send above the boulder RP to confirm).
    _limit_summary = _limit_summary_for(state, target_date, target_sid)
    if _limit_summary:
        response["limit_summary"] = _limit_summary
    if limitation_suggestions:
        response["limitation_suggestions"] = limitation_suggestions
    # A298: one line per ladder moved by this session ("Next time: 3x25 s").
    _bw_lines = _bwp.session_outcomes(state, f"{target_date}|{str(req.log_entry.get('session_id') or '')}")
    if _bw_lines:
        response["bw_ladder_updates"] = _bw_lines
    if stale_exercise_warning:
        response["warning"] = stale_exercise_warning
        # B425: the client says which loads were not updated, by name.
        response["stale_exercises"] = [
            {"exercise_id": eid, "name": (exercises_by_id.get(eid) or {}).get("name") or eid.replace("_", " ")}
            for eid in _stale_ids
        ]
    if adaptive_suggestion:
        response["adaptive_suggestion"] = adaptive_suggestion
    return response

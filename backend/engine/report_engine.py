"""Report engine — generates weekly and monthly training reports."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from backend.engine.session_duration import plausible_duration
from backend.engine import storage
from backend.engine.closed_loop_v1 import STIMULUS_CATEGORIES, _session_categories
from backend.engine.other_activity_v1 import normalize_other_activities, other_activity_total_load
from backend.engine.limit_log import sends_by_surface
from backend.engine.load_score import effective_session_load
from backend.engine.load_units import load_unit_of
from backend.engine.outdoor_attempt import route_clean_non_lead, route_lead_sent
from backend.engine.outdoor_log import compute_outdoor_load_score, load_outdoor_sessions

# Difficulty label→score mapping (mirrors adaptive_replan.py)
_LABEL_TO_SCORE: Dict[str, int] = {
    "very_easy": 1,
    "easy": 2,
    "ok": 3,
    "hard": 4,
    "very_hard": 5,
}

_SCORE_THRESHOLDS = [
    (1.5, "very_easy"),
    (2.5, "easy"),
    (3.5, "ok"),
    (4.5, "hard"),
]

_WEEKDAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

# ---------------------------------------------------------------------------
# Grade comparison helper (sport + boulder)
# ---------------------------------------------------------------------------

# Sport grades (French, lowercase)
_SPORT_GRADES = [
    "5a", "5b", "5c",
    "6a", "6a+", "6b", "6b+", "6c", "6c+",
    "7a", "7a+", "7b", "7b+", "7c", "7c+",
    "8a", "8a+", "8b", "8b+", "8c", "8c+",
    "9a", "9a+",
]
# Boulder grades (Fontainebleau, uppercase)
_BOULDER_GRADES = [
    "5A", "5B", "5C",
    "6A", "6A+", "6B", "6B+", "6C", "6C+",
    "7A", "7A+", "7B", "7B+", "7C", "7C+",
    "8A", "8A+", "8B", "8B+", "8C", "8C+",
]
_GRADE_RANK = {g: i for i, g in enumerate(_SPORT_GRADES)}
_GRADE_RANK.update({g: i for i, g in enumerate(_BOULDER_GRADES)})


def _grade_rank(grade: str) -> int:
    """Return a numeric rank for a grade (sport or boulder). Unknown grades return -1."""
    return _GRADE_RANK.get(grade, -1)


def _higher_grade(a: Optional[str], b: Optional[str]) -> Optional[str]:
    """Return the harder of two grades, or whichever is not None."""
    if a is None:
        return b
    if b is None:
        return a
    return a if _grade_rank(a) >= _grade_rank(b) else b


def _score_to_label(score: float) -> str:
    for threshold, label in _SCORE_THRESHOLDS:
        if score <= threshold:
            return label
    return "very_hard"


def _load_indoor_sessions(user_id: Optional[str], since: str, until: str) -> List[Dict[str, Any]]:
    """Load indoor session log entries within a date range."""
    return storage.read_session_logs(user_id, since=since, until=until)


# ---------------------------------------------------------------------------
# Context section
# ---------------------------------------------------------------------------


def _build_context(user_state: Dict[str, Any], week_start: str) -> Dict[str, Any]:
    """Build context section from macrocycle, goal, and assessment profile."""
    ctx: Dict[str, Any] = {
        "phase_id": None,
        "phase_week": None,
        "phase_total_weeks": None,
        "macrocycle_week": None,
        "macrocycle_total_weeks": None,
        "goal": None,
        "assessment_profile": None,
    }

    mc = user_state.get("macrocycle")
    if mc and mc.get("phases"):
        mc_start_str = mc.get("start_date", "")
        try:
            mc_start = datetime.strptime(mc_start_str, "%Y-%m-%d").date()
            ws = datetime.strptime(week_start, "%Y-%m-%d").date()
            weeks_offset = (ws - mc_start).days // 7
            cumulative = 0
            for phase in mc["phases"]:
                duration = phase.get("duration_weeks", 1)
                if weeks_offset < cumulative + duration:
                    ctx["phase_id"] = phase.get("phase_id")
                    ctx["phase_week"] = weeks_offset - cumulative + 1
                    ctx["phase_total_weeks"] = duration
                    break
                cumulative += duration
            ctx["macrocycle_week"] = weeks_offset + 1
            ctx["macrocycle_total_weeks"] = mc.get("total_weeks")
        except (ValueError, TypeError):
            pass

    goal = user_state.get("goal")
    if goal and isinstance(goal, dict) and goal:
        ctx["goal"] = goal

    profile = (user_state.get("assessment") or {}).get("profile")
    if profile and isinstance(profile, dict) and profile:
        ctx["assessment_profile"] = profile

    return ctx


# ---------------------------------------------------------------------------
# Adherence section
# ---------------------------------------------------------------------------


def _find_week_plan(
    user_state: Dict[str, Any], week_start: str, user_id: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Find week plan from week_plans cache, the cold store, or current_week_plan."""
    # Try week_plans cache first
    week_plans = user_state.get("week_plans") or {}
    if week_start in week_plans:
        return week_plans[week_start]

    # A221: a past week may have been moved to the cold store — read on demand
    # so historical reports keep full adherence/load/difficulty detail.
    if user_id:
        from backend.engine import storage
        archived = storage.read_archived_week(user_id, week_start)
        if archived is not None:
            return archived

    # Fallback to current_week_plan
    cwp = user_state.get("current_week_plan")
    if cwp:
        # Check if dates match
        for week in (cwp.get("weeks") or []):
            days = week.get("days") or []
            if days and days[0].get("date", "").startswith(week_start[:10]):
                return cwp
    return cwp  # return whatever we have, even if dates don't match


def _skipped_session_id(
    session: Dict[str, Any], date: str, logged: Dict[str, List[str]]
) -> str:
    """B389: the id of what was skipped, not of the stub standing in for it.

    ``mark_skipped`` replaces the slot with a ``regeneration_easy`` recovery stub
    (status ``skipped``) that carries the skipped session in ``skipped_session_id``
    (A294) / ``skipped_original`` (B367). Reading ``session_id`` reported every
    skip as "regeneration_easy". A stub from before A294 has neither field: the
    completion log's skip rows of that day name it (consumed in order).
    """
    sid = session.get("skipped_session_id") or (session.get("skipped_original") or {}).get("session_id")
    if sid:
        return sid
    pending = logged.get(date)
    if pending:
        return pending.pop(0)
    if "fill_kind=recovery" in (session.get("explain") or []):
        return ""  # a stub whose skipped session nobody recorded: unknown, not "regeneration_easy"
    return session.get("session_id", "")


def _logged_skips(
    week_plan: Optional[Dict[str, Any]],
    week_start: str,
    completion_log: Optional[List[Dict[str, Any]]],
) -> Dict[str, List[str]]:
    """B389: skip rows of the week by date, minus the ids a stub already names
    (only legacy stubs without skipped_session_id fall back to these).

    A fresh dict per caller: ``_skipped_session_id`` consumes it in order."""
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    since = start.isoformat()
    until = (start + timedelta(days=6)).isoformat()
    named = {
        (day.get("date"), s.get("skipped_session_id") or (s.get("skipped_original") or {}).get("session_id"))
        for week in (week_plan or {}).get("weeks") or []
        for day in week.get("days") or []
        for s in day.get("sessions") or []
        if s.get("status") == "skipped"
    }
    logged: Dict[str, List[str]] = {}
    for row in completion_log or []:
        d, sid = row.get("date") or "", row.get("session_id") or ""
        if row.get("status") == "skipped" and sid and since <= d <= until and (d, sid) not in named:
            logged.setdefault(d, []).append(sid)
    return logged


def _build_adherence(
    week_plan: Optional[Dict[str, Any]],
    week_start: str,
    completion_log: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build adherence section from week plan session statuses."""
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    end = start + timedelta(days=6)
    since = start.isoformat()
    until = end.isoformat()

    planned = 0
    completed = 0
    skipped = 0
    added = 0
    skipped_sessions: List[Dict[str, str]] = []

    logged = _logged_skips(week_plan, week_start, completion_log)

    if week_plan:
        for week in week_plan.get("weeks") or []:
            for day in week.get("days") or []:
                d = day.get("date", "")
                if not (since <= d <= until):
                    continue
                for session in day.get("sessions") or []:
                    planned += 1
                    status = session.get("status", "planned")
                    if status == "done":
                        completed += 1
                    elif status == "skipped":
                        skipped += 1
                        skipped_sessions.append({
                            "date": d,
                            "session_id": _skipped_session_id(session, d, logged),
                        })
                    if session.get("tags", {}).get("added"):
                        added += 1

                # Count outdoor planned/completed per day
                if day.get("outdoor_spot_name") or day.get("outdoor_slot"):
                    planned += 1
                    outdoor_status = day.get("outdoor_session_status")
                    if outdoor_status == "done":
                        completed += 1
                    elif outdoor_status == "skipped":
                        skipped += 1
                        skipped_sessions.append({
                            "date": d,
                            "session_id": "outdoor",
                        })

    pct = round(completed / planned * 100, 1) if planned else 0.0

    return {
        "planned": planned,
        "completed": completed,
        "skipped": skipped,
        "added": added,
        "pct": pct,
        "skipped_sessions": skipped_sessions,
    }


# ---------------------------------------------------------------------------
# Load section
# ---------------------------------------------------------------------------


def week_done_load(
    week_plan: Optional[Dict[str, Any]],
    outdoor_sessions: List[Dict[str, Any]],
    free_sessions: List[Dict[str, Any]],
    week_start: str,
) -> Dict[str, Any]:
    """B422 (D289 U3) — the load actually done in a week: the ONE definition.

    The weekly report's «Total Load» (``_build_load`` → ``actual_total``) and
    the load on Today / This Week (``GET /api/week`` → ``load_done``) both read
    it. Before B422 the progress bar re-summed it in the browser as
    ``session_load_score ?? estimated_load_score`` off the slot — where the
    prescribed score never lives — with its own outdoor and free-session
    sources: Today said «Load 294» while the report said 191 for the same week.

    Parts, each restricted to the 7 days from *week_start*:

    - ``sessions``: the done sessions, by ``effective_session_load`` (B312:
      actual → prescribed on the slot or the resolved payload → estimate);
    - ``other_activities``: the days' other activities (B164 / B276);
    - ``outdoor``: ``compute_outdoor_load_score`` of each outdoor log entry —
      every crag day logged that week, planned or not;
    - ``free_sessions``: ``load_score`` of each finished free session (A138).

    ``total`` is their sum. Pure: the caller reads storage.
    """
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    since = start.isoformat()
    until = (start + timedelta(days=6)).isoformat()

    sessions_load: float = 0
    other_load: float = 0
    if week_plan:
        for week in week_plan.get("weeks") or []:
            for day in week.get("days") or []:
                if not (since <= day.get("date", "") <= until):
                    continue
                sessions_load += sum(
                    effective_session_load(s)
                    for s in (day.get("sessions") or [])
                    if isinstance(s, dict) and s.get("status") == "done"
                )
                other_load += other_activity_total_load(day)

    outdoor_load = sum(
        compute_outdoor_load_score(s)
        for s in outdoor_sessions
        if since <= str(s.get("date") or "") <= until
    )
    free_load = sum(
        fs.get("load_score") or 0
        for fs in free_sessions
        if fs.get("finished_at") and since <= fs.get("date", "") <= until
    )
    return {
        "total": sessions_load + other_load + outdoor_load + free_load,
        "sessions": sessions_load,
        "other_activities": other_load,
        "outdoor": outdoor_load,
        "free_sessions": free_load,
    }


def _build_load(
    week_plan: Optional[Dict[str, Any]],
    indoor_sessions: List[Dict[str, Any]],
    outdoor_sessions: List[Dict[str, Any]],
    free_sessions: List[Dict[str, Any]],
    week_start: str,
) -> Dict[str, Any]:
    """Build load section from planned/actual load scores and durations."""
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    end = start + timedelta(days=6)
    since = start.isoformat()
    until = end.isoformat()

    hard_days = 0
    recovery_days = 0

    # B164: planned_load is the frozen periodization target from weekly_load_summary
    summary = (week_plan or {}).get("weekly_load_summary") or {}
    planned_total = (
        summary.get("planned_load")
        or summary.get("total_load")  # backward compat for pre-B164 plans
        or 0
    )

    if week_plan:
        for week in week_plan.get("weeks") or []:
            for day in week.get("days") or []:
                d = day.get("date", "")
                if not (since <= d <= until):
                    continue
                sessions = day.get("sessions") or []
                has_hard = any(s.get("tags", {}).get("hard") for s in sessions)
                if has_hard:
                    hard_days += 1
                elif not sessions:
                    recovery_days += 1

    # B422: done sessions (B312 cascade) + other activities + outdoor + free
    # sessions — the same function GET /api/week serves as `load_done`.
    done = week_done_load(week_plan, outdoor_sessions, free_sessions, week_start)
    actual_total = done["total"]
    outdoor_load = done["outdoor"]
    free_session_load = done["free_sessions"]

    # Fallback: if no planned_load in summary, sum estimated_load_score (pre-B164)
    if not planned_total:
        if week_plan:
            for week in week_plan.get("weeks") or []:
                for day in week.get("days") or []:
                    d = day.get("date", "")
                    if not (since <= d <= until):
                        continue
                    planned_total += sum(
                        s.get("estimated_load_score", 0)
                        for s in (day.get("sessions") or [])
                    )

    load_ratio = round(actual_total / planned_total, 2) if planned_total else 0.0

    # Duration: prefer session_completion_log (has timer/user-reported data),
    # fall back to indoor JSONL duration_minutes
    indoor_minutes = sum(s.get("duration_minutes", 0) for s in indoor_sessions)
    outdoor_minutes = sum(s.get("duration_minutes", 0) for s in outdoor_sessions)

    return {
        "planned_total": planned_total,
        "actual_total": actual_total,
        "outdoor_load": outdoor_load,
        "free_session_load": free_session_load,
        "load_ratio": load_ratio,
        "hard_days": hard_days,
        "recovery_days": recovery_days,
        "indoor_minutes": indoor_minutes,
        "outdoor_minutes": outdoor_minutes,
    }


# ---------------------------------------------------------------------------
# Difficulty section
# ---------------------------------------------------------------------------


def _build_difficulty(
    feedback_log: List[Dict[str, Any]],
    week_start: str,
) -> Dict[str, Any]:
    """Build difficulty section from feedback_log entries in the week."""
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    end = start + timedelta(days=6)
    since = start.isoformat()
    until = end.isoformat()

    distribution: Dict[str, int] = {}
    scores: List[float] = []
    hardest_session: Optional[Dict[str, str]] = None
    hardest_score = 0.0
    easiest_session: Optional[Dict[str, str]] = None
    easiest_score = 6.0
    unrated = 0

    for entry in feedback_log:
        d = entry.get("date", "")
        if not (since <= d <= until):
            continue
        label = entry.get("difficulty")
        if not label:
            # A295: a session nobody rated is counted as such, never as "ok".
            unrated += 1
            continue
        distribution[label] = distribution.get(label, 0) + 1
        score = _LABEL_TO_SCORE.get(label, 3)
        scores.append(score)
        info = {"date": d, "session_id": entry.get("session_id", ""), "difficulty": label}
        if score >= hardest_score:
            hardest_score = score
            hardest_session = info
        if score <= easiest_score:
            easiest_score = score
            easiest_session = info

    avg_label = _score_to_label(sum(scores) / len(scores)) if scores else None

    return {
        "distribution": distribution,
        "avg_label": avg_label,
        "unrated_count": unrated,
        "hardest_session": hardest_session,
        "easiest_session": easiest_session,
    }


# ---------------------------------------------------------------------------
# Stimulus balance section
# ---------------------------------------------------------------------------


def _is_off_plan_session(session_id: str, session: Optional[Dict[str, Any]] = None) -> bool:
    """Custom / generated (ad-hoc, body-part) sessions — same boundary as
    ``stimulus._is_player_session``. A240 kept them out of the stimulus
    balance; since B383 they count, categorised from their content
    (``_content_categories``) instead of from the catalog."""
    sid = str(session_id or "")
    if sid.startswith(("custom_", "generated_")):
        return True
    return bool(session and (session.get("is_custom") or session.get("build_kind") == "body_parts"))


# ---------------------------------------------------------------------------
# B383 — custom sessions and crag days in the stimulus balance
# ---------------------------------------------------------------------------
#
# Decision (Daniele, 2026-10-17): custom sessions count. Most of his training
# is custom, so the A240 exclusion made the report say "No Endurance training
# in 124 days" for an athlete who climbs routes at the crag every weekend.
# Report-only: the closed-loop writers keep ignoring custom sessions (A240).
#
# An off-plan session has no catalog primary_goal, so its categories come from
# its exercises, with the vocabulary the catalog already uses:
#   1. the A288 stimulus family (``stimulus.stimulus_of``) when there is one —
#      finger_max → finger_strength, limit_power → boulder_power +
#      finger_strength (A291 limit_projecting), power_endurance → endurance,
#      pulling_max → complementaries (A291 pulling_strength);
#   2. otherwise the exercise's catalog domains through the same goal → category
#      table A291 uses for sessions (``_EXERCISE_DOMAIN_CATEGORIES``);
#   3. warm-up / cooldown entries add nothing; conditioning (treadmill 4x4,
#      Z2 run/walk, bike) is complementaries, exactly like the catalog sessions
#      treadmill_hiit_4x4 / treadmill_zone2_cardio (primary_goal conditioning).
# A session takes its climbing categories when it has any (like a catalog
# session takes its primary goal, not one category per accessory), otherwise
# complementaries.

_FAMILY_CATEGORIES: Dict[str, Tuple[str, ...]] = {
    "finger_max": ("finger_strength",),
    "limit_power": ("boulder_power", "finger_strength"),
    "power_endurance": ("endurance",),
    "pulling_max": ("complementaries",),
}

_EXERCISE_DOMAIN_CATEGORIES: Dict[str, Tuple[str, ...]] = {
    "finger_max_strength": ("finger_strength",),
    "finger_strength_endurance": ("finger_strength",),
    "finger_aerobic_endurance": ("finger_strength", "endurance"),  # A291 finger_aerobic_base
    "contact_strength": ("boulder_power", "finger_strength"),      # A291 contact_strength
    "power": ("boulder_power", "finger_strength"),                 # limit bouldering
    "power_endurance": ("endurance",),
    "anaerobic_capacity": ("endurance",),
    "aerobic_capacity": ("endurance",),
    "climbing_routes": ("endurance",),                             # A291 route_projecting
}
# The generic ``finger_strength`` domain also tags finger warm-ups and prehab
# curls: it is a finger stimulus only on loaded work.
_FINGER_DOMAIN_CATEGORIES = frozenset({"main_strength", "test", "test_measurement"})
_NO_STIMULUS_ROLES = frozenset({"warmup", "activation", "cooldown"})
_CLIMBING_CATEGORIES = ("finger_strength", "boulder_power", "endurance")


def _exercise_catalog() -> Dict[str, Dict[str, Any]]:
    from backend.engine.adaptive_replan import load_exercises_by_id
    return load_exercises_by_id()


def exercise_stimulus_categories(exercise_id: str) -> Tuple[str, ...]:
    """B383: stimulus categories of ONE catalog exercise ('' → nothing).

    Empty for warm-up/cooldown entries and unknown ids (never guess)."""
    from backend.engine.stimulus import stimulus_of

    family = stimulus_of(exercise_id)
    if family:
        return _FAMILY_CATEGORIES.get(family, ("complementaries",))
    meta = _exercise_catalog().get(str(exercise_id or ""))
    if not meta:
        return ()
    category = str(meta.get("category") or "")
    roles = {str(r) for r in (meta.get("role") or [])}
    if category.startswith("warmup") or (roles and roles <= _NO_STIMULUS_ROLES):
        return ()
    if category == "conditioning":
        return ("complementaries",)
    out: set = set()
    for domain in meta.get("domain") or []:
        out.update(_EXERCISE_DOMAIN_CATEGORIES.get(str(domain), ()))
        if domain == "finger_strength" and category in _FINGER_DOMAIN_CATEGORIES:
            out.add("finger_strength")
    return tuple(sorted(out)) or ("complementaries",)


def _content_categories(exercise_ids: List[str]) -> List[str]:
    found: set = set()
    for eid in exercise_ids:
        found.update(exercise_stimulus_categories(eid))
    climbing = sorted(found & set(_CLIMBING_CATEGORIES))
    if climbing:
        return climbing
    return ["complementaries"] if found else []


def _custom_definitions(state: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    """custom session id (``cs_…``) → its exercise ids, from state.custom_sessions."""
    out: Dict[str, List[str]] = {}
    for cs in (state or {}).get("custom_sessions") or []:
        if isinstance(cs, dict) and cs.get("id"):
            out[str(cs["id"])] = [
                str(e.get("exercise_id")) for e in cs.get("exercises") or []
                if isinstance(e, dict) and e.get("exercise_id")
            ]
    return out


def _off_plan_categories(
    session_id: str,
    session: Optional[Dict[str, Any]],
    definitions: Dict[str, List[str]],
) -> List[str]:
    """B383: categories of a custom / generated session from its content.

    The plan copy wins (what was logged, with the player pre-fill rule of
    ``stimulus.counted_entries``, else what it carried); without one, the
    custom definition in ``state.custom_sessions``. No content → [] (the
    session does not count: never guess from the id or the tags)."""
    from backend.engine.stimulus import counted_entries

    ids: List[str] = []
    if session:
        entries, _origin = counted_entries(session)
        ids = [str(e.get("exercise_id")) for e in entries if e.get("exercise_id")]
    if not ids:
        sid = str(session_id or "")
        cs_id = str((session or {}).get("custom_session_id") or "") or (
            sid[len("custom_"):] if sid.startswith("custom_") else ""
        )
        ids = definitions.get(cs_id, [])
    return _content_categories(ids)


def _session_stimulus_categories(
    session_id: str,
    session: Optional[Dict[str, Any]],
    definitions: Dict[str, List[str]],
) -> List[str]:
    if _is_off_plan_session(session_id, session):
        return _off_plan_categories(session_id, session, definitions)
    return _session_categories(session or {"session_id": session_id})


# Crag days. A291/A294 vocabulary: a lead day is route climbing (A291
# route_projecting / aerobic_capacity → endurance), a boulder day is
# bouldering (boulder_power). An outdoor day is NOT a finger_strength stimulus:
# A288 (decision 2026-10-04) — "outdoor near RP counts as finger-hard day
# only", i.e. fatigue for the guards, not a max-finger exposure.
_OUTDOOR_DISCIPLINE_CATEGORY = {"lead": "endurance", "boulder": "boulder_power"}


def _outdoor_day_categories(
    state: Optional[Dict[str, Any]],
    outdoor_rows: Optional[List[Dict[str, Any]]],
    week_plan: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[str]]:
    """B383: date → categories of the crag days the athlete actually climbed.

    Sources: the outdoor log (``outdoor_logs`` rows + ``state.outdoor_log``),
    a route counting only with at least one attempt (or no attempt list at
    all: a legacy v1 entry); plus the plan days marked
    ``outdoor_session_status: done`` with no log, by the discipline of their
    pitch ladder, else the goal's. A planned / skipped crag day never counts."""
    from backend.engine.stimulus import _outdoor_entries, _route_discipline, iter_plan_days

    out: Dict[str, set] = {}
    for entry in _outdoor_entries(state or {}, outdoor_rows):
        d = str(entry.get("date") or "")[:10]
        disc_entry = str(entry.get("discipline") or "")
        for route in entry.get("routes") or []:
            if not isinstance(route, dict):
                continue
            attempts = route.get("attempts")
            if isinstance(attempts, list) and not attempts:
                continue
            cat = _OUTDOOR_DISCIPLINE_CATEGORY.get(_route_discipline(route, disc_entry))
            if cat:
                out.setdefault(d, set()).add(cat)
    goal_disc = str(((state or {}).get("goal") or {}).get("discipline") or "")
    days = list(iter_plan_days(state or {}))
    if week_plan:  # the report's week may come from the archive, not the hot state
        days += list(iter_plan_days({"week_plans": {"_report_week": week_plan}}))
    for d, day, _src in days:
        if d in out or day.get("outdoor_session_status") != "done":
            continue
        disc = str((day.get("outdoor_plan") or {}).get("discipline") or goal_disc)
        cat = _OUTDOOR_DISCIPLINE_CATEGORY.get(disc)
        if cat:
            out.setdefault(d, set()).add(cat)
    return {d: sorted(c) for d, c in out.items()}


def _plan_sessions_by_key(state: Optional[Dict[str, Any]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """(date, session_id) → the hot plan copy of an off-plan session (its
    logged exercises beat the definition, which may have been edited since)."""
    from backend.engine.stimulus import iter_plan_sessions

    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for d, session, _src in iter_plan_sessions(state or {}):
        sid = str(session.get("session_id") or "")
        if _is_off_plan_session(sid, session):
            out.setdefault((d, sid), session)
    return out


def _derived_last_done(
    completion_log: List[Dict[str, Any]],
    before: str,
    *,
    state: Optional[Dict[str, Any]] = None,
    outdoor_rows: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, str]:
    """B377: last done date per stimulus category, derived at read time.

    Source: ``session_completion_log`` rows with status ``done`` dated strictly
    before ``before`` (YYYY-MM-DD), categorised from the catalog (A291,
    ``_session_categories``); rows without a session_id are ignored. Pure: a
    double mark_done only adds a duplicate row (same max date), an undo
    (mark_planned) removes the row and the category falls back to the previous
    date. The stored ``stimulus_recency`` counters are legacy and no longer
    read here.

    B383: custom / generated rows count, categorised from their content
    (``_off_plan_categories``, needs ``state``); crag days the athlete climbed
    count too (``_outdoor_day_categories``).
    """
    definitions = _custom_definitions(state)
    plan_copies = _plan_sessions_by_key(state)
    last: Dict[str, str] = {}

    def _bump(cat: str, d: str) -> None:
        if d > last.get(cat, ""):
            last[cat] = d

    for row in completion_log or []:
        if not isinstance(row, dict) or row.get("status") != "done":
            continue
        d = str(row.get("date") or "")[:10]
        sid = str(row.get("session_id") or "")
        if not d or d >= before or not sid:
            continue
        try:
            datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            continue
        if _is_off_plan_session(sid):
            cats = _off_plan_categories(sid, plan_copies.get((d, sid)), definitions)
        else:
            cats = _session_categories({"session_id": sid})
        for cat in cats:
            _bump(cat, d)
    for d, cats in _outdoor_day_categories(state, outdoor_rows).items():
        if d < before:
            for cat in cats:
                _bump(cat, d)
    return last


def _build_stimulus_balance(
    week_plan: Optional[Dict[str, Any]],
    completion_log: List[Dict[str, Any]],
    week_start: str,
    *,
    state: Optional[Dict[str, Any]] = None,
    outdoor_rows: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Build stimulus balance section: sessions per category this week + days
    since the last one before this week.

    B377: ``days_since_last`` is derived from ``session_completion_log`` (see
    ``_derived_last_done``) and measured from ``week_start`` to the last done
    session *before* the week — always >= 1, never the frozen stored counter.
    ``last_done_date`` (additive) is that date.

    B383: custom / generated sessions count in both numbers, categorised from
    their content; a crag day the athlete climbed counts once per category
    (lead → endurance, boulder → boulder_power).
    """
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    end = start + timedelta(days=6)
    since = start.isoformat()
    until = end.isoformat()

    counts: Dict[str, int] = {cat: 0 for cat in STIMULUS_CATEGORIES}
    definitions = _custom_definitions(state)

    if week_plan:
        for week in week_plan.get("weeks") or []:
            for day in week.get("days") or []:
                d = day.get("date", "")
                if not (since <= d <= until):
                    continue
                for session in day.get("sessions") or []:
                    if session.get("status") != "done":
                        continue
                    sid = str(session.get("session_id") or "")
                    for cat in _session_stimulus_categories(sid, session, definitions):
                        counts[cat] = counts.get(cat, 0) + 1

    for d, cats in _outdoor_day_categories(state, outdoor_rows, week_plan).items():
        if since <= d <= until:
            for cat in cats:
                counts[cat] = counts.get(cat, 0) + 1

    last_done = _derived_last_done(completion_log, since, state=state, outdoor_rows=outdoor_rows)

    result: Dict[str, Dict[str, Any]] = {}
    for cat in STIMULUS_CATEGORIES:
        last = last_done.get(cat)
        days_since = (start - datetime.strptime(last, "%Y-%m-%d").date()).days if last else None
        result[cat] = {
            "sessions_this_week": counts.get(cat, 0),
            "days_since_last": days_since,
            "last_done_date": last,
        }

    return result


# ---------------------------------------------------------------------------
# Progression section
# ---------------------------------------------------------------------------

#: B421 — what the kg of a progression row count (``load_kind``):
#: ``added`` = weight added to the body (a bodyweight exercise's external
#: load: max hangs, weighted pull-ups), ``load`` = the implement / bar
#: (an ``external_load`` exercise, ``load_unit`` says per dumbbell or not),
#: ``total`` = body + added (a ``*_total_load_kg`` entry).
LOAD_KIND_ADDED = "added"
LOAD_KIND_LOAD = "load"
LOAD_KIND_TOTAL = "total"


def _load_pair(entry: Mapping[str, Any]) -> Tuple[Any, Any, bool]:
    """D289-fix: ``(previous, current, external)`` — both values from the SAME
    pair of fields: the external one when both external values are recorded,
    else the total one.

    It used to be ``last_external or last_total`` on each side: a bodyweight
    side (external 0 kg) is falsy, fell through to the total field and the row
    read «Weighted Pull-up +72 → +2.5 kg −96.5%» (body + 0 against 2.5 added).
    """
    prev_ext = entry.get("last_external_load_kg")
    curr_ext = entry.get("next_external_load_kg")
    if prev_ext is not None and curr_ext is not None:
        return prev_ext, curr_ext, True
    return entry.get("last_total_load_kg"), entry.get("next_total_load_kg"), False


def _load_kind(external: bool, meta: Mapping[str, Any]) -> str:
    """B421: the kind of the kg the row reports — that of the pair the two
    values come from (:func:`_load_pair`)."""
    if not external:
        return LOAD_KIND_TOTAL
    return LOAD_KIND_LOAD if meta.get("load_model") == "external_load" else LOAD_KIND_ADDED


def _build_progression(
    working_loads: Dict[str, Any],
    week_start: str,
    user_state: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Build progression section from working_loads entries updated this week."""
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    end = start + timedelta(days=6)
    since = start.isoformat()
    until = end.isoformat()

    entries = working_loads.get("entries") or []
    result: List[Dict[str, Any]] = []
    catalog = _exercise_catalog()

    for entry in entries:
        updated = entry.get("updated_at", "")
        if not (since <= updated <= until):
            continue

        exercise_id = entry.get("exercise_id", "")
        # B421 (D289): the catalog name and the unit, so the card reads
        # "Back Squat 30 → 32 kg" instead of "back squat 30 → 32".
        meta = catalog.get(str(exercise_id or "")) or {}
        exercise_name = str(meta.get("name") or str(exercise_id or "").replace("_", " ").strip().capitalize())

        # Determine load values — either kg-based or grade-based. Both from
        # one pair of fields (D289-fix: a 0 kg bodyweight side is a value).
        previous_load, current_load, external = _load_pair(entry)

        if previous_load is not None and current_load is not None:
            try:
                prev = float(previous_load)
                curr = float(current_load)
                # From 0 kg (bodyweight) a percentage means nothing: no badge.
                change_pct = round((curr - prev) / prev * 100, 1) if prev else None
                direction = "up" if curr > prev else ("down" if curr < prev else "same")
                result.append({
                    "exercise_id": exercise_id,
                    "exercise_name": exercise_name,
                    "previous_load": prev,
                    "current_load": curr,
                    "change_pct": change_pct,
                    "direction": direction,
                    "unit": "kg",
                    "load_kind": _load_kind(external, meta),
                    "load_unit": load_unit_of(meta) if meta.get("load_model") == "external_load" else None,
                })
            except (ValueError, TypeError):
                pass
        else:
            # Grade-based progression
            prev_grade = entry.get("last_used_grade")
            next_grade = entry.get("next_target_grade")
            if next_grade and user_state is not None:
                # B365: limit family stores the BASE; report the grade the
                # app prescribes next (re-entry discount / floor applied).
                from backend.engine.progression_v1 import limit_next_target
                next_grade = limit_next_target(user_state, entry, updated) or next_grade
            if prev_grade and next_grade:
                from backend.engine.progression_v1 import grade_scale_for_ref
                result.append({
                    "exercise_id": exercise_id,
                    "exercise_name": exercise_name,
                    "previous_load": prev_grade,
                    "current_load": next_grade,
                    "change_pct": None,
                    "direction": "grade_change",
                    "unit": "grade",
                    "load_kind": None,
                    "load_unit": None,
                    # D289-fix: the scale the two grades are on (french for a
                    # lead_* anchor, font otherwise — the ladder progression_v1
                    # steps them on). The app renders a Font grade in the
                    # athlete's boulder preference and a French one lower case;
                    # the canonical values are upper case for both ("6C+").
                    "grade_scale": grade_scale_for_ref(
                        (meta.get("prescription_defaults") or {}).get("grade_ref")
                    ),
                })

    return result


# ---------------------------------------------------------------------------
# Outdoor section
# ---------------------------------------------------------------------------


def _build_outdoor(outdoor_sessions: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build outdoor section from outdoor session log entries.

    A324: ``routes_sent`` / ``top_grade_sent`` / onsights count sends on lead
    only (``outdoor_attempt.route_lead_sent``). ``routes_clean_non_lead`` (new,
    additive) counts the routes with no send but a clean ascent on second or
    top-rope — so a multi-pitch climbed on alternate leads does not read as
    «2/8 sent» and six failures.
    """
    if not outdoor_sessions:
        return {
            "sessions": 0,
            "routes_attempted": 0,
            "routes_sent": 0,
            "routes_clean_non_lead": 0,
            "send_pct": 0.0,
            "top_grade_sent": None,
            "top_grade_attempted": None,
            "onsight_pct": 0.0,
            "spots": [],
            # Backward compat aliases
            "total_routes": 0,
            "sends": 0,
        }

    routes_attempted = 0
    routes_sent = 0
    routes_clean_non_lead = 0
    onsights = 0
    spots_set: set = set()
    top_grade_sent: Optional[str] = None
    top_grade_attempted: Optional[str] = None

    for sess in outdoor_sessions:
        spot = sess.get("spot_name")
        if spot:
            spots_set.add(spot)
        for route in sess.get("routes") or []:
            routes_attempted += 1
            grade = route.get("grade")
            attempts = route.get("attempts") or []

            # Track highest grade attempted (any route with attempts)
            if grade and attempts:
                top_grade_attempted = _higher_grade(top_grade_attempted, grade)

            if route_clean_non_lead(route):
                routes_clean_non_lead += 1
            sent = route_lead_sent(route)
            if sent:
                routes_sent += 1
                if grade:
                    top_grade_sent = _higher_grade(top_grade_sent, grade)
                if route.get("style") == "onsight":
                    onsights += 1

    send_pct = round(routes_sent / routes_attempted * 100, 1) if routes_attempted else 0.0
    onsight_pct = round(onsights / routes_attempted * 100, 1) if routes_attempted else 0.0

    return {
        "sessions": len(outdoor_sessions),
        "routes_attempted": routes_attempted,
        "routes_sent": routes_sent,
        "routes_clean_non_lead": routes_clean_non_lead,
        "send_pct": send_pct,
        "top_grade_sent": top_grade_sent,
        "top_grade_attempted": top_grade_attempted,
        "onsight_pct": onsight_pct,
        "spots": sorted(spots_set),
        # Backward compat aliases
        "total_routes": routes_attempted,
        "sends": routes_sent,
    }


# ---------------------------------------------------------------------------
# Days section
# ---------------------------------------------------------------------------


_SESSIONS_DIR = Path(__file__).resolve().parents[1] / "catalog" / "sessions" / "v1"


@lru_cache(maxsize=1)
def _catalog_session_names() -> Dict[str, str]:
    """session_id → catalog ``name`` (the week card's title for an engine session)."""
    out: Dict[str, str] = {}
    if not _SESSIONS_DIR.is_dir():
        return out
    for path in sorted(_SESSIONS_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("name"):
            out[str(data.get("id") or path.stem)] = str(data["name"])
    return out


def _custom_session_names(user_state: Optional[Mapping[str, Any]]) -> Dict[str, str]:
    """``custom_<id>`` → the name the athlete gave the custom session."""
    names: Dict[str, str] = {}
    for cs in (user_state or {}).get("custom_sessions") or []:
        if isinstance(cs, Mapping) and cs.get("id") and cs.get("name"):
            names[f"custom_{cs['id']}"] = str(cs["name"])
    return names


def _name_for_id(session_id: str, custom_names: Mapping[str, str]) -> str:
    """A session id the plan copy carries no name for: the custom's own name,
    else the catalog name, else the id made readable (never ``custom_cs_…``)."""
    from backend.engine.alert_text import humanize_id

    if not session_id:
        return ""
    return custom_names.get(session_id) or _catalog_session_names().get(session_id) or humanize_id(session_id)


def _plain_session_name(s: Mapping[str, Any], custom_names: Mapping[str, str]) -> str:
    """B421: the week card's title — the slot's own name (a custom's), else
    the resolved session name, else the catalog / custom name of the id."""
    name = s.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    resolved = s.get("resolved") if isinstance(s.get("resolved"), Mapping) else {}
    rs = resolved.get("session") if isinstance(resolved.get("session"), Mapping) else {}
    if rs.get("session_name"):
        return str(rs["session_name"])
    return _name_for_id(str(s.get("session_id") or ""), custom_names)


def _build_days(
    week_plan: Optional[Dict[str, Any]],
    outdoor_sessions: List[Dict[str, Any]],
    free_sessions: List[Dict[str, Any]],
    week_start: str,
    completion_log: Optional[List[Dict[str, Any]]] = None,
    custom_names: Optional[Mapping[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Build 7-day timeline with session details.

    B421 (D289 U1): every session carries ``name`` (the week card's title).
    A skip stub (``regeneration_easy``, status skipped) reports what was
    skipped — ``session_id`` via ``_skipped_session_id`` (as B389 did for the
    adherence) and the name of ``skipped_original`` when recorded."""
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    custom_names = custom_names or {}
    logged = _logged_skips(week_plan, week_start, completion_log)

    # Index outdoor sessions by date
    outdoor_by_date: Dict[str, List[Dict[str, Any]]] = {}
    for sess in outdoor_sessions:
        d = sess.get("date", "")
        outdoor_by_date.setdefault(d, []).append(sess)

    # Index free sessions by date (A138)
    free_by_date: Dict[str, List[Dict[str, Any]]] = {}
    for fs in free_sessions:
        if fs.get("finished_at"):  # only finished sessions
            d = fs.get("date", "")
            free_by_date.setdefault(d, []).append(fs)

    # Index plan days by date
    plan_days: Dict[str, Dict[str, Any]] = {}
    if week_plan:
        for week in week_plan.get("weeks") or []:
            for day in week.get("days") or []:
                plan_days[day.get("date", "")] = day

    result: List[Dict[str, Any]] = []
    for i in range(7):
        d = start + timedelta(days=i)
        d_str = d.isoformat()
        weekday = _WEEKDAY_NAMES[d.weekday()]

        plan_day = plan_days.get(d_str, {})
        sessions_raw = plan_day.get("sessions") or []
        sessions = []
        for s in sessions_raw:
            sid = s.get("session_id", "")
            if s.get("status") == "skipped":
                skipped_sid = _skipped_session_id(s, d_str, logged)
                original = s.get("skipped_original")
                if isinstance(original, Mapping) and original:
                    name = _plain_session_name(original, custom_names)
                elif skipped_sid and skipped_sid != sid:
                    name = _name_for_id(skipped_sid, custom_names)
                elif skipped_sid:  # the slot itself carries the skip (no stub)
                    name = _plain_session_name(s, custom_names)
                else:
                    name = "Skipped session"  # a stub whose skipped session nobody recorded
                sid = skipped_sid or sid
            else:
                name = _plain_session_name(s, custom_names)
            sessions.append({
                "session_id": sid,
                "name": name,
                "status": s.get("status", "planned"),
                "slot": s.get("slot", ""),
                "estimated_load_score": s.get("estimated_load_score"),
                "intensity": s.get("intensity"),
                "feedback_summary": s.get("feedback_summary"),
            })

        # Outdoor: prefer planned info, but merge actual outdoor_log data
        outdoor_info = None
        if plan_day.get("outdoor_slot"):
            outdoor_info = {
                "spot_name": plan_day.get("outdoor_spot_name"),
                "discipline": plan_day.get("outdoor_discipline"),
                "status": plan_day.get("outdoor_session_status", "planned"),
            }
        # Merge actual outdoor sessions from log (handles spontaneous outdoor)
        actual_outdoor = outdoor_by_date.get(d_str, [])
        if actual_outdoor and not outdoor_info:
            first = actual_outdoor[0]
            route_count = sum(len(s.get("routes") or []) for s in actual_outdoor)
            outdoor_info = {
                "spot_name": first.get("spot_name"),
                "discipline": first.get("discipline"),
                "status": "done",
                "route_count": route_count,
            }
        elif actual_outdoor and outdoor_info:
            route_count = sum(len(s.get("routes") or []) for s in actual_outdoor)
            outdoor_info["route_count"] = route_count

        # B276: per-day list of other activities (legacy scalars normalized in).
        other_activities = [
            {
                "slot": oa.get("slot"),
                "name": oa.get("name"),
                "status": oa.get("status"),
                "feedback": oa.get("feedback"),
                "load": oa.get("load"),
            }
            for oa in normalize_other_activities(plan_day)
        ]

        # Free sessions (A138)
        day_free = []
        for fs in free_by_date.get(d_str, []):
            summary = fs.get("summary") or {}
            surface = fs.get("surface", "")
            surface_label = {
                "gym_boulder": "Gym Boulder", "board_kilter": "Kilter",
                "board_moonboard": "Moon", "board_other": "Board",
                "gym_routes": "Lead", "circuit_core": "Core Circuit",
            }.get(surface, surface)
            day_free.append({
                "id": fs.get("id"),
                "surface": surface_label,
                "preset_name": fs.get("preset_id", "").replace("free_", "").replace("lead_", "").replace("_", " ").title() if fs.get("preset_id") else "Free",
                "context": fs.get("context", "standalone"),
                "total_climbs": summary.get("total_climbs", 0),
                "max_grade_sent": summary.get("max_grade_sent"),
                "send_rate": summary.get("send_rate", 0),
                "duration_minutes": fs.get("duration_minutes"),
                "load_score": fs.get("load_score", 0),
                "climb_type": "routes" if surface == "gym_routes" else "boulders",
            })

        is_rest_day = not sessions and not outdoor_info and not other_activities and not day_free

        result.append({
            "date": d_str,
            "weekday": weekday,
            "sessions": sessions,
            "outdoor": outdoor_info,
            "other_activities": other_activities,
            "free_sessions": day_free,
            "is_rest_day": is_rest_day,
        })

    return result


# ---------------------------------------------------------------------------
# Highlights section
# ---------------------------------------------------------------------------


def _build_highlights(
    adherence: Dict[str, Any],
    load: Dict[str, Any],
    difficulty: Dict[str, Any],
    stimulus_balance: Dict[str, Dict[str, Any]],
    progression: List[Dict[str, Any]],
    outdoor: Dict[str, Any],
    context: Dict[str, Any],
) -> List[Dict[str, str]]:
    """Build rule-based insight highlights."""
    highlights: List[Dict[str, str]] = []

    # 1. Adherence
    pct = adherence.get("pct", 0)
    if pct >= 90:
        highlights.append({
            "type": "positive",
            "key": "adherence_high",
            "text": f"Excellent adherence this week ({pct}%)!",
        })
    elif pct >= 70:
        highlights.append({
            "type": "info",
            "key": "adherence_good",
            "text": f"Good training consistency ({pct}%).",
        })
    elif adherence.get("planned", 0) > 0 and pct < 50:
        highlights.append({
            "type": "warning",
            "key": "adherence_low",
            "text": f"Low adherence ({pct}%). Consider adjusting your schedule.",
        })

    # 2. Load ratio
    ratio = load.get("load_ratio", 0)
    if ratio > 1.2:
        highlights.append({
            "type": "warning",
            "key": "load_high",
            "text": "Training load exceeded plan by 20%+. Watch for fatigue.",
        })
    elif 0.8 <= ratio <= 1.2 and load.get("actual_total", 0) > 0:
        highlights.append({
            "type": "positive",
            "key": "load_balanced",
            "text": "Training load is well-balanced with the plan.",
        })

    # 3. Progression detected
    up_count = sum(1 for p in progression if p.get("direction") == "up")
    if up_count > 0:
        highlights.append({
            "type": "progress",
            "key": "progression",
            "text": f"Load increased on {up_count} exercise(s) — keep it up!",
        })

    # 4. Stimulus gap
    for cat, data in stimulus_balance.items():
        days_since = data.get("days_since_last")
        if days_since is not None and days_since > 10 and data.get("sessions_this_week", 0) == 0:
            label = cat.replace("_", " ").title()
            highlights.append({
                "type": "warning",
                "key": f"stimulus_gap_{cat}",
                "text": f"No {label} training in {days_since} days.",
            })

    # 5. Difficulty balance
    avg = difficulty.get("avg_label", "ok")
    if avg in ("very_hard", "hard"):
        highlights.append({
            "type": "warning",
            "key": "difficulty_high",
            "text": f"Average difficulty was '{avg}' — consider more recovery.",
        })
    elif avg in ("very_easy", "easy") and adherence.get("completed", 0) >= 3:
        highlights.append({
            "type": "info",
            "key": "difficulty_low",
            "text": f"Sessions felt '{avg}' — you may be ready for more challenge.",
        })

    # 6. Phase context
    phase = context.get("phase_id")
    phase_week = context.get("phase_week")
    phase_total = context.get("phase_total_weeks")
    if phase and phase_week and phase_total:
        if phase_week == phase_total:
            highlights.append({
                "type": "info",
                "key": "phase_last_week",
                "text": f"Last week of {phase.replace('_', ' ')} phase — test week may follow.",
            })

    # 7. Outdoor summary
    if outdoor.get("sessions", 0) > 0:
        sent = outdoor.get("routes_sent", 0)
        attempted = outdoor.get("routes_attempted", 0)
        top_sent = outdoor.get("top_grade_sent")
        top_attempted = outdoor.get("top_grade_attempted")
        parts = [f"{outdoor['sessions']} outdoor session(s)"]
        if attempted:
            parts.append(f"{sent}/{attempted} sends")
        clean = outdoor.get("routes_clean_non_lead", 0)
        if clean:  # A324: clean on second / top-rope — not sends
            parts.append(f"{clean} clean on second/top-rope")
        if top_attempted and top_attempted != top_sent:
            parts.append(f"top attempt {top_attempted}")
        if top_sent:
            parts.append(f"top send {top_sent}")
        highlights.append({
            "type": "positive",
            "key": "outdoor_summary",
            "text": " — ".join(parts) + ".",
        })

    return highlights


# ---------------------------------------------------------------------------
# Training time section (B126)
# ---------------------------------------------------------------------------


def _build_training_time(
    week_plan: Optional[Dict[str, Any]],
    completion_log: List[Dict[str, Any]],
    outdoor_sessions: List[Dict[str, Any]],
    free_sessions: List[Dict[str, Any]],
    week_start: str,
) -> Dict[str, Any]:
    """Aggregate training duration from all sources."""
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    end = start + timedelta(days=6)
    since = start.isoformat()
    until = end.isoformat()

    total_seconds = 0
    estimated_seconds = 0
    sources: Dict[str, int] = {}  # source_type → seconds

    # Slot-based duration estimates (minutes)
    _SLOT_ESTIMATE: Dict[str, int] = {"lunch": 35, "morning": 60, "evening": 90}

    # Index completion log entries by (date, session_id) for quick lookup
    cl_by_key: Dict[tuple, Dict[str, Any]] = {}
    for entry in completion_log:
        d = entry.get("date", "")
        if since <= d <= until:
            key = (d, entry.get("session_id", ""))
            cl_by_key[key] = entry

    # 1. Engine sessions: real duration from completion_log, else template estimate
    # B217: dropped duration_source lookup — field was never written server-side
    # (Potemkin: sent by frontend, accepted by backend, never persisted). The
    # default "timer" was the only value this branch ever produced.
    sessions_with_duration: set = set()
    for key, entry in cl_by_key.items():
        # A325: a wall clock left running is not a duration → slot estimate below.
        dur = plausible_duration(entry.get("session_duration_seconds"))
        if dur is not None:
            dur = int(dur)
            total_seconds += dur
            sources["timer"] = sources.get("timer", 0) + dur
            sessions_with_duration.add(key)

    # 1b. Fallback: "done" sessions without real duration → template estimate
    if week_plan:
        for week in week_plan.get("weeks") or []:
            for day in week.get("days") or []:
                d = day.get("date", "")
                if not (since <= d <= until):
                    continue
                for session in day.get("sessions") or []:
                    if session.get("status") != "done":
                        continue
                    key = (d, session.get("session_id", ""))
                    if key in sessions_with_duration:
                        continue  # already counted from real data
                    # Check if completion_log has entry without duration
                    if key in cl_by_key and plausible_duration(
                            cl_by_key[key].get("session_duration_seconds")) is not None:
                        continue
                    # Template estimate based on slot
                    slot = session.get("slot", "evening")
                    est_min = _SLOT_ESTIMATE.get(slot, 60)
                    est = est_min * 60
                    total_seconds += est
                    estimated_seconds += est
                    sources["estimated"] = sources.get("estimated", 0) + est

    # 2. Other activities: use stored duration or estimate 60 min
    if week_plan:
        for week in week_plan.get("weeks") or []:
            for day in week.get("days") or []:
                d = day.get("date", "")
                if not (since <= d <= until):
                    continue
                # B276: sum duration across all completed other activities.
                for oa in normalize_other_activities(day):
                    if oa.get("status") != "completed":
                        continue
                    dur_min = oa.get("duration_minutes")
                    if dur_min is not None:
                        dur = int(dur_min) * 60
                        total_seconds += dur
                        sources["user_reported"] = sources.get("user_reported", 0) + dur
                    else:
                        est = 60 * 60
                        total_seconds += est
                        estimated_seconds += est
                        sources["estimated"] = sources.get("estimated", 0) + est

    # 3. Outdoor sessions
    for sess in outdoor_sessions:
        d = sess.get("date", "")
        if not (since <= d <= until):
            continue
        dur_min = sess.get("duration_minutes", 0)
        if dur_min:
            dur = int(dur_min) * 60
            total_seconds += dur
            sources["outdoor_log"] = sources.get("outdoor_log", 0) + dur

    # 4. Free climbing sessions (A138)
    for fs in free_sessions:
        d = fs.get("date", "")
        if not (since <= d <= until):
            continue
        if not fs.get("finished_at"):
            continue
        dur_min = fs.get("duration_minutes", 0)
        if dur_min:
            dur = int(dur_min) * 60
            total_seconds += dur
            sources["free_session"] = sources.get("free_session", 0) + dur

    total_minutes = total_seconds // 60
    estimated_minutes = estimated_seconds // 60
    has_estimates = estimated_seconds > 0

    return {
        "total_minutes": total_minutes,
        "total_seconds": total_seconds,
        "estimated_minutes": estimated_minutes,
        "has_estimates": has_estimates,
        "formatted": f"{total_minutes // 60}h {total_minutes % 60:02d}m",
        "sources": sources,
    }


# ---------------------------------------------------------------------------
# Active days section (B126)
# ---------------------------------------------------------------------------


def _build_active_days(
    days: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Count days with at least one completed activity."""
    active = []
    for day in days:
        has_activity = False
        for s in day.get("sessions", []):
            if s.get("status") == "done":
                has_activity = True
                break
        if not has_activity and day.get("outdoor"):
            outdoor = day["outdoor"]
            if outdoor.get("status") == "done" or outdoor.get("route_count"):
                has_activity = True
        if not has_activity:
            # B276: day is active if any other activity was completed.
            for oa in day.get("other_activities") or []:
                if oa.get("status") in ("completed", "done"):
                    has_activity = True
                    break
        # Free sessions with at least 1 climb or circuit session (A138/A140)
        if not has_activity:
            for fs in day.get("free_sessions", []):
                if fs.get("total_climbs", 0) > 0 or fs.get("load_score", 0) > 0:
                    has_activity = True
                    break
        active.append(has_activity)

    return {
        "count": sum(active),
        "total": 7,
        "dots": active,  # [True, False, True, ...] for 7-dot visual
    }


# ---------------------------------------------------------------------------
# Main: generate_weekly_report
# ---------------------------------------------------------------------------


def generate_weekly_report(
    user_state: Dict[str, Any],
    user_id: Optional[str],
    week_start: str,
) -> Dict[str, Any]:
    """Generate a comprehensive weekly training report.

    Args:
        user_state: Current user state.
        user_id: User identifier (None for legacy/test).
        week_start: YYYY-MM-DD Monday of the week.

    Returns:
        Report dict with its sections: context, adherence, load, difficulty,
        stimulus_balance, progression, outdoor, limit_sends (A299), days,
        highlights, plus training_time and active_days.
    """
    start = datetime.strptime(week_start, "%Y-%m-%d").date()
    end = start + timedelta(days=6)
    since = start.isoformat()
    until = end.isoformat()

    # Load raw data
    indoor = _load_indoor_sessions(user_id, since, until)
    # B383: the whole outdoor log (the stimulus balance needs the crag days
    # before the week too); the week's sections still read only the week.
    outdoor_all = load_outdoor_sessions(user_id)
    outdoor_filtered = [s for s in outdoor_all if since <= s.get("date", "") <= until]
    completion_log = user_state.get("session_completion_log") or []
    free_sessions = [
        fs for fs in (user_state.get("free_sessions") or [])
        if since <= fs.get("date", "") <= until
    ]

    week_plan = _find_week_plan(user_state, week_start, user_id)

    # Build each section
    context = _build_context(user_state, week_start)
    adherence = _build_adherence(week_plan, week_start, completion_log)
    load = _build_load(week_plan, indoor, outdoor_filtered, free_sessions, week_start)
    difficulty = _build_difficulty(
        user_state.get("feedback_log") or [], week_start
    )
    stimulus_balance = _build_stimulus_balance(
        week_plan,
        completion_log,
        week_start,
        state=user_state,
        outdoor_rows=outdoor_all,
    )
    progression = _build_progression(
        user_state.get("working_loads") or {}, week_start, user_state
    )
    outdoor = _build_outdoor(outdoor_filtered)
    # A299 (R6c frontend §7): hardest boulder sent per surface this week —
    # limit log (planned/custom/adhoc problems) + free boulder sessions.
    limit_sends = sends_by_surface(user_state, free_sessions, since, until)
    days = _build_days(week_plan, outdoor_filtered, free_sessions, week_start,
                       completion_log, _custom_session_names(user_state))
    training_time = _build_training_time(
        week_plan, completion_log, outdoor_filtered, free_sessions, week_start,
    )
    active_days = _build_active_days(days)
    highlights = _build_highlights(
        adherence, load, difficulty, stimulus_balance,
        progression, outdoor, context,
    )

    return {
        "report_type": "weekly",
        "week_start": week_start,
        "week_end": until,
        "context": context,
        "adherence": adherence,
        "load": load,
        "training_time": training_time,
        "active_days": active_days,
        "difficulty": difficulty,
        "stimulus_balance": stimulus_balance,
        "progression": progression,
        "outdoor": outdoor,
        "limit_sends": limit_sends,
        "days": days,
        "highlights": highlights,
    }


# ---------------------------------------------------------------------------
# Monthly report (unchanged)
# ---------------------------------------------------------------------------


def generate_monthly_report(
    user_state: Dict[str, Any],
    user_id: Optional[str],
    month: str,
) -> Dict[str, Any]:
    """Generate a monthly training report.

    Args:
        user_state: Current user state.
        user_id: User identifier (None for legacy/test).
        month: YYYY-MM string.

    Returns:
        Report dict with aggregated stats and suggestions.
    """
    year, mon = month.split("-")
    start = datetime.strptime(f"{month}-01", "%Y-%m-%d").date()
    # End of month
    if int(mon) == 12:
        end = datetime(int(year) + 1, 1, 1).date() - timedelta(days=1)
    else:
        end = datetime(int(year), int(mon) + 1, 1).date() - timedelta(days=1)

    since = start.isoformat()
    until = end.isoformat()

    indoor = _load_indoor_sessions(user_id, since, until)
    outdoor = load_outdoor_sessions(user_id, since_date=since)
    outdoor = [s for s in outdoor if s.get("date", "") <= until]

    # Weekly aggregation
    total_weeks = (end - start).days // 7 + 1
    weekly_counts: List[int] = [0] * total_weeks
    for s in indoor:
        entry_date = datetime.strptime(s.get("date", since), "%Y-%m-%d").date()
        week_idx = min((entry_date - start).days // 7, total_weeks - 1)
        weekly_counts[week_idx] += 1

    avg_sessions_per_week = round(sum(weekly_counts) / max(total_weeks, 1), 1)

    # Feedback summary
    feedback_labels: Dict[str, int] = {}
    for s in indoor:
        # A295: no fake "ok" for a session without a rating.
        label = s.get("overall_feeling") or s.get("feedback_label") or "unrated"
        feedback_labels[label] = feedback_labels.get(label, 0) + 1

    # Total volume
    indoor_minutes = sum(s.get("duration_minutes", 0) for s in indoor)
    outdoor_minutes = sum(s.get("duration_minutes", 0) for s in outdoor)

    # Suggestions (max 3 rules)
    suggestions: List[str] = []
    overall_adherence = avg_sessions_per_week
    # A283 — `avg_sessions_per_week` conta SESSIONI: confrontarlo con i giorni
    # target diceva "aderenza sotto il 70%" a chi si allena spezzato e fa più
    # sessioni che giorni. Se c'è un target sessioni esplicito, è quello il
    # denominatore giusto; altrimenti resta il comportamento di prima.
    _pp = user_state.get("planning_prefs") or {}
    target = _pp.get("target_sessions_per_week") or _pp.get("target_training_days_per_week", 4)

    if target > 0 and overall_adherence / target < 0.7:
        suggestions.append(
            "Training adherence is below 70%. Consider adjusting your availability or reducing target days."
        )

    if not outdoor:
        suggestions.append(
            "No outdoor sessions this month. Consider scheduling an outdoor day to apply gym gains."
        )

    # Check for technique sessions
    technique_count = sum(
        1 for s in indoor
        if "technique" in s.get("session_id", "")
    )
    if technique_count == 0 and len(indoor) >= 4:
        suggestions.append(
            "No technique-focused sessions detected. Adding movement quality work can accelerate progress."
        )

    return {
        "report_type": "monthly",
        "month": month,
        "period_start": since,
        "period_end": until,
        "total_indoor_sessions": len(indoor),
        "total_outdoor_sessions": len(outdoor),
        "avg_sessions_per_week": avg_sessions_per_week,
        "weekly_session_counts": weekly_counts,
        "total_indoor_minutes": indoor_minutes,
        "total_outdoor_minutes": outdoor_minutes,
        "feedback_summary": feedback_labels,
        "suggestions": suggestions[:3],
    }

# ---------------------------------------------------------------------------
# Monthly heatmap (A236 / A-GAMIFY-03)
# ---------------------------------------------------------------------------

def _heatmap_day_cell(
    day: Optional[Dict[str, Any]],
    date_iso: str,
    today_iso: str,
    free_load: float,
    outdoor_logged_load: Optional[float],
) -> Dict[str, Any]:
    """Classify one calendar day for the monthly heatmap.

    Statuses (design_gamification.md §P2 — rest-positive, no shame):
      done         — something was completed (sessions/outdoor/other/free)
      planned      — future (or today, not yet done) day with scheduled work
      skipped      — past day with scheduled work, nothing done (NEUTRAL color)
      rest         — in-plan day with nothing scheduled, today or past → "rest
                     day respected" (the differentiator: rest gets its own green)
      rest_planned — in-plan future day with nothing scheduled
      none         — day not covered by any stored plan and no logged activity
    """
    future = date_iso > today_iso
    load = 0.0
    done = False
    scheduled = False

    if day is not None:
        for s in day.get("sessions") or []:
            scheduled = True
            if s.get("status") == "done":
                done = True
                load += effective_session_load(s)  # B312
        if day.get("outdoor_slot") or day.get("outdoor_spot_name"):
            scheduled = True
        if day.get("outdoor_session_status") == "done":
            done = True
            load += day.get("outdoor_load_score") or 0
        elif outdoor_logged_load is not None:
            # Outdoor logged but plan day not synced (pre-B277 history)
            done = True
            load += outdoor_logged_load
        for act in normalize_other_activities(day):
            scheduled = True
            if act.get("status") == "completed":
                done = True
                load += act.get("load") or 0
    elif outdoor_logged_load is not None:
        done = True
        load += outdoor_logged_load

    if free_load > 0:
        done = True
        load += free_load

    if done:
        status = "done"
    elif day is None:
        status = "none"
    elif scheduled:
        status = "planned" if date_iso >= today_iso else "skipped"
    else:
        status = "rest_planned" if future else "rest"

    return {"date": date_iso, "status": status, "load": round(load, 1)}


def generate_monthly_heatmap(
    user_state: Dict[str, Any],
    user_id: Optional[str],
    month: str,
) -> Dict[str, Any]:
    """Per-day activity/rest cells for a calendar month (A236 / A-GAMIFY-03).

    Read-only: plans come from hot ``week_plans`` with cold-store fallback
    (_find_week_plan), plus finished free sessions and outdoor logs. Never
    regenerates anything.
    """
    start = datetime.strptime(f"{month}-01", "%Y-%m-%d").date()
    if start.month == 12:
        end = datetime(start.year + 1, 1, 1).date() - timedelta(days=1)
    else:
        end = datetime(start.year, start.month + 1, 1).date() - timedelta(days=1)
    today_iso = datetime.now().date().isoformat()

    # Plans for every week overlapping the month, indexed day-by-day
    day_by_date: Dict[str, Dict[str, Any]] = {}
    monday = start - timedelta(days=start.weekday())
    while monday <= end:
        plan = _find_week_plan(user_state, monday.isoformat(), user_id)
        for wk in (plan or {}).get("weeks") or []:
            for d in wk.get("days") or []:
                if d.get("date"):
                    day_by_date[d["date"]] = d
        monday += timedelta(days=7)

    # Finished free sessions, summed per date
    free_by_date: Dict[str, float] = {}
    for fs in user_state.get("free_sessions") or []:
        d = fs.get("date", "")
        if fs.get("finished_at") and start.isoformat() <= d <= end.isoformat():
            free_by_date[d] = free_by_date.get(d, 0.0) + (fs.get("load_score") or 0)

    # Outdoor logs, summed per date (fallback for plan days not synced)
    outdoor_by_date: Dict[str, float] = {}
    for s in load_outdoor_sessions(user_id, since_date=start.isoformat()):
        d = s.get("date", "")
        if d <= end.isoformat():
            outdoor_by_date[d] = outdoor_by_date.get(d, 0.0) + (s.get("load_score") or 0)

    cells: List[Dict[str, Any]] = []
    cursor = start
    while cursor <= end:
        iso = cursor.isoformat()
        cells.append(
            _heatmap_day_cell(
                day_by_date.get(iso),
                iso,
                today_iso,
                free_by_date.get(iso, 0.0),
                outdoor_by_date.get(iso),
            )
        )
        cursor += timedelta(days=1)

    return {"month": month, "today": today_iso, "days": cells}

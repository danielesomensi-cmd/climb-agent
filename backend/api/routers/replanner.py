"""Replanner router — day overrides and event-based adaptation."""

from __future__ import annotations

import json
import logging
import os
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from backend.api.deps import REPO_ROOT, assert_plan_not_paused, current_phase_and_week, get_user_id, is_past_week, load_state, require_active_subscription, save_state, week_num_to_phase_context
from backend.api.models import EventsRequest, OverrideRequest, QuickAddRequest
from backend.api.plan_revision import (
    compute_played_resolved, freeze_played_customs, guard_client_plan, read_view, serialized_by_user,
    stamp_revision, stored_plan_for, strip_derived, write_played_resolved,
)
from backend.api.guard_status import build_guard_warnings, build_week_guard_warnings, messages_for
from backend.api.key_status import build_key_conflicts, build_key_status, resolve_today
from backend.api import auto_reschedule as _auto
from backend.api import ladder_archive as _ladder_archive
from backend.engine.outdoor_log import compute_outdoor_load_score, load_outdoor_sessions
from backend.engine.planner_v2 import _SESSION_META
from backend.engine.replanner_v1 import (
    RETIRED_EVENT_TYPES,
    RETIRED_SET_AVAILABILITY,
    _session_matches,
    apply_day_add,
    apply_day_override,
    apply_events,
    suggest_sessions,
    undo_target,
)
from backend.engine.closed_loop_v1 import apply_day_result_to_user_state
from backend.engine.resolve_session import resolve_session
from backend.engine.target_refresh import refresh_edited_session_targets

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/replanner", tags=["replanner"])

SESSIONS_DIR = "backend/catalog/sessions/v1"
TEMPLATES_DIR = "backend/catalog/templates/v1"
EXERCISES_PATH = "backend/catalog/exercises/v1/exercises.json"


def _session_display_name(session_id: str) -> str:
    """Return the human-readable name for a session, reading from its JSON file."""
    path = REPO_ROOT / SESSIONS_DIR / f"{session_id}.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            name = data.get("session_name") or data.get("name")
            if name:
                return name
        except Exception:
            pass
    # Fallback: format session_id as title
    return session_id.replace("_", " ").title()


def _get_supplementary_sessions(location: str) -> list:
    """Scan session catalog for supplementary sessions compatible with *location*.

    B206: location viability comes from _SESSION_META (source of truth), not from
    the session JSON's (now removed) context.location hint.
    """
    results = []
    sessions_dir = REPO_ROOT / SESSIONS_DIR
    if not sessions_dir.is_dir():
        return results
    for path in sorted(sessions_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not data.get("supplementary"):
            continue
        session_id = data.get("id") or path.stem
        meta = _SESSION_META.get(session_id)
        viable_locs = set(meta.get("location") or ()) if meta else set()
        if viable_locs and location not in viable_locs:
            continue
        results.append({
            "session_id": session_id,
            "session_name": data.get("name", path.stem.replace("_", " ").title()),
            "required_equipment": data.get("required_equipment", []),
            "time_budget": data.get("time_budget", ""),
        })
    return results


# B287/R-2: event types that rebuild the week from scratch (generate_phase_week)
# rather than editing individual sessions. Only these are refused on a past week.
# Keep in sync with the apply_events branches in replanner_v1.py. B367: empty —
# set_availability, the only one, is retired (RETIRED_EVENT_TYPES → 422). Any
# future event type that calls generate_phase_week MUST be listed here.
_REGENERATING_EVENT_TYPES: frozenset = frozenset()


def _prev_week_days(state: dict, start_date: Optional[str]) -> Optional[list]:
    """B287/R-5: days of the week preceding *start_date*, for cross-week spacing.

    Hot-store only: N-1 is inside the hot window by design (A221), and a missing
    neighbour simply means no seed → the previous, Monday-blind behaviour.
    """
    if not start_date:
        return None
    try:
        prev_monday = (
            datetime.strptime(start_date, "%Y-%m-%d").date() - timedelta(days=7)
        ).isoformat()
    except (ValueError, TypeError):
        return None
    prev_plan = (state.get("week_plans") or {}).get(prev_monday)
    if not prev_plan:
        return None
    try:
        return (prev_plan.get("weeks") or [{}])[0].get("days") or None
    except (IndexError, AttributeError):
        return None


def _event_floor(event_date: Optional[str]) -> Optional[str]:
    """B367: the frozen-past floor for server-side callers that have no client today.

    /feedback, the outdoor-log sync and the body-part picker apply events on
    behalf of the athlete without a client-local ``today``. The day the event
    is about (``event_date``) is a safe floor: every day before a session the
    athlete just logged is past. Capped at the server's today so a future
    target (body-part picker) never freezes more than the clock allows.
    ``None`` when the date is unusable → the old, unfrozen behaviour.
    """
    if not event_date:
        return None
    try:
        d = datetime.strptime(str(event_date)[:10], "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None
    return min(d, resolve_today(None))


def persist_week_plan(updated: dict, state: dict, user_id, *, save: bool = True) -> None:
    """Save modified plan to per-week cache and (if current) to legacy cache.

    Public helper: reused by backend/api/routers/feedback.py (A194).
    ``save=False`` (A340, dry run): *state* in memory is updated the same way,
    so the response is the one a real call gives, and nothing is written.
    """
    start_key = updated.get("start_date", "")
    if not start_key:
        return

    if "week_plans" not in state:
        state["week_plans"] = {}
    # B371: every save of a week moves its revision forward — strictly above
    # the stored one — so a client still holding the previous copy gets a 409
    # instead of overwriting this write.
    stamp_revision(updated, stored_plan_for(state, start_key))
    # B369: an edit does not clear an invalidation — a week flagged stale (new
    # availability, prefs, override…) is still regenerated, through the
    # preserving merge, on the next read.
    if ((state["week_plans"].get(start_key) or {}).get("_stale")) and not updated.get("_stale"):
        updated["_stale"] = True
    # A300: an edit (move, quick-add, key re-schedule, feedback…) changes
    # what the lunch rules see — the week's alerts are recomputed. No-op for
    # a week planned without complementary slots.
    from backend.engine.complementary_v1 import refresh_secondary_warnings

    refresh_secondary_warnings(updated, state)
    state["week_plans"][start_key] = updated

    # Also update legacy current_week_plan if this IS the current week.
    # B287/R-6: the anchor must be pause-aware. This used to recompute it from
    # the RAW macrocycle start_date, so with a pause offset > 0 (A223) it never
    # matched the real current week — current_week_plan stayed stale until the
    # next GET /api/week/0, and its readers (feedback step 1, suggest-sessions,
    # adaptive replan) served an outdated plan. week_num_to_phase_context goes
    # through _effective_anchor, the single pause-aware definition.
    macrocycle = state.get("macrocycle")
    if macrocycle and macrocycle.get("phases"):
        try:
            current_start = week_num_to_phase_context(macrocycle, 0)["start_date"]
        except (ValueError, KeyError):
            current_start = None
        if current_start and start_key == current_start:
            state["current_week_plan"] = updated
    else:
        state["current_week_plan"] = updated

    if save:
        save_state(state, user_id)


def _auto_resolve(week_plan: dict, state: dict, user_id: Optional[str] = None,
                  archived_weeks: Optional[dict] = None) -> None:
    """Resolve all sessions in a week plan inline (same logic as week router).

    B413 (D1): ``archived_weeks`` — the ladders' cold-store weeks
    (``backend.api.ladder_archive``); None = the hot weeks only.

    B120: completed/skipped sessions with cached resolved data are never
    re-resolved — this protects past sessions from device-switch corruption.

    B287/R-7: the phase is taken from the plan being resolved, not from the
    calendar. The resolver derives it from date.today() when phase is None
    (resolve_session.py, A121 phase-aware ordering), so an override or quick-add
    on a FUTURE week that sits in a different phase used to order its exercises
    with today's phase. Per-session phase_id (stamped by the planner and by
    quick-add) with the plan snapshot as fallback — the week router passes its
    own ctx["phase_id"] the same way.
    """
    _plan_phase = (week_plan.get("profile_snapshot") or {}).get("phase_id")
    # B268: exercise_ids planned on EARLIER days this week, fed into the
    # resolver as recency so a session repeated on a later day varies.
    planned_recent: list = []
    for week_block in week_plan.get("weeks", []):
        for day_entry in week_block.get("days", []):
            day_ex_ids: list = []  # B268: this day's resolved exercise_ids
            for session_entry in day_entry.get("sessions", []):
                # A207: custom sessions carry their own exercises inline and
                # do not use the catalog resolver — skip to avoid log noise.
                if session_entry.get("is_custom"):
                    continue

                # B120: never re-resolve completed sessions with cached data
                # B153b: never re-resolve sessions the user explicitly edited
                if (
                    session_entry.get("status") in ("done", "skipped")
                    and session_entry.get("resolved")
                ) or (
                    session_entry.get("_user_edited")
                    and session_entry.get("resolved")
                ):
                    # A291: an edited FUTURE pending session keeps its
                    # exercises but its grade targets follow the current
                    # ladder (no-op on done/skipped/past sessions).
                    refresh_edited_session_targets(session_entry, day_entry.get("date"), state)
                    continue

                session_id = session_entry.get("session_id", "")
                session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
                full_path = REPO_ROOT / session_path
                if not full_path.exists():
                    logger.warning(
                        "_auto_resolve: session %r not found in catalog (user=%s), skipping resolution",
                        session_id, user_id,
                    )
                    session_entry["resolved"] = None
                    continue
                try:
                    resolve_state = deepcopy(state)
                    resolve_state["context"] = {
                        **resolve_state.get("context", {}),
                        "location": session_entry.get("location", "home"),
                        "gym_id": session_entry.get("gym_id"),
                        "target_date": day_entry.get("date"),
                        "date": day_entry.get("date"),
                    }
                    resolved = resolve_session(
                        phase=session_entry.get("phase_id") or _plan_phase,
                        repo_root=str(REPO_ROOT),
                        session_path=session_path,
                        templates_dir=TEMPLATES_DIR,
                        exercises_path=EXERCISES_PATH,
                        out_path="",
                        user_state_override=resolve_state,
                        write_output=False,
                        user_id=user_id,
                        extra_recent_ex_ids=planned_recent,  # B268
                        week_plan=week_plan,  # A290: structural A/B + heavy-slot rank
                        archived_weeks=archived_weeks,  # B413 (D1)
                    )
                    session_entry["resolved"] = resolved
                    # A stale marker would keep an error banner up forever.
                    session_entry.pop("resolve_error", None)
                    # B268: collect this day's exercises for LATER days only
                    for _inst in (resolved or {}).get("resolved_session", {}).get("exercise_instances", []):
                        _eid = _inst.get("exercise_id")
                        if _eid:
                            day_ex_ids.append(_eid)
                except Exception as _resolve_err:
                    logger.error(
                        "_auto_resolve: session resolution failed for %r: %s",
                        session_entry.get("session_id"), _resolve_err, exc_info=True,
                    )
                    session_entry["resolved"] = None
                    # A245 E-3 (B17): see the identical marker in week.py —
                    # `resolved=None` cannot tell a transient failure apart from
                    # a legitimately empty session.
                    session_entry["resolve_error"] = True
            # B268: a day's exercises become recency for subsequent days only
            planned_recent.extend(day_ex_ids)


def _played_sessions(plan: Optional[dict], *, done_only: bool) -> dict:
    """``{(date, slot, session_id): (date, session)}`` of *plan*'s sessions that
    are done (``done_only``) or not played at all (``done_only=False``)."""
    out: dict = {}
    for w in (plan or {}).get("weeks") or []:
        for d in w.get("days") or []:
            for s in d.get("sessions") or []:
                if not isinstance(s, dict):
                    continue
                played = s.get("status") in ("done", "skipped")
                if (s.get("status") == "done") if done_only else not played:
                    out.setdefault((d.get("date"), s.get("slot"), s.get("session_id")), (d.get("date"), s))
    return out


def _ladders_on_done_without_feedback(state: dict, after: dict, before: dict, undone: list,
                                      archived_weeks: Optional[dict]) -> None:
    """B413 (D3): a session marked done with no feedback is a session of "ok"
    rows (A1) for the bodyweight ladders — the ladder rows of its FROZEN
    prescription (``bw_progression.mark_done_items``) go through the same
    ``apply_bw_item`` as a feedback, unrated. A later feedback of that session
    replays from the per-session ``_prev`` snapshot (no double count); the undo
    of a "done" (``undone``: ``(date, session_id)`` of each mark_planned that
    hit a done session) puts each ladder back to that snapshot, when nothing
    moved it since. Loads, grades and measures are never touched here; the
    tested gate keeps an untested athlete out entirely. A failure is logged —
    the plan status and the completion log matter more."""
    from backend.engine import bw_progression as _bwp

    try:
        done_now = _played_sessions(after, done_only=True)
        for d, sid in undone:
            if any(k[0] == d and k[2] == sid for k in done_now):
                continue  # undone then marked again in the same call: still done
            _bwp.revert_session(state, f"{d}|{sid}")
        pending = _played_sessions(before, done_only=False)
        for key, (d, s) in done_now.items():
            if key not in pending or not d:
                continue
            items = _bwp.mark_done_items(s)
            if not items:
                continue
            phase = _bwp.phase_on(state, d)
            for item in items:
                _bwp.apply_bw_item(state, item, rating=None, date_value=str(d),
                                   session_key=f"{d}|{s.get('session_id') or ''}", phase=phase,
                                   archived_weeks=archived_weeks)
    except Exception:
        logger.warning("B413: ladder update on done without feedback failed", exc_info=True)


@router.post("/override", dependencies=[Depends(require_active_subscription)])
@serialized_by_user
def override(req: OverrideRequest, user_id: Optional[str] = Depends(get_user_id)):
    """Apply a day override (change a day's session by intent)."""
    state = load_state(user_id)
    assert_plan_not_paused(state)  # A223

    week_plan = req.week_plan
    if not week_plan:
        raise HTTPException(
            status_code=422,
            detail="week_plan is required — generate one from GET /api/week/{week_num} first",
        )
    # B371: stale copy → 409; read-time fields never saved.
    guard_client_plan(state, week_plan, req.base_revision, endpoint="override", user_id=user_id)

    # B257: past weeks are immutable. Reject any override targeting a week whose
    # Monday is before the current week's — set_availability would regenerate it
    # (generate_phase_week), and every other intent would mutate completed
    # sessions. Only explicit user edit may touch past weeks.
    _ws = week_plan.get("start_date")
    if _ws and is_past_week(_ws):
        raise HTTPException(
            status_code=422,
            detail="Cannot modify a past week — past sessions are immutable.",
        )

    # B96: pass gyms so override can check equipment compatibility
    equipment = state.get("equipment", {})
    gyms = equipment.get("gyms", [])
    # B413 (D1): the ladders' archived weeks, for the response view only (the
    # plan is saved before it is resolved) — a failed read falls back to the
    # recent weeks. Read first: the key status filters its range out of it.
    _ladder = _ladder_archive.for_plan(state, user_id, week_plan)
    # A315: the week's key debts before the override.
    _debts_before = _auto.debts_before(state, user_id, week_plan, req.today)

    # B366: only the adaptations THIS call appends are reported back.
    _n_adapt_before = len(week_plan.get("adaptations") or [])
    try:
        updated = apply_day_override(
            week_plan,
            intent=req.intent,
            location=req.location,
            reference_date=req.reference_date,
            slot=req.slot,
            phase_id=req.phase_id,
            target_date=req.target_date,
            gym_id=req.gym_id,
            gyms=gyms,
            session_index=req.session_index,
            whole_day=req.whole_day,
            # B360 — la falesia scelta nel dialog, non l'intent
            spot_id=req.spot_id,
            spot_name=req.spot_name,
            # B367 inputs; A301: accepted, no longer change the plan (alerts
            # are computed below by build_guard_warnings).
            prev_days=_prev_week_days(state, week_plan.get("start_date")),
            today=resolve_today(req.today),
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error("Override failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Override failed. Please try again.")

    # A315: an override that took a key session away → automatic re-schedule.
    updated, auto_reschedules = _auto.apply(state, user_id, updated, _debts_before, today=req.today)

    persist_week_plan(updated, state, user_id)

    # Auto-resolve all sessions so the frontend gets exercises inline.
    _auto_resolve(updated, state, user_id, _ladder.weeks)

    # A301: the override rewrites nothing around it — ``adjustments`` stays
    # in the contract and is always empty. ``guard_warnings`` are the alerts
    # of the week as it now stands; ``warnings`` (legacy strings) are the
    # override's own notes plus the alerts that involve the overridden day.
    adjustments: list = []
    warnings: list = []
    target_date = None
    target_slot = None
    whole = False
    for a in (updated.get("adaptations") or [])[_n_adapt_before:]:
        if a.get("type") == "day_override":
            adjustments.extend(a.get("adjustments") or [])
            warnings.extend(a.get("warnings") or [])
            target_date = a.get("target_date") or target_date
            target_slot = a.get("slot") or target_slot
            whole = bool(a.get("whole_day") or a.get("outdoor")) or whole
    guard_warnings = build_guard_warnings(state, updated, req.today, user_id=user_id)
    # Only the alerts that involve the overridden session (its slot; the whole
    # day for a whole-day / outdoor override) — not the other slot's.
    warnings.extend(messages_for(guard_warnings, target_date, None if whole else target_slot))

    # B371 review: the response is the same read-time view GET serves (the
    # stored plan stays raw).
    return {"week_plan": read_view(updated, state, _ladder.weeks, user_id=user_id), "adjustments": adjustments,
            "warnings": warnings, "guard_warnings": guard_warnings,
            # A294: sibling, never inside week_plan (nothing can persist it).
            "key_status": build_key_status(state, user_id, week_start=updated.get("start_date"),
                                           today=req.today),
            "auto_reschedules": auto_reschedules}


@router.get("/suggest-sessions")
def get_suggestions(target_date: str, location: str = "gym", user_id: Optional[str] = Depends(get_user_id)):
    """Suggest sessions to quick-add on a given date."""
    state = load_state(user_id)
    week_plan = state.get("current_week_plan")
    if not week_plan:
        raise HTTPException(
            status_code=422,
            detail="No current week plan — generate one from GET /api/week/0 first",
        )

    # Build session pool from macrocycle context if available
    session_pool = None
    macrocycle = state.get("macrocycle")
    if macrocycle:
        snapshot = week_plan.get("profile_snapshot") or {}
        phase_id = snapshot.get("phase_id", "base")
        from backend.engine.macrocycle_v1 import _build_session_pool
        session_pool = _build_session_pool(phase_id)

    try:
        suggestions = suggest_sessions(
            week_plan,
            target_date,
            location,
            session_pool=session_pool,
        )
    except Exception as e:
        logger.error("Suggestion failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Suggestion failed. Please try again.")

    # Enrich suggestions with human-readable names and equipment info
    for s in suggestions:
        s["session_name"] = _session_display_name(s["session_id"])
        path = REPO_ROOT / SESSIONS_DIR / f"{s['session_id']}.json"
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                s["required_equipment"] = data.get("required_equipment", [])
            except Exception:
                s["required_equipment"] = []
        else:
            s["required_equipment"] = []

    # Build supplementary sessions list (phase-agnostic, filtered by location/equipment)
    supplementary = _get_supplementary_sessions(location)

    return {"suggestions": suggestions, "supplementary": supplementary}


@router.post("/quick-add", dependencies=[Depends(require_active_subscription)])
@serialized_by_user
def quick_add(req: QuickAddRequest, user_id: Optional[str] = Depends(get_user_id)):
    """Add an extra session to a day without replacing existing ones.

    A340: ``dry_run`` runs the same code and saves nothing."""
    state = load_state(user_id)
    assert_plan_not_paused(state)  # A223

    week_plan = req.week_plan
    if not week_plan:
        raise HTTPException(
            status_code=422,
            detail="week_plan is required — generate one from GET /api/week/{week_num} first",
        )
    # B371: stale copy → 409; read-time fields never saved. A dry run (A340)
    # writes nothing: like /events, it is cleaned and never refused.
    if req.dry_run:
        strip_derived(week_plan, stored_plan_for(state, week_plan.get("start_date")))
    else:
        guard_client_plan(state, week_plan, req.base_revision, endpoint="quick-add", user_id=user_id)

    try:
        updated, warnings, adjustments = apply_day_add(
            week_plan,
            session_id=req.session_id,
            target_date=req.target_date,
            slot=req.slot,
            location=req.location,
            phase_id=req.phase_id,
            gym_id=req.gym_id,
            force=req.force,  # A301: compatibility no-op — every quick-add is applied
            # B287/R-5: trailing days of the preceding week, so the Sunday→Monday
            # finger gap is checked instead of the scan starting blind at Monday.
            prev_days=_prev_week_days(state, week_plan.get("start_date")),
            # B367: days before the athlete's today are frozen (A294 review fix,
            # until now applied to /events only).
            today=resolve_today(req.today),
            # A301 review: the same state the response's guard_warnings read.
            state=state,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error("Quick-add failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Quick-add failed. Please try again.")

    persist_week_plan(updated, state, user_id, save=not req.dry_run)

    # B413: the response view only (saved above).
    _ladder = _ladder_archive.for_plan(state, user_id, updated)
    _auto_resolve(updated, state, user_id, _ladder.weeks)

    # A301: nothing is rewritten after a quick-add — `adjustments` is always
    # empty (kept for the contract); `guard_warnings` are the week's alerts.
    return {"week_plan": read_view(updated, state, _ladder.weeks, user_id=user_id), "warnings": warnings, "adjustments": adjustments,
            "guard_warnings": build_guard_warnings(state, updated, req.today, user_id=user_id),
            "week_guard_warnings": build_week_guard_warnings(state, updated, req.today, user_id=user_id),
            "key_status": build_key_status(state, user_id, week_start=updated.get("start_date"),
                                           today=req.today)}


@router.post("/events", dependencies=[Depends(require_active_subscription)])
@serialized_by_user
def events(req: EventsRequest, user_id: Optional[str] = Depends(get_user_id)):
    """Apply a list of events (move, mark_done, mark_skipped, etc.) to a week plan."""
    state = load_state(user_id)
    assert_plan_not_paused(state)  # A223 — no week-plan mutation while paused

    week_plan = req.week_plan
    if not week_plan:
        raise HTTPException(
            status_code=422,
            detail="week_plan is required — generate one from GET /api/week/{week_num} first",
        )

    # B367: retired event types are refused up front, whatever the week.
    _retired = sorted({ev.get("event_type") for ev in req.events} & RETIRED_EVENT_TYPES)
    if _retired:
        raise HTTPException(status_code=422, detail=RETIRED_SET_AVAILABILITY)

    # B371: a write on a stale copy → 409, and the read-time fields never
    # reach the save. A dry run writes nothing: it is never refused (it only
    # answers "what would happen"), it is only cleaned.
    if req.dry_run:
        strip_derived(week_plan, stored_plan_for(state, week_plan.get("start_date")))
    else:
        guard_client_plan(state, week_plan, req.base_revision, endpoint="events", user_id=user_id)

    # B287/R-2: /override has carried the B257 past-week guard since B257, but
    # /events never did — and `set_availability` is reachable from BOTH (it is
    # the only event type that calls generate_phase_week). Applied to the
    # client-supplied start_date, exactly like /override.
    #
    # Scoped to regenerating event types on purpose: a blanket guard would also
    # reject mark_done/mark_skipped on a past week, which the UI still renders
    # and allows whenever a saved plan exists (week/page.tsx — past_week_unavailable
    # is only set when there is NO saved plan). Retroactively ticking a session
    # you forgot to mark is explicit user edit, the one exception the
    # immutability pillar allows. Regeneration is not.
    _ws = week_plan.get("start_date")
    if _ws and is_past_week(_ws) and any(
        ev.get("event_type") in _REGENERATING_EVENT_TYPES for ev in req.events
    ):
        raise HTTPException(
            status_code=422,
            detail="Cannot modify a past week — past sessions are immutable.",
        )

    availability = state.get("availability")
    planning_prefs = state.get("planning_prefs")
    gyms = (state.get("equipment") or {}).get("gyms")
    # B283: enrich with catalog display fields (name/cues/video/load_model) so
    # the week-plan slot that add_custom_session copies carries what the real
    # guided player renders. Read-path only; replanner_v1 logic untouched.
    from backend.api.routers.custom_session import enrich_custom_sessions_for_play
    raw_customs = list(state.get("custom_sessions") or [])
    if req.dry_run and req.custom_session_payload:
        # A294: a custom that does not exist yet (builder / coach preview).
        preview = dict(req.custom_session_payload)
        preview.setdefault("id", "preview")
        raw_customs = [c for c in raw_customs if c.get("id") != preview["id"]] + [preview]
    custom_sessions = enrich_custom_sessions_for_play(raw_customs)

    # B413 (D1): a custom marked here keeps the prescription of the read-time
    # view — computed on the ladders' archived weeks, read first so the key
    # status of this request filters its range out of the same read. A failed
    # read answers 503 before anything is written. The dry run reads nothing
    # of the ladders (it writes nothing and shows no ladder dose).
    _ladder = (_ladder_archive.NOT_NEEDED if req.dry_run
               else _ladder_archive.for_plan(state, user_id, week_plan, write=True))

    # A294: dry run — the events go through the same apply_events on a COPY;
    # nothing below (outdoor store, outdoor log, closed loop, completion log,
    # persist) runs, and the caller's events are not mutated.
    # A315: the week's key debts before the events (None → nothing automatic).
    _debts_before = _auto.debts_before(state, user_id, week_plan, req.today)

    if req.dry_run:
        try:
            res = build_key_conflicts(
                state, user_id, plan=deepcopy(week_plan), events=deepcopy(req.events),
                custom_sessions=custom_sessions, today=req.today,
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        except Exception as e:
            logger.error("Events dry run failed: %s", e, exc_info=True)
            raise HTTPException(status_code=500, detail="Events dry run failed. Please try again.")
        # A315: what a real call would re-schedule automatically. A340: and the
        # week as that call would leave it — the copy brings its own exercises
        # and alerts, and may give back a key the events took.
        after_auto, would_auto = _auto.apply(
            state, user_id, res["week_plan"], _debts_before, today=req.today, custom_sessions=custom_sessions)
        auto_view = {}
        if would_auto:
            _auto_resolve(after_auto, state, user_id)
            auto_view["after_auto"] = {
                "week_plan": after_auto,
                "guard_warnings": build_guard_warnings(state, after_auto, req.today, user_id=user_id),
                "week_guard_warnings": build_week_guard_warnings(state, after_auto, req.today, user_id=user_id),
                "key_status": build_key_status(_auto.state_with_plan(state, after_auto), user_id,
                                               week_start=after_auto.get("start_date"), today=req.today),
            }
        return {
            "dry_run": True,
            "week_plan": res["week_plan"],
            "adjustments": res["adjustments"],
            "key_status": res["key_status"],
            "key_conflicts": res["key_conflicts"],
            # A301: the alerts of the week after the events, and the ones the
            # events ADD to it.
            "guard_warnings": build_guard_warnings(state, res["week_plan"], req.today, user_id=user_id),
            "week_guard_warnings": build_week_guard_warnings(state, res["week_plan"], req.today, user_id=user_id),
            "added_guard_warnings": res.get("added_guard_warnings") or [],
            "would_auto_reschedule": would_auto,
            **auto_view,
        }

    # For complete_outdoor events, compute the day's outdoor load score from
    # the JSONL/DB log. B341: a day can hold more than one crag — sum every
    # entry logged for that date, not just the last one (previously
    # `matching[-1]`, which on a multi-crag day silently dropped every crag
    # but one, in no guaranteed order).
    for ev in req.events:
        if ev.get("event_type") == "complete_outdoor" and ev.get("date"):
            outdoor_sessions = load_outdoor_sessions(user_id, since_date=ev["date"])
            matching = [s for s in outdoor_sessions if s.get("date") == ev["date"]]
            if matching:
                ev["outdoor_load_score"] = sum(compute_outdoor_load_score(s) for s in matching)

    _n_adapt_before = len(week_plan.get("adaptations") or [])
    # B371 review: the plan as the client saw it (raw rows after the guard) —
    # a custom marked done/skipped below keeps the prescription of that view.
    _before_events = deepcopy(week_plan)
    # B367: what each undo (mark_planned) un-skips, read on the plan BEFORE the
    # events — the UI sends the stub's id (regeneration_easy), while the skip
    # was logged under the id of the session that was skipped.
    _undo_skipped_ids: dict = {}
    # B413 (D3): the done sessions each undo hits — their ladders go back.
    _undone: list = []
    for _i, _ev in enumerate(req.events):
        if _ev.get("event_type") != "mark_planned" or not _ev.get("date"):
            continue
        _day = next((d for w in week_plan.get("weeks") or [] for d in w.get("days") or []
                     if d.get("date") == _ev.get("date")), None)
        _t = undo_target(_day, session_ref=_ev.get("session_ref"), slot=_ev.get("slot")) if _day else None
        if _t is not None and _t.get("status") == "skipped" and _t.get("skipped_session_id"):
            _undo_skipped_ids[_i] = _t["skipped_session_id"]
        if _t is not None and _t.get("status") == "done" and _t.get("session_id"):
            _undone.append((_ev["date"], _t["session_id"]))
    try:
        updated = apply_events(
            week_plan,
            req.events,
            availability=availability,
            planning_prefs=planning_prefs,
            gyms=gyms,
            custom_sessions=custom_sessions,
            # A294 inputs; A301: accepted, they no longer change the plan
            # (the guard alerts are computed below by build_guard_warnings).
            prev_days=_prev_week_days(state, week_plan.get("start_date")),
            today=resolve_today(req.today),
            # B414 (A319-CHANGE-GYM): "change location → home" checks the
            # athlete's saved home kit (the app never sends one in the event).
            home_equipment=(state.get("equipment") or {}).get("home"),
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error("Events application failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Events application failed. Please try again.")

    # B413 (D2): an engine session marked done here keeps the prescription GET
    # served — the server's resolution of the stored week before the events
    # (the client's copy of ``resolved`` may be older), on the state before
    # anything below changes it. Written next to the custom freeze.
    _frozen = compute_played_resolved(
        updated, stored_plan_for(state, week_plan.get("start_date")) or _before_events, state,
        user_id=user_id, archived_weeks=_ladder.weeks,
    )

    # B403: undo_outdoor un-ticks the plan day and NEVER deletes the logged
    # routes. It used to delete the day's outdoor log "so re-logging doesn't
    # produce duplicates" — a one-tap "Undo completion" then erased a whole crag
    # day (2026-10-24, Daniele's 17/10: three routes and their notes). Both
    # reasons are gone: a re-log upserts on (user, date, crag) since B341, and
    # "Log routes" opens the existing log in edit mode. Deleting a log is an
    # explicit DELETE /api/outdoor/log/{date}, behind its own confirmation.

    # --- B116: Persistent outdoor log in user_state ---
    outdoor_log = state.setdefault("outdoor_log", [])
    for ev in req.events:
        evt = ev.get("event_type")
        ev_date = ev.get("date")
        if evt == "complete_outdoor" and ev_date:
            # Find day in updated plan to grab spot details
            day = next(
                (d for w in updated.get("weeks", []) for d in w.get("days", []) if d.get("date") == ev_date),
                None,
            )
            entry = {
                "date": ev_date,
                "spot_name": (day or {}).get("outdoor_spot_name", ev.get("spot_name", "")),
                "spot_id": (day or {}).get("outdoor_spot_id", ev.get("spot_id", "")),
                "discipline": (day or {}).get("outdoor_discipline", ev.get("discipline", "both")),
                "load_score": ev.get("outdoor_load_score", 0),
                "completed_at": datetime.now(timezone.utc).isoformat(),
            }
            # B329: one bookkeeping entry per date, same invariant B277 gave the
            # /api/outdoor/log path. Without this, a day completed through both
            # routes (finish an active session, then a complete_outdoor event —
            # or a double tap) left two rows for one day, double-counting its
            # load for anything that sums this list. Also clears historical
            # duplicates for the date being written.
            outdoor_log[:] = [e for e in outdoor_log if e.get("date") != ev_date]
            outdoor_log.append(entry)
        elif evt == "undo_outdoor" and ev_date:
            state["outdoor_log"] = [e for e in outdoor_log if e.get("date") != ev_date]

    # --- B346: feed the closed loop from the path users actually take ---
    #
    # `apply_day_result_to_user_state` is the only writer of `stimulus_recency`
    # and `fatigue_proxy`, and its single call site sat behind
    # `if req.resolved_day` in POST /api/feedback — a field no client has ever
    # sent. Both dicts were therefore `{}` in production after 98 completed
    # sessions, and the "Nd since last" row of the weekly report never rendered.
    #
    # mark_done / mark_skipped is the path that does run. We rebuild a
    # single-session `resolved_day` from the plan we just updated, rather than
    # passing the whole day: a day can hold two sessions and marking one of
    # them done says nothing about the other.
    for ev in req.events:
        evt = ev.get("event_type")
        ev_date = ev.get("date")
        if evt not in ("mark_done", "mark_skipped") or not ev_date:
            continue
        day = next(
            (d for w in updated.get("weeks", []) for d in w.get("days", []) if d.get("date") == ev_date),
            None,
        )
        if not day:
            continue
        marked = [
            s for s in (day.get("sessions") or [])
            if _session_matches(s, session_ref=ev.get("session_ref"), slot=ev.get("slot"))
        ]
        if not marked:
            continue
        try:
            state = apply_day_result_to_user_state(
                state,
                resolved_day={"date": ev_date, "sessions": marked},
                status="done" if evt == "mark_done" else "skipped",
            )
        except Exception:
            # Never fail a completion because a derived counter could not be
            # updated — the plan status and the completion log matter more.
            logger.warning("closed-loop update failed for %s on %s", evt, ev_date, exc_info=True)

    # --- B117: Persistent session completion log ---
    completion_log = state.setdefault("session_completion_log", [])

    def _logged_session_id(ev: dict) -> str:
        """A294: the event's session_ref, else the id of the session the event
        actually hit (a slot-only event used to log '' — the key-session
        status could not tell what was skipped)."""
        if ev.get("session_ref"):
            return ev["session_ref"]
        day = next(
            (d for w in updated.get("weeks", []) for d in w.get("days", []) if d.get("date") == ev.get("date")),
            None,
        )
        for s in (day or {}).get("sessions") or []:
            if ev.get("slot") and s.get("slot") != ev.get("slot"):
                continue
            if ev.get("event_type") == "mark_skipped" and s.get("skipped_session_id"):
                return s["skipped_session_id"]
            if ev.get("event_type") == "mark_done" and s.get("status") == "done":
                return s.get("session_id") or ""
        return ""

    for _ev_i, ev in enumerate(req.events):
        evt = ev.get("event_type")
        ev_date = ev.get("date")
        if evt == "mark_done" and ev_date:
            completion_log.append({
                "date": ev_date,
                "session_id": _logged_session_id(ev),
                "status": "done",
                "completed_at": datetime.now(timezone.utc).isoformat(),
            })
        elif evt == "mark_skipped" and ev_date:
            completion_log.append({
                "date": ev_date,
                "session_id": _logged_session_id(ev),
                "status": "skipped",
                "completed_at": datetime.now(timezone.utc).isoformat(),
            })
        elif evt == "mark_planned" and ev_date:
            # Undo: remove matching entry
            ref = ev.get("session_ref", "")
            # B367: undoing a skip also drops the "skipped" entry logged under
            # the skipped session's id (it used to stay, orphaned).
            unskipped = _undo_skipped_ids.get(_ev_i)
            state["session_completion_log"] = [
                e for e in completion_log
                if not (e.get("date") == ev_date and (
                    e.get("session_id") == ref
                    or (unskipped and e.get("session_id") == unskipped and e.get("status") == "skipped")
                ))
            ]
            completion_log = state["session_completion_log"]

    # A315: a key requirement the events made owe more → its validated
    # proposal is applied now (declared in the response, undoable).
    updated, auto_reschedules = _auto.apply(state, user_id, updated, _debts_before, today=req.today,
                                            custom_sessions=custom_sessions)

    freeze_played_customs(updated, _before_events, state, _ladder.weeks)
    write_played_resolved(updated, _frozen)
    # B413 (D3): done without feedback = "ok" on the ladders; undo reverts.
    _ladders_on_done_without_feedback(state, updated, _before_events, _undone, _ladder.weeks)
    persist_week_plan(updated, state, user_id)

    # Auto-resolve all sessions so the frontend gets exercises inline
    _auto_resolve(updated, state, user_id, _ladder.weeks)

    # A294: what a reconcile rewrote in THIS call — A301: nothing any more, so
    # always empty (kept for the contract; a legacy plan may still carry old
    # "reconcile" records). The guard alerts and the key status are siblings
    # of week_plan.
    adjustments: list = []
    # A301 review: the notes of THIS call's events (a change of gym that lost
    # the finger session says so — nothing compensates it any more).
    warnings: list = []
    for a in (updated.get("adaptations") or [])[_n_adapt_before:]:
        if a.get("type") == "reconcile":
            adjustments.extend(a.get("adjustments") or [])
        elif a.get("type") == "change_gym":
            warnings.extend(a.get("warnings") or [])
    return {
        "week_plan": read_view(updated, state, _ladder.weeks, user_id=user_id),
        "adjustments": adjustments,
        "warnings": warnings,
        "guard_warnings": build_guard_warnings(state, updated, req.today, user_id=user_id),
        "week_guard_warnings": build_week_guard_warnings(state, updated, req.today, user_id=user_id),
        "key_status": build_key_status(state, user_id, week_start=updated.get("start_date"), today=req.today),
        "auto_reschedules": auto_reschedules,
    }

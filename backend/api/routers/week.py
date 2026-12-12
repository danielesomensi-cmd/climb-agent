"""Week router — generate a week plan from macrocycle context."""

from __future__ import annotations

import logging
import os
from copy import deepcopy
from datetime import datetime, timedelta
from typing import Iterable, Optional

from fastapi import APIRouter, Depends, HTTPException

from backend.api.deps import (
    REPO_ROOT,
    STALE_KEY,
    current_phase_and_week,
    get_user_id,
    is_past_week,
    load_state,
    read_archived_week,
    save_state,
    week_num_to_phase_context,
)
from backend.api import ladder_archive as _ladder_archive
from backend.api.models import TestReminderResponse
from backend.engine.session_duration import plausible_duration
from backend.engine.bw_ladders import RETEST_ARCHIVE_LOOKBACK_D
from backend.engine.macrocycle_v1 import compute_pretrip_dates, compute_taper_windows
from backend.engine.cues import get_session_cue
from backend.engine.planner_v2 import (
    allowed_locations_for,
    generate_phase_week,
    should_show_test_reminder,
)
from backend.engine.replanner_v1 import regenerate_preserving_completed
from backend.engine import complementary_v1 as _complementary
from backend.engine.resolve_session import resolve_session
from backend.engine.target_refresh import refresh_edited_session_targets
from backend.engine.weekly_override import merge_override_into_availability
from backend.engine import retest_policy as _retest_policy
from backend.engine import anchored_load as _anchored
from backend.engine import cardio_log as _cardio_log

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/week", tags=["week"])

SESSIONS_DIR = "backend/catalog/sessions/v1"
TEMPLATES_DIR = "backend/catalog/templates/v1"
EXERCISES_PATH = "backend/catalog/exercises/v1/exercises.json"


# A281: roles that ARE training volume, and therefore what a taper scales.
#
# Everything else — warmup, cooldown, prehab, activation, recovery — is left
# alone: cutting the warmup during a high-intensity taper week is the opposite
# of what it needs, and prehab is what keeps the athlete healthy while the hard
# work continues.
#
# Note this is an allow-list, not a deny-list, and that matters: `max_hang_7s`
# carries `role: ["main", "test"]`, so denying "test" would have exempted max
# hangs from the taper entirely — precisely the work that most needs tapering.
# A genuine TEST SESSION is excluded at the session level instead (its protocol
# is fixed; scaling its sets would silently invalidate the measurement).
_TAPER_TRAINING_ROLES = frozenset({"main", "accessory", "conditioning", "technique"})


def _apply_taper_volume(resolved: dict, multiplier: float, *, is_test_session: bool = False) -> None:
    """Scale the SETS of training work in a resolved session, in place.

    Bosquet et al. 2007: the taper that works removes 41-60% of the volume and
    leaves intensity and frequency alone. Sets are the only volume lever the
    engine has — loads and grades come from the athlete's own baselines and are
    deliberately untouched here.

    Never drops below one set: a session that reaches zero sets is not a taper,
    it is a missing session, and frequency is exactly what a taper must hold.

    Idempotent by construction: `resolve_session` rebuilds every instance from
    the catalog on each call, so this always scales the catalog value and never
    compounds on an already-scaled one.
    """
    if is_test_session:
        return

    from backend.engine.progression_v1 import _load_catalog_cache

    catalog = _load_catalog_cache()
    for inst in (resolved or {}).get("resolved_session", {}).get("exercise_instances", []):
        if inst.get("source") == "user_added":
            continue  # the athlete put it there on purpose
        entry = catalog.get(str(inst.get("exercise_id") or "")) or {}
        roles = entry.get("role") or []
        if isinstance(roles, str):
            roles = [roles]
        # Unknown exercise (no catalog entry) → treat as training work: a
        # session is tapered as a whole, and silently skipping an unrecognised
        # exercise would leave a full-volume block inside a taper week.
        if roles and not (set(roles) & _TAPER_TRAINING_ROLES):
            continue
        prescription = inst.get("prescription")
        if not isinstance(prescription, dict):
            continue
        sets = prescription.get("sets")
        if not isinstance(sets, int) or sets <= 1:
            continue
        prescription["sets"] = max(1, round(sets * multiplier))
        prescription["taper_scaled_from"] = sets


def _auto_resolve(week_plan: dict, state: dict, user_id: Optional[str] = None, phase: Optional[str] = None,
                  archived_weeks: Optional[dict] = None, stop_after: Optional[Iterable[tuple]] = None) -> None:
    """Resolve all sessions in a week plan inline.

    B413 (D1): ``archived_weeks`` — the cold-store weeks of the ladder history
    window (``backend.api.ladder_archive``), passed to the resolver's
    bodyweight ladder stage. None = the hot weeks only.

    B413 (D2): ``stop_after`` — ``(date, slot, session_id)`` keys; the walk
    stops once every one of them has been passed (the prescription freeze needs
    the sessions up to the one being played: B268 recency only flows from
    earlier days, so the sessions after it change nothing). None = the whole
    week, exactly as before.

    Preserves user-added exercises (source: "user_added") that were appended
    via POST /api/session/add-exercise — they are re-appended after the
    deterministic resolution so they survive cache round-trips.

    B120: completed/skipped sessions with cached resolved data are never
    re-resolved — this protects past sessions from device-switch corruption.
    """
    # B268: exercise_ids planned on EARLIER days this week, fed into the
    # resolver as recency so a session repeated on a later day varies.
    planned_recent: list = []
    # B413 (D2): the keys still to pass before the walk may stop.
    remaining = set(stop_after) if stop_after is not None else None
    for week_block in week_plan.get("weeks", []):
        for day_entry in week_block.get("days", []):
            day_ex_ids: list = []  # B268: this day's resolved exercise_ids
            for session_entry in day_entry.get("sessions", []):
                if remaining is not None and not remaining:
                    return
                if remaining is not None:
                    remaining.discard((day_entry.get("date"), session_entry.get("slot"),
                                       session_entry.get("session_id")))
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

                # Collect user-added exercises before re-resolving
                prev_resolved = session_entry.get("resolved") or {}
                prev_rs = prev_resolved.get("resolved_session", {})
                user_added = [
                    inst for inst in prev_rs.get("exercise_instances", [])
                    if inst.get("source") == "user_added"
                ]

                if not full_path.exists():
                    logger.warning(
                        "Session %r not found in catalog, skipping resolution",
                        session_id,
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
                        repo_root=str(REPO_ROOT),
                        session_path=session_path,
                        templates_dir=TEMPLATES_DIR,
                        exercises_path=EXERCISES_PATH,
                        out_path="",
                        user_state_override=resolve_state,
                        write_output=False,
                        user_id=user_id,
                        phase=phase,
                        extra_recent_ex_ids=planned_recent,  # B268
                        week_plan=week_plan,  # A290: structural A/B + heavy-slot rank
                        archived_weeks=archived_weeks,  # B413 (D1)
                    )
                    # Re-append user-added exercises
                    if user_added:
                        rs = resolved.get("resolved_session", {})
                        rs.setdefault("exercise_instances", []).extend(user_added)
                    # A281: taper the volume of the session we just resolved.
                    # Safe here because this loop already skips done/skipped and
                    # user-edited sessions, so a past or hand-edited session is
                    # never touched — the immutability pillar holds without any
                    # extra guard.
                    _taper_mult = day_entry.get("taper_volume_multiplier")
                    if isinstance(_taper_mult, (int, float)) and 0 < _taper_mult < 1:
                        _apply_taper_volume(
                            resolved,
                            float(_taper_mult),
                            is_test_session=bool((session_entry.get("tags") or {}).get("test"))
                            or session_id.startswith("test_"),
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
                    # A245 E-3 (B17): `resolved=None` alone is ambiguous — it is
                    # indistinguishable from "no compatible exercise for this
                    # user's equipment", so the client rendered a silent empty
                    # session card either way. Mark the failure explicitly so a
                    # transient error can be surfaced (and retried) instead of
                    # looking like a legitimately empty session.
                    session_entry["resolve_error"] = True
            # B268: a day's exercises become recency for subsequent days only
            planned_recent.extend(day_ex_ids)


def _with_custom_anchored_loads(week_plan: dict, state: dict, archived_weeks: Optional[dict] = None) -> dict:
    """B364: a copy of ``week_plan`` where every not-yet-played custom /
    generated session carries the anchored loads of its own day
    (``anchored_load.resolve_custom_exercises``). Done and skipped sessions are
    returned exactly as stored (immutability); the stored plan is untouched.
    ``archived_weeks``: the ladders' cold-store weeks (B413, D1)."""
    from backend.engine.anchored_load import resolve_custom_exercises
    from backend.engine.bw_progression import attach_technique_measures, resolve_custom_ladder_rows
    from backend.engine.measured_feedback import attach_measure_fields
    from backend.api.routers.custom_session import (
        _fill_rest_default, _load_exercises_catalog, attach_limit_targets,
        attach_session_notes, template_rows_for_slot,
    )

    catalog = _load_exercises_catalog()
    out = deepcopy(week_plan)
    for week_block in out.get("weeks") or []:
        for day_entry in week_block.get("days") or []:
            day = day_entry.get("date")
            if not day:
                continue
            for session_entry in day_entry.get("sessions") or []:
                sid = str(session_entry.get("session_id") or "")
                if not (session_entry.get("is_custom") or sid.startswith("custom_")):
                    continue
                if session_entry.get("status") in ("done", "skipped"):
                    continue
                if session_entry.get("exercises"):
                    session_entry["exercises"] = resolve_custom_exercises(
                        state, session_entry["exercises"], day,
                    )
                    # A298: ladder rows (progress_mode 'ladder') get the dose
                    # of the athlete's level; feet / falls drills their measure.
                    session_entry["exercises"] = resolve_custom_ladder_rows(
                        state, session_entry["exercises"], day, archived_weeks,
                    )
                    session_entry["exercises"] = attach_technique_measures(
                        state, session_entry["exercises"], day,
                    )
                    # A295: which measure the player may ask for, and the
                    # double-progression target of the day.
                    session_entry["exercises"] = attach_measure_fields(
                        state, session_entry["exercises"], day,
                    )
                    # A299: limit-family rows get the limit target of their
                    # own day — the same read as GET custom ?date= — so the
                    # guided player shows the problem logger on custom /
                    # adhoc sessions too. Computed at read, never stored.
                    session_entry["exercises"] = attach_limit_targets(
                        state, session_entry["exercises"], day,
                    )
                    # A336: the row's own note (the coach's target) apart from
                    # the catalog text, for the player. Computed at read.
                    # D289-fix: decided from the stored template (the slot's
                    # copy carries the catalog default of the day it was
                    # added, which may be an old one by now).
                    session_entry["exercises"] = attach_session_notes(
                        session_entry["exercises"], catalog,
                        template_rows_for_slot(state, session_entry),
                    )
                    # B370: slots copied before the rest default existed carry
                    # a null rest — the player showed no rest timer.
                    for ex in session_entry["exercises"]:
                        _fill_rest_default(ex, catalog)
                        # A316: heart-rate band of the catalog exercise, at read.
                        _hr = (catalog.get(ex.get("exercise_id") or "") or {}).get("hr_target")
                        if _hr:
                            ex["hr_target"] = dict(_hr)
                        # A332: the treadmill settings the row asks for, at read.
                        _cardio = _cardio_log.log_fields(catalog.get(ex.get("exercise_id") or ""))
                        if _cardio:
                            ex[_cardio_log.CATALOG_KEY] = _cardio
    return out


def _played_without_resolved(week_plan: dict) -> list:
    """B375: positions ``(week_idx, day_idx, session_idx, session_id)`` of the
    done/skipped sessions that carry no ``resolved`` yet.

    Must be taken BEFORE :func:`_auto_resolve`: on a cache hit ``week_plan`` is
    the very object stored in ``state['week_plans']``, so once the resolver has
    filled it there is nothing left to compare against.
    """
    out: list = []
    for wb_idx, week_block in enumerate(week_plan.get("weeks") or []):
        for d_idx, day_entry in enumerate(week_block.get("days") or []):
            for s_idx, session_entry in enumerate(day_entry.get("sessions") or []):
                if (
                    session_entry.get("status") in ("done", "skipped")
                    and not session_entry.get("resolved")
                ):
                    out.append((wb_idx, d_idx, s_idx, session_entry.get("session_id")))
    return out


def _resolvable_targets(week_plan: dict, targets: list) -> list:
    """B399: the *targets* (from :func:`_played_without_resolved`) whose
    session :func:`_auto_resolve` actually resolved.

    A played custom / generated session has no catalog template: the resolver
    leaves its ``resolved`` at None and :func:`_cache_completed_resolved` skips
    it — yet every read reloaded the whole state under the user lock just to
    write nothing. These are exactly the source-side checks of
    ``_cache_completed_resolved`` (same session_id, a ``resolved`` to copy);
    the stored-side checks still run on the freshly loaded state, under the
    lock, in :func:`_persist_played_resolved`.
    """
    out: list = []
    for wb_idx, d_idx, s_idx, session_id in targets:
        try:
            src = week_plan["weeks"][wb_idx]["days"][d_idx]["sessions"][s_idx]
        except (KeyError, IndexError, TypeError):
            continue
        if src.get("session_id") == session_id and src.get("resolved"):
            out.append((wb_idx, d_idx, s_idx, session_id))
    return out


def _cache_completed_resolved(
    week_plan: dict,
    state: dict,
    week_start_key: str,
    is_current_week: bool,
    targets: Optional[list] = None,
) -> bool:
    """B120: persist resolved data for done/skipped sessions into the cached plan.

    This ensures that completed sessions keep their resolved exercises across
    cache roundtrips — protecting them from re-resolution with changed state
    (e.g. after a finger_training_device switch).

    B375: *targets* (from :func:`_played_without_resolved`) restricts the copy
    to the sessions that lacked ``resolved`` before this read. ``state`` must
    not share its cached plan with ``week_plan`` — the caller passes a freshly
    loaded state, otherwise the "cached lacks resolved" test is always false
    (the pre-B375 bug: nothing was ever persisted). A target is copied only if
    the stored session is still the same one (same session_id) and still
    done/skipped; only ``resolved`` is written, nothing else of the session.

    Returns True if state was modified (caller should save).
    """
    cached = (state.get("week_plans") or {}).get(week_start_key)
    if not cached:
        return False
    if targets is None:
        targets = [
            (wb, d, s, sess.get("session_id"))
            for wb, block in enumerate(week_plan.get("weeks") or [])
            for d, day in enumerate(block.get("days") or [])
            for s, sess in enumerate(day.get("sessions") or [])
            if sess.get("status") in ("done", "skipped")
        ]

    dirty = False
    for wb_idx, d_idx, s_idx, session_id in targets:
        try:
            src = week_plan["weeks"][wb_idx]["days"][d_idx]["sessions"][s_idx]
            dst = cached["weeks"][wb_idx]["days"][d_idx]["sessions"][s_idx]
        except (KeyError, IndexError, TypeError):
            continue
        if (
            src.get("session_id") != session_id
            or dst.get("session_id") != session_id
            or dst.get("status") not in ("done", "skipped")
            or not src.get("resolved")
            or dst.get("resolved")
        ):
            continue
        dst["resolved"] = deepcopy(src["resolved"])
        dirty = True

    if dirty and is_current_week:
        state["current_week_plan"] = cached

    return dirty


def _persist_played_resolved(
    week_plan: dict,
    targets: list,
    week_start_key: str,
    is_current_week: bool,
    user_id: Optional[str],
) -> None:
    """B375: write the ``resolved`` of the played sessions that had none.

    Reloads the state under the user's write lock and patches only those
    sessions, so a write that landed while this GET was resolving (feedback,
    done/skip, replan) is never overwritten by the state this GET loaded —
    and the planned sessions' read-time resolution is never persisted. A
    failure is logged: the plan is served either way and the next read retries.
    """
    from backend.api.plan_revision import user_write_lock

    try:
        with user_write_lock(user_id):
            fresh = load_state(user_id)
            if _cache_completed_resolved(
                week_plan, fresh, week_start_key, is_current_week, targets=targets
            ):
                save_state(fresh, user_id)
    except Exception:
        logger.warning(
            "B375: caching resolved of played sessions failed for week %s",
            week_start_key, exc_info=True,
        )


def _attach_feedback(week_plan: dict, feedback_log: list) -> None:
    """Attach feedback_summary + exercise_feedback from feedback_log to matching sessions (B32/B35).

    B192: only attach to sessions with status=='done'. feedback_log is genuinely
    append-only, so without this gate an undone session (status cleared by
    mark_planned) would silently re-hydrate feedback_summary / exercise_feedback /
    session_duration_seconds on the next GET, defeating the pop in mark_planned.
    """
    if not feedback_log:
        return
    # Index by (date, session_id) for O(1) lookup
    fb_index = {(fb["date"], fb["session_id"]): fb for fb in feedback_log if fb.get("session_id") != "unknown"}
    for week_block in week_plan.get("weeks", []):
        for day_entry in week_block.get("days", []):
            day_date = day_entry.get("date", "")
            for session_entry in day_entry.get("sessions", []):
                if session_entry.get("status") != "done":
                    continue
                key = (day_date, session_entry.get("session_id", ""))
                fb = fb_index.get(key)
                if fb:
                    # A295: difficulty is optional (unrated / low coverage).
                    if fb.get("difficulty"):
                        session_entry["feedback_summary"] = fb["difficulty"]
                    if fb.get("exercise_feedback"):
                        session_entry["exercise_feedback"] = fb["exercise_feedback"]
                    # A325: only a plausible duration is a measure.
                    if plausible_duration(fb.get("session_duration_seconds")) is not None:
                        session_entry["session_duration_seconds"] = fb["session_duration_seconds"]


def _attach_process_cues(week_plan: dict, user_id: str) -> None:
    """A141: attach a deterministic process cue to each session entry."""
    repo_root = str(REPO_ROOT)
    all_days: list[dict] = []
    for week_block in week_plan.get("weeks", []):
        all_days.extend(week_block.get("days", []))

    for i, day_entry in enumerate(all_days):
        day_date = day_entry.get("date", "")
        # Check if next day is a rest day (no sessions)
        next_is_rest = False
        if i + 1 < len(all_days):
            next_sessions = all_days[i + 1].get("sessions", [])
            next_is_rest = len(next_sessions) == 0

        for session_entry in day_entry.get("sessions", []):
            session_id = session_entry.get("session_id", "")
            cue = get_session_cue(
                session_template_id=session_id,
                date_str=day_date,
                user_id=user_id,
                repo_root=repo_root,
                next_day_is_rest=next_is_rest,
            )
            if cue:
                session_entry["process_cue"] = cue


def _current_week_num(macrocycle: dict) -> int:
    """Compute the 1-based absolute week number for today."""
    pi, wi = current_phase_and_week(macrocycle)
    phases = macrocycle.get("phases") or []
    cumulative = sum(p.get("duration_weeks", 1) for p in phases[:pi])
    return cumulative + wi + 1


def _client_today(today: Optional[str]) -> str:
    """B369: the athlete's local today (``?today=``) when it is a valid ISO
    date within one day of the server clock (time zones), else the server's.
    It sets the frozen-past floor of a current-week regeneration, so an
    absurd value must not freeze — or unfreeze — the whole week."""
    server = datetime.now().date()
    if today:
        try:
            d = datetime.strptime(str(today)[:10], "%Y-%m-%d").date()
        except ValueError:
            d = None
        if d is not None and abs((d - server).days) <= 1:
            return d.isoformat()
    return server.isoformat()


def _is_servable_plan(plan: Optional[dict], week_start_key: str) -> bool:
    """True iff *plan* is a usable cached week plan for *week_start_key*
    (correct start_date, at least one week block with days)."""
    return bool(
        plan
        and plan.get("start_date") == week_start_key
        and plan.get("weeks")
        and len(plan["weeks"]) > 0
        and plan["weeks"][0].get("days")
    )


# ---------------------------------------------------------------------------
# A289 — retest policy inputs (archived weeks, outdoor days) and live status
# ---------------------------------------------------------------------------

#: Archived weeks read for the retest policy: the confidence window of a test
#: up to 90 days old (21 days before it) plus the blocker look-back. B413: one
#: definition, shared with the coach and the CLI (inside the ladder window).
_RETEST_ARCHIVE_LOOKBACK_D = RETEST_ARCHIVE_LOOKBACK_D
#: Outdoor days read for the retest blockers (finger-hard days before a test).
_RETEST_OUTDOOR_LOOKBACK_D = 14


def _retest_archived_weeks(user_id: Optional[str], ref_iso: str) -> Optional[dict]:
    """Archived weeks around ``ref_iso`` (A221 cold store), or None on failure.

    Fail-soft: the policy then counts the hot weeks + the persisted exposure
    registry only (an under-estimate of past exposures, never a crash)."""
    try:
        # B413: served from the ladders' wider read of this request when there
        # is one (same weeks, no second round-trip).
        from backend.api.ladder_archive import read_range

        ref = datetime.strptime(ref_iso[:10], "%Y-%m-%d").date()
        start = (ref - timedelta(days=_RETEST_ARCHIVE_LOOKBACK_D)).isoformat()
        return read_range(user_id, start, ref.isoformat())
    except Exception:
        logger.warning("A289: archived weeks unavailable for the retest policy", exc_info=True)
        return None


def _retest_outdoor_rows(user_id: Optional[str], ref_iso: str) -> Optional[list]:
    try:
        from backend.api import deps as _deps

        ref = datetime.strptime(ref_iso[:10], "%Y-%m-%d").date()
        since = (ref - timedelta(days=_RETEST_OUTDOOR_LOOKBACK_D)).isoformat()
        return _deps._storage.read_outdoor_logs(user_id, since)
    except Exception:
        logger.warning("A289: outdoor logs unavailable for the retest policy", exc_info=True)
        return None


def _status_needs_archive(state: dict, today_iso: str, finger_device: Optional[str]) -> bool:
    """retest_status needs the cold store only when a covered test has no
    stored, computed confidence (pre-B364 tests not yet migrated)."""
    for axis in _retest_policy.RETEST_AXES:
        om = _retest_policy.axis_official(state, axis, today_iso, finger_device=finger_device)
        if not om or not om.get("tested"):
            continue
        entry = _retest_policy._find_test_entry(state, om)
        if entry is None or not isinstance(entry.get("confidence_basis"), dict):
            return True
    return False


def _compute_retest_status(state: dict, user_id: Optional[str]) -> Optional[dict]:
    """Live retest status (A289). Never breaks GET /api/week: None on error."""
    try:
        today_iso = datetime.now().strftime("%Y-%m-%d")
        finger_device = (state.get("preferences") or {}).get("finger_training_device")
        archived = (
            _retest_archived_weeks(user_id, today_iso)
            if _status_needs_archive(state, today_iso, finger_device) else None
        )
        # Outdoor days only matter for the live blockers of a planned hang test.
        planned_hang = _retest_policy._planned_axis_tests(
            state, _retest_policy.AXIS_FINGER,
            since=datetime.strptime(today_iso, "%Y-%m-%d").date(),
        )
        status = _retest_policy.retest_status(
            state, today_iso, finger_device=finger_device, archived_weeks=archived,
            outdoor_rows=_retest_outdoor_rows(user_id, today_iso) if planned_hang else None,
        )
        return status if status.get("axes") else None
    except Exception:
        logger.warning("A289: retest_status failed", exc_info=True)
        return None


def _load_done(plan: dict, state: dict, user_id: Optional[str], week_start: str) -> Optional[dict]:
    """B422 (D289 U3) — the load done this week, by the weekly report's own
    definition (``report_engine.week_done_load``), on the plan as served.

    Computed at read, never stored. ``plan_revision`` is the revision of the
    plan it was computed on: a client whose plan moved since (a tap wrote a
    newer revision into its cache) knows the number is behind. The outdoor
    rows are the guards' memoised read (B376/B399: no extra round-trip).
    None when the outdoor log cannot be read — the client then sums it itself.
    """
    try:
        from backend.api.guard_status import outdoor_rows_for
        from backend.engine.report_engine import week_done_load

        rows = outdoor_rows_for(user_id, week_start)
        if rows is None:
            return None
        outdoor = [
            r["entry"] if isinstance(r, dict) and isinstance(r.get("entry"), dict) else r
            for r in rows
        ]
        free = [fs for fs in (state.get("free_sessions") or []) if isinstance(fs, dict)]
        out = week_done_load(plan, outdoor, free, week_start)
        out["plan_revision"] = plan.get("plan_revision", 1)
        return out
    except Exception:
        logger.warning("B422: load_done failed — omitted", exc_info=True)
        return None


@router.get("/{week_num}")
def get_week(
    week_num: int,
    force: bool = False,
    preserve_before: Optional[str] = None,
    today: Optional[str] = None,
    user_id: Optional[str] = Depends(get_user_id),
):
    """Generate the plan for a given week (1-based). week_num=0 → current week.

    When force=True, or when the cached week was flagged stale by an
    invalidation (B369), the week is regenerated and merged with the cached
    plan: done/skipped and user-owned sessions are kept byte-identical, the
    user's removals are honoured. A failed regeneration or merge serves the
    cached plan unchanged (``regeneration_failed``) and saves nothing.

    *preserve_before* (YYYY-MM-DD): days before this date are copied wholesale
    from the previous plan, protecting completed past days from corruption.
    Defaults to today when force=True on the current week.
    """
    state = load_state(user_id)

    macrocycle = state.get("macrocycle")
    if not macrocycle:
        logger.warning(
            "B153d: 422 No macrocycle for user_id=%s (state keys: %s)",
            user_id,
            sorted(state.keys()) if state else "NO_STATE",
        )
        raise HTTPException(status_code=422, detail="No macrocycle — generate one first")

    try:
        ctx = week_num_to_phase_context(macrocycle, week_num)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    availability = state.get("availability")
    planning_prefs = state.get("planning_prefs", {})
    equipment = state.get("equipment", {})
    gyms = equipment.get("gyms", [])
    home_equipment = equipment.get("home")
    hard_cap = planning_prefs.get("hard_day_cap_per_week", 3)

    # B42: merge weekly override into availability (temporary layer, never modifies state)
    week_start_for_override = ctx["start_date"]
    weekly_overrides = state.get("weekly_overrides") or {}
    override = weekly_overrides.get(week_start_for_override)
    if override:
        availability = merge_override_into_availability(availability, override)

    # Determine default gym_id (highest priority first)
    default_gym_id = None
    if gyms:
        sorted_gyms = sorted(gyms, key=lambda g: (g.get("priority", 999), g.get("gym_id", "")))
        default_gym_id = sorted_gyms[0].get("gym_id")

    # B413 (D1): the archived weeks the bodyweight ladders read for this week,
    # loaded once, up front — the retest policy and the key status of this
    # request filter their own ranges out of the same read. A failed read
    # serves the recent-weeks view and persists nothing derived from it.
    _ladder = _ladder_archive.load(state, user_id, _ladder_archive.plan_dates(ctx))

    # For the current week, try to use the cached plan from state
    is_current_week = (week_num == 0) or (ctx["week_num"] == _current_week_num(macrocycle))
    week_plan = None
    week_start_key = ctx["start_date"]
    week_plans = state.get("week_plans") or {}

    # B257: past weeks are immutable — never regenerate. Serve the cached plan
    # read-only if present (ignoring force); if genuinely absent, fail closed
    # with an explicit signal rather than fabricating/overwriting history. This
    # closes the latent hole where a cache-miss on a past week (incl. the
    # frontend's silent N-1 prefetch, or a macrocycle that has ended clamping
    # week_num=0 to a past Monday) would run generate_phase_week with
    # today_str=None and lose completed sessions + feedback.
    served_from_archive = False
    if is_past_week(week_start_key):
        cached = week_plans.get(week_start_key)
        if _is_servable_plan(cached, week_start_key):
            week_plan = cached  # read-only: skip force/regen, fall through to resolve
        else:
            # A221: not in hot state → try the cold store before failing closed.
            # An archived past week is served read-only and must NEVER be written
            # back into hot (served_from_archive guards the cache-save below).
            archived = read_archived_week(user_id, week_start_key)
            if _is_servable_plan(archived, week_start_key):
                week_plan = archived
                served_from_archive = True
            else:
                return {
                    "week_num": ctx["week_num"],
                    "phase_id": ctx["phase_id"],
                    "week_plan": None,
                    "past_week_unavailable": True,
                }

    # B369: the plan the user has been looking at. On a force-regeneration, or
    # when an invalidation flagged it stale (availability / planning prefs /
    # weekly override / new cycle / resume / test request), it is regenerated
    # and merged back — never thrown away.
    cached_plan = week_plans.get(week_start_key)
    if cached_plan is None and is_current_week:
        cached_plan = state.get("current_week_plan")
    if not _is_servable_plan(cached_plan, week_start_key):
        cached_plan = None
    stale = bool(cached_plan and cached_plan.get(STALE_KEY))
    old_plan = cached_plan if (force or stale) else None
    regeneration_failed = False

    if not force and not stale:
        try:
            # Try per-week cache first, then legacy current_week_plan for current week
            cached = week_plans.get(week_start_key)
            if cached is None and is_current_week:
                cached = state.get("current_week_plan")
            if _is_servable_plan(cached, week_start_key):
                week_plan = cached
        except Exception:
            logger.warning("Failed to read cached week plan, regenerating")
            week_plan = None
        # B216 Defect A: self-heal legacy current_week_plan on calendar
        # rollover. Cache-hit confirms per-week cache is correct; if the legacy
        # slot still points to a prior Monday, resync so downstream readers
        # (feedback.py, free_session.py, etc.) see the right week without
        # needing a force-regen.
        # B368: this save sat inside the cache-read try above, so a transient
        # storage error (Supabase statement timeout, 2026-10-05) threw away a
        # perfectly good cached plan, regenerated the week from scratch with no
        # old plan to preserve from, and saved it over the user's customs and
        # forced sessions. A failed resync is only logged now: the cached plan
        # is still served and nothing is regenerated.
        if week_plan is not None and is_current_week:
            legacy = state.get("current_week_plan") or {}
            if legacy.get("start_date") != week_start_key:
                state["current_week_plan"] = week_plan
                try:
                    save_state(state, user_id)
                except Exception:
                    logger.warning(
                        "B368: legacy current_week_plan resync failed — serving cached plan",
                        exc_info=True,
                    )

    if week_plan is None:
        # A281: the taper replaces the old 6-day "no hard sessions" window with
        # two things — a 2-week VOLUME ramp (Bosquet 2007: -41/-60% volume,
        # intensity and frequency held) and a 3-day no-hard window right before
        # departure. `compute_pretrip_dates` is left alone: it still serves
        # `check_pretrip_deload` and the macrocycle phase annotation.
        week_start = ctx["start_date"]
        week_end_date = datetime.strptime(week_start, "%Y-%m-%d").date() + timedelta(days=6)
        _taper = compute_taper_windows(
            state.get("trips", []), week_start, week_end_date.isoformat()
        )
        pretrip_dates = _taper["no_hard"]
        taper_volume = _taper["volume"]

        # B114: resolve preserve_before — default to today for current week.
        # B369: the athlete's local today when the client sent one.
        today_str = _client_today(today) if is_current_week else None
        effective_preserve = preserve_before or today_str
        if is_current_week and preserve_before:
            # B369 review: the client cannot lower the frozen floor below its
            # today — the planner skips the days before today, so a day
            # between preserve_before and today would be merged as mutable
            # and lose its planned sessions. ISO strings compare correctly.
            try:
                _pb = datetime.strptime(str(preserve_before)[:10], "%Y-%m-%d").date().isoformat()
            except ValueError:
                _pb = today_str
            effective_preserve = max(_pb, today_str)
            today_str = effective_preserve

        try:
            # B95: pass today so the planner skips past days on regen
            # Inject initial tests into week 1 of base phase (not if already last week)
            is_last = ctx.get("is_last_week_of_phase", False)
            # B414 (A246): the "Schedule test week" confirm names the week the
            # tests go in (its Monday, ISO) — before, it set True and only the
            # first week of the base phase read it, so a confirm mid-cycle
            # placed nothing. Inert once that week is past; True (onboarding,
            # start-new-cycle) keeps the week-1 reading.
            _itr = state.get("initial_tests_requested")
            want_tests = bool(_itr) and (
                (ctx.get("is_first_week_of_phase") and ctx["phase_id"] == "base" and not is_last)
                or (isinstance(_itr, str) and _itr[:10] == ctx["start_date"])
            )
            finger_device = (state.get("preferences") or {}).get("finger_training_device")
            # D81: extract user age for youth training cap
            _user_age = (state.get("body") or {}).get("age")
            # B128: extract pulling baseline + BW pullup result for test routing
            _pulling_baseline = (state.get("baselines") or {}).get("pulling")
            _max_pullups_bw = (state.get("assessment", {}).get("tests") or {}).get("max_pullups_bw")
            if _max_pullups_bw is not None:
                _max_pullups_bw = int(_max_pullups_bw)
            # B128: extract recent test completion dates for freshness check
            # D214: gate every freshness entry on assessment.tests_source == "measured".
            # Onboarding estimates (silent default "estimated") never populate
            # _recent_test_dates, so planner schedules retests correctly.
            _tests_src = ((state.get("assessment") or {}).get("tests_source") or {})
            _recent_test_dates: dict[str, str] = {}
            _hb_baselines = (state.get("baselines") or {}).get("hangboard") or []
            # A266: a loading-pin user never records max_hang_* — the wizard
            # swaps in the LP variants for them (see finger_device). Reading only
            # the hangboard keys meant their finger test never counted as fresh,
            # so the planner kept scheduling a retest they had just done.
            _finger_measured = any(
                _tests_src.get(k) == "measured"
                for k in (
                    "max_hang_20mm_7s_total_kg",
                    "max_hang_20mm_5s_total_kg",
                    "lp_max_lift_5s_left_kg",
                    "lp_max_lift_5s_right_kg",
                )
            )
            if _hb_baselines and _finger_measured:
                # B210 + D214: only honor updated_at when the underlying scalar was measured
                _hb_ts = _hb_baselines[0].get("updated_at")
                if _hb_ts:
                    _recent_test_dates["finger"] = _hb_ts
            _rep_history = (state.get("tests") or {}).get("repeater_strength_endurance") or []
            _rep_measured = _tests_src.get("repeater_7_3_max_sets_20mm") == "measured"
            if _rep_history:
                _recent_test_dates["repeater"] = _rep_history[-1].get("date", "")
            elif _rep_measured and (state.get("assessment") or {}).get("tests", {}).get("repeater_7_3_max_sets_20mm") is not None:
                # B191/Finding-B: onboarding-only users have no in-app repeater history;
                # use macrocycle start_date as proxy (test was baseline-assessed at onboarding)
                # D214: only fire when the scalar is actually measured, not grade-estimated
                _mc_start = (state.get("macrocycle") or {}).get("start_date")
                if _mc_start:
                    _recent_test_dates["repeater"] = _mc_start
            _pulling_bl = (state.get("baselines") or {}).get("pulling") or {}
            _pulling_measured = (
                _tests_src.get("weighted_pullup_1rm_total_kg") == "measured"
                or _tests_src.get("weighted_pullup_2rm_total_kg") == "measured"
                or _tests_src.get("weighted_pullup_1rm_estimated_kg") == "measured"
            )
            if _pulling_bl.get("updated_at") and _pulling_measured:
                # D214 F3: estimated pulling baseline (_estimate_pulling_baseline
                # stamps updated_at=today) no longer masks need for retest.
                _recent_test_dates["pulling"] = _pulling_bl["updated_at"]
            # B161: look up previous week's plan for cross-week spacing
            _prev_week_plan = None
            prev_start = (datetime.strptime(ctx["start_date"], "%Y-%m-%d") - timedelta(weeks=1)).strftime("%Y-%m-%d")
            _prev_week_plan = week_plans.get(prev_start)

            # A289: the retest policy decides the tests of the TESTED axes for
            # this week; only on generation (a cached week keeps its tests).
            # None for an untested athlete → planner byte-identical.
            _retest_decisions = None
            try:
                _real_today = datetime.now().strftime("%Y-%m-%d")
                _retest_decisions = _retest_policy.retest_decisions(
                    state, ctx["start_date"], today=_real_today, finger_device=finger_device,
                    archived_weeks=_retest_archived_weeks(user_id, ctx["start_date"]),
                    outdoor_rows=_retest_outdoor_rows(user_id, ctx["start_date"]),
                )
            except Exception:
                logger.warning("A289: retest decisions failed — legacy PASS 3", exc_info=True)
                _retest_decisions = None

            # A327 step D (D288 R2): the hard crag days of the previous week
            # and this one, read like the alerts (``outdoor_fatigue_days``:
            # declared ahead, logged hard / big load, done without a log). The
            # planner's crag block and finger caps read them; None (a failed
            # read) falls back on its declared reading (B382(b)).
            _crag_hard_dates = None
            try:
                from backend.engine.replanner_v1 import OUTDOOR_RIPPLE_THRESHOLD as _ORT
                from backend.engine.stimulus import outdoor_fatigue_days as _ofd

                _we = (datetime.strptime(ctx["start_date"], "%Y-%m-%d") + timedelta(days=6)).strftime("%Y-%m-%d")
                _crag_days = [d for p in (_prev_week_plan, old_plan) if isinstance(p, dict)
                              for w in p.get("weeks") or [] for d in w.get("days") or [] if isinstance(d, dict)]
                _crag_hard_dates = sorted(_ofd(
                    state, _crag_days, load_threshold=_ORT,
                    outdoor_rows=_retest_outdoor_rows(user_id, ctx["start_date"]),
                    since=prev_start, until=_we, today=datetime.now().strftime("%Y-%m-%d")))
            except Exception:
                logger.warning("A327: crag days unavailable — declared reading", exc_info=True)
                _crag_hard_dates = None

            week_plan = generate_phase_week(
                phase_id=ctx["phase_id"],
                domain_weights=ctx["domain_weights"],
                session_pool=ctx["session_pool"],
                start_date=ctx["start_date"],
                availability=availability,
                hard_cap_per_week=hard_cap,
                planning_prefs=planning_prefs,
                default_gym_id=default_gym_id,
                gyms=gyms,
                intensity_cap=ctx.get("intensity_cap"),
                pretrip_dates=pretrip_dates if pretrip_dates else None,
                is_last_week_of_phase=is_last,
                allowed_locations=allowed_locations_for(equipment),
                home_equipment=home_equipment,
                today=today_str,
                inject_tests=want_tests,
                finger_device=finger_device,
                user_age=_user_age,
                pulling_baseline=_pulling_baseline,
                max_pullups_bw=_max_pullups_bw,
                recent_test_dates=_recent_test_dates if _recent_test_dates else None,
                prev_week_plan=_prev_week_plan,
                # B346: the auto-retest queue written by progression_v1 after
                # two concordant feedbacks on a max hang. Before this it was
                # read only by the legacy planner_v1, which nothing imports.
                test_queue=state.get("test_queue"),
                taper_volume=taper_volume if taper_volume else None,
                retest_decisions=_retest_decisions,
                # A300: the user's plan of this week — what already happened,
                # the user's own sessions and removals — counts toward the
                # complementary rotation and the weekly HIIT cap.
                existing_week_plan=old_plan,
                # A300: departures (also early next week) and the cached next
                # week, for the lunch rules across the week boundary.
                trip_start_dates=_complementary.trip_start_dates(state.get("trips"), ctx["start_date"]),
                next_week_plan=week_plans.get(
                    (datetime.strptime(ctx["start_date"], "%Y-%m-%d") + timedelta(weeks=1)).strftime("%Y-%m-%d")
                ),
                crag_hard_dates=_crag_hard_dates,
                # A328 (D288 R3): the deload's finger exposure, only for an
                # athlete with a tested hang max (anchors need one, D282).
                deload_finger_exposure=(
                    ctx["phase_id"] == "deload"
                    and _anchored.is_anchored_and_tested(state, "max_hang_7s", ctx["start_date"])
                ),
            )
        except Exception as e:
            logger.error("Week generation failed: %s", e, exc_info=True)
            if old_plan is None:
                raise HTTPException(status_code=500, detail="Week generation failed. Please try again.")
            # B369: the user's plan is still there — serve it, save nothing.
            week_plan = None
            regeneration_failed = True

        if not regeneration_failed:
            # B369: the plan to merge the user's content back from — the cached
            # plan (force / stale), else the legacy pre-B369 ``_prev_week_plan``
            # stash, and only when it is THIS week (P5: a stash of another
            # week is discarded, never weekday-copied onto this one).
            legacy_prev = state.get("_prev_week_plan") if is_current_week else None
            source = None
            if old_plan and old_plan.get("start_date") == week_plan.get("start_date"):
                source = old_plan
            elif legacy_prev and legacy_prev.get("start_date") == week_plan.get("start_date"):
                source = legacy_prev
            if source is not None:
                try:
                    week_plan = regenerate_preserving_completed(
                        source, week_plan, preserve_before=effective_preserve,
                        # Accepted and unused since B414 (it fed the post-merge
                        # guard probe; the planner now plans around the user's
                        # sessions, B369-P6 point 1).
                        prev_days=((_prev_week_plan or {}).get("weeks") or [{}])[0].get("days"),
                    )
                    # A300: the lunch alerts of the week as merged (the user's
                    # sessions are back); no-op for a week without the key.
                    _complementary.refresh_secondary_warnings(week_plan, state)
                except Exception:
                    # B369/P2: a failed merge used to save the fresh plan over
                    # the user's — customs, forced and moved sessions gone.
                    logger.error(
                        "B369: preserving merge failed for week %s — serving the cached plan, nothing saved",
                        week_start_key, exc_info=True,
                    )
                    regeneration_failed = True

        if regeneration_failed:
            week_plan = old_plan if old_plan is not None else state.get("_prev_week_plan")
        else:
            if is_current_week:
                # Consumed, or discarded as another week's (P5).
                state.pop("_prev_week_plan", None)
            # Cache the freshly generated plan
            if "week_plans" not in state:
                state["week_plans"] = {}
            # B371: a regeneration is a write — strictly above the revision
            # it replaces (the merge already does it; a plan generated over
            # an unservable cache entry did not).
            from backend.api.plan_revision import stamp_revision, stored_plan_for

            stamp_revision(week_plan, stored_plan_for(state, week_start_key))
            state["week_plans"][week_start_key] = week_plan
            if is_current_week:
                state["current_week_plan"] = week_plan
            save_state(state, user_id)

    # B375: the played sessions without a stored resolution, taken BEFORE
    # _auto_resolve fills them (on a cache hit week_plan IS the stored plan).
    # A221: a week served from the cold store is never written back into hot.
    # B413: a view resolved without the archive it needed is never persisted.
    _to_cache = (
        _played_without_resolved(week_plan)
        if not served_from_archive and not regeneration_failed and not _ladder.failed
        else []
    )

    # Auto-resolve each session so the frontend gets exercises inline
    _auto_resolve(week_plan, state, user_id, phase=ctx["phase_id"], archived_weeks=_ladder.weeks)

    # B120: persist resolved data for completed sessions so they survive cache
    # roundtrips and are never re-resolved with changed state (device switch).
    # B399: only the sessions the resolver could resolve — with nothing to copy
    # (a played custom session) the state is not reloaded and the lock not taken.
    _to_cache = _resolvable_targets(week_plan, _to_cache) if _to_cache else []
    if _to_cache:
        _persist_played_resolved(
            week_plan, _to_cache, week_start_key, is_current_week, user_id
        )

    # Attach feedback summaries from feedback_log (B32)
    _attach_feedback(week_plan, state.get("feedback_log", []))

    # A141: attach process cues to each session
    _attach_process_cues(week_plan, user_id or "default")

    # A289: live retest status (official max, confidence, trend, next test).
    retest_status = _compute_retest_status(state, user_id)

    # Check for periodic test reminder. A289: derived from the retest policy —
    # the policy schedules the tests of the axes it covers, so the manual
    # 6-week reminder is hidden only when it covers EVERY axis the reminder's
    # "confirm" path would test (finger + pulling; a loading-pin athlete's
    # finger axis is never covered, so they keep it). One covered axis is not
    # enough: the reminder is the only off-phase route to the others.
    test_reminder = should_show_test_reminder(state, ctx["week_num"])
    _covered = set((retest_status or {}).get("covered_axes") or [])
    if test_reminder and set(_retest_policy.RETEST_AXES) <= _covered:
        test_reminder = None

    result = {
        "week_num": ctx["week_num"],
        "phase_id": ctx["phase_id"],
        # B364: anchored loads of custom sessions are computed at read, on a
        # copy — never persisted, never applied to done/skipped sessions.
        "week_plan": _with_custom_anchored_loads(week_plan, state, _ladder.weeks),
    }
    # B371: the client always gets a revision to send back as base_revision
    # (a plan from before B369 has none → 1, the server's own default).
    result["week_plan"].setdefault("plan_revision", 1)
    # B422 (D289 U3): the week's done load, the number the weekly report shows —
    # a sibling of week_plan like key_status, never persisted.
    load_done = _load_done(result["week_plan"], state, user_id, week_start_key)
    if load_done is not None:
        result["load_done"] = load_done
    if regeneration_failed:
        # B369: the week could not be regenerated with the new settings; the
        # previous plan is served unchanged and stays flagged for the next read.
        result["regeneration_failed"] = True
    if test_reminder:
        result["test_reminder"] = test_reminder
    if retest_status:
        result["retest_status"] = retest_status

    # A294: key-session status of this week — a sibling of week_plan, never
    # inside it (nothing can persist it). Client-local ``?today=``.
    from backend.api.key_status import build_key_status

    key_status = build_key_status(
        state, user_id, week_start=week_start_key, today=today,
        extra_archived={week_start_key: week_plan} if served_from_archive else None,
    )
    if key_status:
        result["key_status"] = key_status

    # A301: the guard alerts of this week as it stands (finger gap, finger
    # test 72 h, heavy pulls, HIIT next to a max, hard cap, pre-trip, big
    # outdoor day) — a sibling of week_plan like key_status, never persisted.
    from backend.api.guard_status import build_guard_warnings, build_week_guard_warnings

    result["guard_warnings"] = build_guard_warnings(state, week_plan, today, user_id=user_id)
    # A305: week-level alerts (low_rest_days) travel apart — the client's
    # per-session matching would read their null slot as a wildcard.
    result["week_guard_warnings"] = build_week_guard_warnings(state, week_plan, today, user_id=user_id)

    # A328 (b) — D288 R3-b: the reduced-week alert of the current week, a
    # sibling of week_plan like the guards (never persisted, never applied).
    # Present only when a reduced week is suggested.
    if is_current_week:
        try:
            from backend.engine.reduced_week import alert_text, suggestion

            _rw = suggestion(state, _client_today(today))
            if _rw.get("suggested"):
                result["reduced_week"] = dict(_rw, message=alert_text(_rw))
        except Exception:
            logger.warning("A328: reduced-week alert failed — omitted", exc_info=True)

    return result


@router.post("/test-reminder-response")
def test_reminder_response(body: TestReminderResponse, user_id: Optional[str] = Depends(get_user_id)):
    """Handle user response to a periodic test reminder."""
    state = load_state(user_id)
    macrocycle = state.get("macrocycle")
    if not macrocycle:
        raise HTTPException(status_code=422, detail="No macrocycle found")

    current_wk = _current_week_num(macrocycle)

    if body.option == "confirm":
        from backend.api.deps import invalidate_week_cache
        # B414 (A246): the flag names NEXT week (its Monday): that week's
        # generation injects the tests via Pass 3, also mid-cycle. Before, True
        # was read only in the first week of the base phase — the card promised
        # "next week's plan" and nothing was placed.
        _today = datetime.now().date()
        state["initial_tests_requested"] = (_today - timedelta(days=_today.weekday()) + timedelta(days=7)).isoformat()
        state.pop("test_reminder_postponed_to", None)
        state.pop("test_reminder_skipped_until", None)
        invalidate_week_cache(state)
        save_state(state, user_id)
        return {"status": "ok", "action": "tests_scheduled"}

    elif body.option == "postpone_1_week":
        state["test_reminder_postponed_to"] = current_wk + 1
        save_state(state, user_id)
        return {"status": "ok", "action": "postponed", "next_reminder_week": current_wk + 1}

    elif body.option == "skip_cycle":
        state["test_reminder_skipped_until"] = current_wk + 6
        save_state(state, user_id)
        return {"status": "ok", "action": "skipped", "next_reminder_week": current_wk + 6}

    else:
        raise HTTPException(status_code=400, detail=f"Invalid option: {body.option}")

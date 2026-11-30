from __future__ import annotations

import functools
import json
import logging
import math
import os
from copy import deepcopy

from backend.engine.equipment_utils import expand_equipment
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

from backend.engine.macrocycle_v1 import PHASE_INTENSITY_CAP, _build_session_pool
from backend.engine.planner_v2 import (
    _COMBINED_TEST_SID,
    _INTENSITY_TO_LOAD,
    _SESSION_META,
    _expand_session_locations,
    _intensity_allowed,
    _is_primary_session,
)
from backend.engine.session_tags import derive_session_tags, merge_declared_tags, tags_with_finger_load
from backend.engine import user_owned as _uo
from backend.engine.other_activity_v1 import (
    ensure_other_activities_list,
    normalize_other_activities,
    other_activity_slots,
    select_activity,
    sort_other_activities,
)

def _recovery_gap(plan: Dict[str, Any]) -> int:
    """B165b: read recovery_multiplier from plan and return spacing gap (same formula as planner)."""
    raw = (plan.get("profile_snapshot") or {}).get("recovery_multiplier", 1.0)
    try:
        mult = float(raw)
    except (TypeError, ValueError):
        logger.warning("Invalid recovery_multiplier %r, defaulting to 1.0", raw)
        mult = 1.0
    return math.ceil(1 * mult)


def _safe_hard_cap(snapshot: Dict[str, Any]) -> int:
    """Return hard_cap_per_week as int, defaulting to 3 on bad input."""
    raw = (snapshot or {}).get("hard_cap_per_week", 3)
    try:
        return int(raw)
    except (TypeError, ValueError):
        logger.warning("Invalid hard_cap_per_week %r, defaulting to 3", raw)
        return 3


_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SESSIONS_DIR = os.path.join(_REPO_ROOT, "backend", "catalog", "sessions", "v1")

@functools.lru_cache(maxsize=None)
def _get_required_equipment(session_id: str) -> tuple:
    """Load required_equipment from session JSON file (cached via lru_cache)."""
    path = os.path.join(_SESSIONS_DIR, f"{session_id}.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
            eq = data.get("required_equipment", [])
    except FileNotFoundError:
        logger.warning("_get_required_equipment: session file not found for %r — assuming no required equipment", session_id)
        eq = []
    except json.JSONDecodeError as e:
        logger.warning("_get_required_equipment: JSON decode error for %r: %s — assuming no required equipment", session_id, e)
        eq = []
    return tuple(eq)


def _gym_equipment(gym: Dict[str, Any]) -> set:
    """A326: what a saved gym offers, read as planner_v2 reads it
    (``_equipment_for_location``): its equipment plus the pull-up bar every gym
    has implicitly (commit 6bf5e75), expanded (B159). Before A326 ``change_gym``
    left the bar out, so a pull-up session moved to a gym whose list names
    neither a bar nor a hangboard (which implies one, B159) was replaced
    although the planner places it there."""
    equip = list(gym.get("equipment") or [])
    if "pullup_bar" not in equip:
        equip.append("pullup_bar")
    return set(expand_equipment(equip))


def _venue_check(
    session_id: str,
    new_location: str,
    gym_equipment: set,
    home_kit: Optional[Sequence[str]],
    home_eq: Optional[set],
) -> Tuple[bool, set]:
    """A326: the ONE fit check of ``change_gym`` — for the session that moves
    and for every session that could take its place. ``(location_ok,
    missing)``: the catalog location widened like planner_v2 widens it
    (``_expand_session_locations``: a home wall / board makes a wall session
    doable at home, B137/B208 — before A326 the branch read the bare catalog
    location), then the catalog ``required_equipment`` against the new place's
    expanded equipment; ``missing`` is what the place lacks (empty when it
    fits, and at home when the kit is unknown — None, not checked, as before)."""
    meta = _meta_for(session_id)
    req = list(_get_required_equipment(session_id))
    locations = _expand_session_locations(tuple(meta.get("location", ("gym", "home"))), req,
                                          list(home_kit) if home_kit is not None else None)
    if new_location not in locations:
        return False, set()
    if not req:
        return True, set()
    if new_location == "gym":
        return True, set(req) - gym_equipment
    if new_location == "home" and home_eq is not None:
        return True, set(req) - home_eq
    return True, set()


def _fmt_missing(missing: set) -> str:
    """``{'a', 'b'}`` like a set's repr, in sorted order (A326: a set of
    several strings printed in hash order differed from run to run)."""
    return "{" + ", ".join(repr(x) for x in sorted(missing)) + "}"


#: A326 (D287 E2): the "strength maintenance" session of a change to home when
#: no key the phase still needs this week can be delivered there — submaximal
#: repeaters (70-80 % of the max), two heavy pull-up sets and core: the finger
#: and pulling strength kept, nothing maximal. Before complementary_conditioning.
_HOME_STRENGTH_MAINTENANCE = "finger_maintenance_home"


def _ordered_unique(items: Iterable[str]) -> List[str]:
    out: List[str] = []
    for x in items:
        if x not in out:
            out.append(x)
    return out


def _keys_open_this_week(
    plan: Dict[str, Any],
    phase_id: str,
    displaced: Dict[str, Any],
    today: Optional[str],
    catalog: Dict[str, Dict[str, Any]],
    date_iso: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """A326 (D287 E2): the key requirements of *phase_id* still open in the
    week (Monday-Sunday) of *date_iso* once *displaced* is gone — fewer days
    carrying the stimulus (``key_sessions_v1.session_delivers``, presence: the
    dose and the outdoor / free-limit days of the key status need the athlete's
    state, which the replanner does not have) than the weekly target. A done
    session counts, a planned one from *today* on (every one when *today* is
    None), a skipped one never. Priority order, catalog order among equals;
    try-hard excluded (it rides on its host key, ``session_keys``)."""
    from backend.engine import key_sessions_v1 as _ks

    lo, hi = "", "9999-12-31"
    try:
        d0 = _parse_date(str(date_iso)[:10])
        lo = (d0 - timedelta(days=d0.weekday())).isoformat()
        hi = (d0 - timedelta(days=d0.weekday()) + timedelta(days=6)).isoformat()
    except (TypeError, ValueError):
        pass  # no date: the plan's days (one week)
    week = [(str(day.get("date") or "")[:10], s)
            for wb in plan.get("weeks") or [] for day in wb.get("days") or []
            if lo <= str(day.get("date") or "")[:10] <= hi
            for s in day.get("sessions") or [] if s is not displaced]
    out: List[Dict[str, Any]] = []
    for req in _ks.phase_requirements(phase_id):
        if req["key"] == "try_hard":
            continue
        days = {d for d, s in week
                if s.get("status") != "skipped"
                and (s.get("status") == "done" or not today or d >= today)
                and _ks.session_delivers(req, s, catalog)}
        if len(days) < int(req.get("target_per_week") or 1):
            out.append(req)
    return sorted(out, key=lambda r: r.get("priority") or 9)


def _stimulus_replacement(
    session: Dict[str, Any],
    new_location: str,
    plan: Dict[str, Any],
    fits: Callable[[str], bool],
    today: Optional[str],
    date_iso: Optional[str] = None,
) -> Optional[Tuple[str, str]]:
    """A326 (D287 E1/E2): a session that keeps the training stimulus of
    *session* at the new place, with the note for its ``explain``; None when
    there is none (the caller falls back to the B414 chain).

    1. ``kept_key=<key>`` — a key of the phase the session carries
       (``key_sessions_v1.session_keys``, on the session as it is: its
       resolved exercises when it has some): the first of that requirement's
       ``floor_candidates`` then ``session_ids`` (key_stimuli.json) that fits
       the new place;
    2. ``same_load`` — for a primary session (hard or climbing, the planner's
       ``_is_primary_session``): the first primary session of the week's
       phase pool (``profile_snapshot.session_pool``, else
       ``_build_session_pool``) with the same hard / finger tags, within the
       phase intensity cap, that fits — a rope evening at a boulder gym stays
       a climbing evening;
    3. home only, primary session: ``open_key=<keys>`` — a home session for a
       key still open this week (``_keys_open_this_week``; candidates in the
       requirement's ``propose`` / ``floor_candidates`` / ``session_ids`` order,
       the one covering most open keys wins: strength_long when finger max and
       max pulling are both owed), within the cap; else ``strength_maintenance``
       (``_HOME_STRENGTH_MAINTENANCE``).

    A test is never replaced here: it measures, and the retest policy owns it
    (the combined keeps its hang in the branch, B414; otherwise the B414
    chain). No phase on the plan or the session → None. The guards are not
    consulted (A301: the finger gap, the heavy pulls and the hard cap are
    alerts at read time). Pure and deterministic: catalog and pool order only.
    """
    from backend.engine import key_sessions_v1 as _ks
    from backend.engine.stimulus import is_test_session, session_flag

    if is_test_session(session):
        return None
    snapshot = plan.get("profile_snapshot") or {}
    phase_id = snapshot.get("phase_id") or session.get("phase_id")
    if not phase_id:
        return None
    from backend.engine.stimulus import finger_load_of

    sid = str(session.get("session_id") or "")
    # A327: "same load" = (hard, finger-load tier): a low finger session is not
    # replaced by a high one, nor the reverse.
    load = (session_flag(session, "hard"), finger_load_of(session))

    def usable(c: str) -> bool:
        return c in _SESSION_META and c != sid and not _SESSION_META[c].get("test") and fits(c)

    def same_load(c: str) -> bool:
        m = _SESSION_META[c]
        return (bool(m.get("hard")), m.get("finger_load") if m.get("finger") else None) == load

    # 1. A key the session carries, delivered by another session at the new place.
    reqs = {r["key"]: r for r in _ks.phase_requirements(phase_id)}
    for key in _ks.session_keys(session, phase_id):
        req = reqs.get(key) or {}
        for c in _ordered_unique(list(req.get("floor_candidates") or []) + list(req.get("session_ids") or [])):
            if usable(c):
                return c, f"kept_key={key}"

    if not (load[0] or _meta_for(sid).get("climbing")):
        return None  # 2-3 are for the primary sessions of the week only
    cap = snapshot.get("intensity_cap") or PHASE_INTENSITY_CAP.get(phase_id, "max")

    def in_cap(c: str) -> bool:
        return _intensity_allowed(_SESSION_META[c].get("intensity", "medium"), cap)

    # 2. The same load from the phase pool.
    pool = list(snapshot.get("session_pool") or []) or _build_session_pool(phase_id)
    for c in pool:
        if usable(c) and _is_primary_session(_SESSION_META[c]) and same_load(c) and in_cap(c):
            return c, "same_load"

    if new_location != "home":
        return None
    # 3. Home: a key still open this week, else strength maintenance.
    catalog = _ks.load_exercise_catalog()
    open_reqs = _keys_open_this_week(plan, phase_id, session, today, catalog, date_iso)
    cands: List[str] = []
    for req in open_reqs:
        for c in _ordered_unique(list(req.get("propose") or []) + list(req.get("floor_candidates") or [])
                                 + list(req.get("session_ids") or [])):
            if c not in cands and usable(c) and in_cap(c):
                cands.append(c)
    best: Optional[Tuple[str, List[str]]] = None
    for c in cands:
        covers = [r["key"] for r in open_reqs if _ks.session_delivers(r, {"session_id": c}, catalog)]
        if covers and (best is None or len(covers) > len(best[1])):
            best = (c, covers)
    if best is not None:
        return best[0], "open_key=" + "+".join(best[1])
    if usable(_HOME_STRENGTH_MAINTENANCE) and in_cap(_HOME_STRENGTH_MAINTENANCE):
        return _HOME_STRENGTH_MAINTENANCE, "strength_maintenance"
    return None


def _find_gym_change_replacement(
    session: Dict[str, Any],
    new_location: str,
    gym_equipment: set,
    *,
    plan: Optional[Dict[str, Any]] = None,
    home_kit: Optional[Sequence[str]] = None,
    home_eq: Optional[set] = None,
    today: Optional[str] = None,
    date_iso: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    """The session that takes the place of *session* when its new place
    cannot host it, and the ``explain`` note of the choice (None for the
    fallback chain).

    A326 (D287 E1/E2): first a session that keeps the stimulus
    (``_stimulus_replacement``: a key it carries, the same load from the phase
    pool, at home a key still open this week or strength maintenance), all
    checked with ``_venue_check``; then the B414 chain, unchanged:

    1. complementary_conditioning (home+gym, no required_equipment)
    2. regeneration_easy (universal final fallback)

    B414 (A319-CHANGE-GYM): the combined test is not handled here — the
    ``change_gym`` branch keeps its max hang (``_CHANGE_GYM_HANG_SID``) where
    the new place has a hangboard but not the rest.
    """
    def fits(c: str) -> bool:
        location_ok, missing = _venue_check(c, new_location, gym_equipment, home_kit, home_eq)
        return location_ok and not missing

    kept = _stimulus_replacement(session, new_location, plan or {}, fits, today, date_iso)
    if kept is not None:
        return kept

    # First fallback: complementary_conditioning
    cc_meta = _meta_for("complementary_conditioning")
    if new_location in cc_meta.get("location", ()):
        cc_eq = set(_get_required_equipment("complementary_conditioning"))
        if not cc_eq or (new_location != "gym") or cc_eq.issubset(gym_equipment):
            return "complementary_conditioning", None

    # Universal fallback
    return "regeneration_easy", None


#: B414 (A319-CHANGE-GYM): what the combined test (max hang 7 s + 2RM,
#: ``_COMBINED_TEST_SID``) becomes when a change of gym/location takes it where
#: the hangboard is but the rest of its equipment (the weights) is not: its max
#: hang alone. The pull-up test waits for its next turn — never the 2RM alone
#: (A319: the pull-up never comes without the hang).
_CHANGE_GYM_HANG_SID = "test_max_hang_7s"


def _finger_stamps_of_combined(explain: Any) -> List[str]:
    """B414: the retest-policy stamps of a combined test that stay on its max
    hang alone — ``retest:finger:<trigger>`` becomes the single-axis
    ``retest:<trigger>`` (what PASS 3a writes on a finger test), every
    ``retest:pulling:*`` stamp is dropped (the pull-up is no longer there).
    A combined the policy did not place (no stamp) gives none."""
    out: List[str] = []
    for e in explain or []:
        if isinstance(e, str) and e.startswith("retest:finger:"):
            out.append("retest:" + e[len("retest:finger:"):])
    return out

# Phase-aware intent → session_id mapping (uses planner_v2 session catalog)
INTENT_TO_SESSION = {
    "rest": "regeneration_easy",
    "recovery": "yoga_recovery",
    "technique": "technique_focus_gym",
    "strength": "strength_long",
    "power": "power_contact_gym",
    "power_endurance": "power_endurance_gym",
    "aerobic_endurance": "endurance_aerobic_gym",
    "core": "complementary_conditioning",
    "prehab": "prehab_maintenance",
    "flexibility": "flexibility_full",
    "finger_maintenance": "finger_maintenance_home",
    "finger_max": "finger_strength_home",
    "projecting": "power_contact_gym",
    "endurance": "endurance_aerobic_gym",
    "hard": "strength_long",
}

# B97: outdoor intent → discipline mapping (no session_id — outdoor is logged separately)
OUTDOOR_INTENT_TO_DISCIPLINE = {
    "outdoor_easy": "both",
    "outdoor_projecting": "both",
    "outdoor_volume": "lead",
    "outdoor_boulder": "boulder",
}

# B360 — etichetta neutra quando l'utente sceglie "outdoor" senza dire dove.
# Mai un intent: "projecting" non è una falesia e il geocoder del coach non
# può risolverlo (niente meteo per quella giornata). "Outdoor" è la stessa
# etichetta che outdoor.py::_sync_plan_after_outdoor_log usa già come fallback.
OUTDOOR_SPOT_PLACEHOLDER = "Outdoor"

SLOTS = ("morning", "lunch", "evening")

# B367: event types apply_events no longer accepts (422 at the router).
RETIRED_SET_AVAILABILITY = (
    "set_availability is no longer supported — change availability in the "
    "settings or with PUT /api/weekly-override/{week_start}"
)
RETIRED_EVENT_TYPES = frozenset({"set_availability"})

# Load points for complementary sport feedback
COMPLEMENTARY_LOAD_EASY = 10
COMPLEMENTARY_LOAD_OK = 20
COMPLEMENTARY_LOAD_HARD = 30

COMPLEMENTARY_LOAD_MAP = {
    "easy": COMPLEMENTARY_LOAD_EASY,
    "ok": COMPLEMENTARY_LOAD_OK,
    "hard": COMPLEMENTARY_LOAD_HARD,
}

# Outdoor load threshold for triggering next-day ripple (matches high intensity)
OUTDOOR_RIPPLE_THRESHOLD = 65


def _parse_date(value: str):
    return datetime.strptime(value, "%Y-%m-%d").date()


def _find_day(plan: Dict[str, Any], target_date: str) -> Dict[str, Any]:
    # B157: search all weeks in the plan, not just weeks[0]
    for week_block in plan.get("weeks", []):
        for day in week_block.get("days", []):
            if day.get("date") == target_date:
                return day
    # Build helpful error with available date range
    all_dates = [
        d.get("date", "?")
        for wb in plan.get("weeks", [])
        for d in wb.get("days", [])
    ]
    date_range = f"{all_dates[0]}..{all_dates[-1]}" if all_dates else "empty"
    raise ValueError(
        f"Date not present in plan: {target_date} (plan covers {date_range}). "
        f"Go back to the week view and retry."
    )


def _default_gym_id_from_plan(plan: Dict[str, Any]) -> Optional[str]:
    profile = plan.get("profile_snapshot") or {}
    prefs = profile.get("planning_prefs") or {}
    gym_id = prefs.get("default_gym_id")
    return gym_id if isinstance(gym_id, str) and gym_id else None


class CustomSessionNotFound(ValueError):
    """B418 (D287-REPLANNER R3): an ``add_custom_session`` whose
    ``custom_session_id`` is not in the athlete's pool (deleted from My
    Sessions, or a typo by the coach). Before B418 the event was skipped with
    a log line only: ``/events`` answered 200, the other events of the call
    were applied and the plan revision went up — the caller believed the
    session was on the plan. A ``ValueError`` → 422 at the router (dry run
    included); the detail starts with ``custom_session_not_found`` so a client
    can tell it from any other refusal."""

    CODE = "custom_session_not_found"

    def __init__(self, custom_session_id: Any):
        super().__init__(
            f"{self.CODE}: custom session {custom_session_id!r} does not exist "
            "(deleted, or a wrong id) — nothing was changed"
        )
        self.custom_session_id = custom_session_id


class SessionNotInPlan(ValueError):
    """B414 (INBOX-2026-11-04-ORPHAN): a ``mark_done`` whose session is not on
    that day of the plan (removed or replaced since the client loaded it — the
    04/11 treadmill_hiit_4x4 played on a phone after the coach swapped it for
    a custom). Before B414 the event did nothing in silence and the caller
    still wrote a completion-log row for it: an orphan completion. A
    ``ValueError`` like the "session not found" of mark_skipped and
    remove_session, so ``/events`` answers 422 (dry run included) — and a
    dedicated class, so ``/feedback`` can tell it from the B216 "date outside
    the plan window" ValueError and never retry it on another week."""

    def __init__(self, date: Optional[str], session_ref: Optional[str], slot: Optional[str]):
        super().__init__(
            f"Session not in the plan: day={date} session_ref={session_ref} slot={slot} "
            "(removed or replaced since the plan was loaded)"
        )
        self.date = date
        self.session_ref = session_ref
        self.slot = slot


def _session_matches(session: Dict[str, Any], *, session_ref: Optional[str], slot: Optional[str]) -> bool:
    if session_ref and session.get("session_id") != session_ref:
        return False
    if slot and session.get("slot") != slot:
        return False
    return True


def _extract_session(day: Dict[str, Any], *, session_ref: Optional[str], slot: Optional[str]) -> Dict[str, Any]:
    sessions = day.get("sessions") or []
    for idx, session in enumerate(sessions):
        if _session_matches(session, session_ref=session_ref, slot=slot):
            return sessions.pop(idx)
    raise ValueError(f"Session not found for day={day.get('date')} session_ref={session_ref} slot={slot}")


def _insert_or_replace(day: Dict[str, Any], moved: Dict[str, Any], to_slot: str) -> Optional[Dict[str, Any]]:
    """Put *moved* in *to_slot*, replacing the session there. Returns the
    replaced session (B369 review: the move event records it, so a
    regeneration does not bring it back), or None."""
    moved["slot"] = to_slot
    sessions = day.setdefault("sessions", [])
    replaced = None
    for idx, existing in enumerate(sessions):
        if existing.get("slot") == to_slot:
            replaced = existing
            sessions[idx] = moved
            break
    else:
        sessions.append(moved)
    sessions.sort(key=lambda s: (SLOTS.index(s.get("slot") if s.get("slot") in SLOTS else "evening"), s.get("priority", 99), s.get("session_id", "")))
    return replaced


def undo_target(day: Dict[str, Any], *, session_ref: Optional[str], slot: Optional[str]) -> Optional[Dict[str, Any]]:
    """B367: the session a ``mark_planned`` (undo) applies to.

    Among the sessions matching ``session_ref`` / ``slot``, the first one that
    is actually done or skipped wins — the UI sends the stub's id
    (``regeneration_easy``) to undo a skip, and a planned regeneration_easy
    earlier in the same day used to swallow the undo. Falls back to the first
    match (the old behaviour) when none is done/skipped.
    """
    matches = [s for s in day.get("sessions") or []
               if _session_matches(s, session_ref=session_ref, slot=slot)]
    for s in matches:
        if s.get("status") in ("done", "skipped"):
            return s
    return matches[0] if matches else None


def _restore_skipped(plan: Dict[str, Any], stub: Dict[str, Any]) -> Dict[str, Any]:
    """B367: the session a skip stub stood in for, back to planned.

    ``skipped_original`` (written by ``mark_skipped`` since B367) is restored
    byte-identical to the session before the skip. A stub from before B367 carries only ``skipped_session_id`` /
    ``skipped_tags`` (A294): a catalog session is rebuilt from its metadata, in
    the stub's slot and location. Callers check that one of the two exists.
    """
    original = stub.get("skipped_original")
    if original:
        # Exactly as it was before the skip (a custom keeps its "planned").
        return deepcopy(original)
    sid = stub["skipped_session_id"]
    meta = _meta_for(sid)
    tags = dict(stub.get("skipped_tags") or {"hard": meta["hard"], "finger": meta["finger"]})
    return {
        "slot": stub.get("slot", "evening"),
        "session_id": sid,
        "location": stub.get("location", "home"),
        "gym_id": stub.get("gym_id"),
        "phase_id": (plan.get("profile_snapshot") or {}).get("phase_id", "base"),
        "intensity": meta["intensity"],
        "estimated_load_score": _INTENSITY_TO_LOAD.get(meta["intensity"], 40),
        "constraints_applied": ["undo_skip"],
        "tags": tags,
        "explain": ["skip undone", f"restored_session={sid}"],
    }


def _slots_from_day(day: Dict[str, Any]) -> set[str]:
    return {s.get("slot") for s in (day.get("sessions") or []) if s.get("slot") in SLOTS}


def _meta_for(session_id: str) -> Dict[str, Any]:
    """Get session metadata from planner_v2's _SESSION_META."""
    return _SESSION_META.get(session_id, {
        "hard": False, "finger": False, "intensity": "low",
        "climbing": False, "location": ("home", "gym"),
    })


def _build_fill_session(
    plan: Dict[str, Any], day: Dict[str, Any], slot: str, *, kind: str,
    replaces: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    # deterministic conservative fill using planner_v2 sessions
    session_id = "regeneration_easy" if kind == "recovery" else "complementary_conditioning"
    meta = _meta_for(session_id)
    location = "home"
    gym_id = None
    if replaces is not None and replaces.get("location") in ("home", "gym"):
        # B407: a skip stub stands where the skipped session stood. A home
        # lunch skipped on a gym evening used to become a gym stub with no
        # gym_id, which the card labels with the first gym in the list.
        location = replaces["location"]
        if location == "gym":
            gym_id = replaces.get("gym_id") or _default_gym_id_from_plan(plan)
    elif any(s.get("location") == "gym" for s in day.get("sessions") or []):
        location = "gym"
        gym_id = _default_gym_id_from_plan(plan)
    return {
        "slot": slot,
        "session_id": session_id,
        "location": location,
        "gym_id": gym_id,
        "intensity": meta["intensity"],
        "estimated_load_score": _INTENSITY_TO_LOAD.get(meta["intensity"], 40),
        "constraints_applied": ["replanner_fill"],
        "tags": {"hard": meta["hard"], "finger": meta["finger"], **({"test": True} if meta.get("test") else {})},
        "explain": ["deterministic refill", f"fill_kind={kind}"],
    }


def suggest_sessions(
    plan: Dict[str, Any],
    target_date: str,
    location: str,
    *,
    session_pool: Optional[List[str]] = None,
    max_suggestions: int = 3,
) -> List[Dict[str, Any]]:
    """Return up to *max_suggestions* candidate sessions for quick-add.

    Scoring is deterministic — same inputs always yield the same output.
    """
    # --- Input validation ---
    _VALID_LOCATIONS = {"home", "gym", "outdoor", "travel"}
    if location not in _VALID_LOCATIONS:
        raise ValueError(f"suggest_sessions: invalid location '{location}', must be one of {_VALID_LOCATIONS}")
    try:
        datetime.strptime(target_date, "%Y-%m-%d")
    except (ValueError, TypeError) as exc:
        raise ValueError(f"suggest_sessions: invalid target_date '{target_date}', expected YYYY-MM-DD") from exc

    phase_id = (plan.get("profile_snapshot") or {}).get("phase_id")
    if phase_id is None:
        logger.warning("suggest_sessions: profile_snapshot missing or has no phase_id — defaulting to 'base'")
        phase_id = "base"
    candidates = session_pool if session_pool is not None else _build_session_pool(phase_id)

    # Always include complementary add-on mini-sessions regardless of phase
    # Note: upper_body_weights and legs_strength moved to supplementary section (B-SUPP)
    _ALWAYS_SUGGESTIBLE = {"core_training"}
    for sid in _ALWAYS_SUGGESTIBLE:
        if sid not in candidates:
            candidates.append(sid)

    # Filter by location compatibility
    candidates = [
        sid for sid in candidates
        if location in _meta_for(sid).get("location", ("home", "gym"))
    ]

    # Collect already-scheduled session IDs (skip done/skipped)
    scheduled: set[str] = set()
    for day in (plan.get("weeks") or [{}])[0].get("days", []):
        for s in day.get("sessions", []):
            if s.get("status") not in ("done", "skipped"):
                scheduled.add(s.get("session_id", ""))

    from backend.engine.stimulus import is_finger_high

    # Determine hard cap
    hard_cap = _safe_hard_cap(plan.get("profile_snapshot"))
    hard_count = 0
    finger_adjacent = False
    for day in (plan.get("weeks") or [{}])[0].get("days", []):
        if any((s.get("tags") or {}).get("hard") and s.get("status") != "done" for s in day.get("sessions", [])):
            hard_count += 1
        # Check if adjacent day has a finger-HIGH session (A327: the 48 h gap
        # is high–high; a low finger session never pushes a suggestion down)
        try:
            target_d = _parse_date(target_date)
            day_d = _parse_date(day["date"])
            if abs((target_d - day_d).days) <= _recovery_gap(plan) and day["date"] != target_date:
                if any(is_finger_high(s) for s in day.get("sessions", [])):
                    finger_adjacent = True
        except (KeyError, ValueError):
            logger.warning("Failed to check finger adjacency for target_date=%s", target_date)

    # Check if target_date follows a hard day (within recovery gap)
    follows_hard = False
    try:
        target_d = _parse_date(target_date)
        gap = _recovery_gap(plan)
        for i in range(1, gap + 1):
            check_date = (target_d - timedelta(days=i)).isoformat()
            for day in (plan.get("weeks") or [{}])[0].get("days", []):
                if day.get("date") == check_date:
                    if any((s.get("tags") or {}).get("hard") for s in day.get("sessions", [])):
                        follows_hard = True
                    break
            if follows_hard:
                break
    except (KeyError, ValueError):
        logger.warning("Failed to check hard-day adjacency for target_date=%s", target_date)

    # Score each candidate
    scored: List[tuple] = []
    for sid in candidates:
        meta = _meta_for(sid)
        score = 0

        # +10 if not already in week
        if sid not in scheduled:
            score += 10

        # +5 if recovery/complementary after hard day
        if follows_hard and not meta.get("hard") and meta.get("intensity") in ("low", "medium"):
            score += 5

        # -1000 if hard and hard cap reached
        if meta.get("hard") and hard_count >= hard_cap:
            score -= 1000

        # -1000 if finger-high and adjacent day has finger-high (A327)
        if meta.get("finger") and meta.get("finger_load", "high") == "high" and finger_adjacent:
            score -= 1000

        # Reason string for UX
        reason_parts = []
        if sid not in scheduled:
            reason_parts.append("adds variety")
        if follows_hard and not meta.get("hard"):
            reason_parts.append("good after a hard day")
        if meta.get("hard"):
            reason_parts.append("high intensity")
        reason = "; ".join(reason_parts) if reason_parts else "available"

        scored.append((score, sid, meta, reason))

    # Sort: highest score first, then alphabetical by session_id for determinism
    scored.sort(key=lambda t: (-t[0], t[1]))

    results: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for _score, sid, meta, reason in scored:
        if sid in seen:
            continue
        seen.add(sid)
        results.append({
            "session_id": sid,
            "intensity": meta.get("intensity", "medium"),
            "estimated_load_score": _INTENSITY_TO_LOAD.get(meta.get("intensity", "medium"), 40),
            "reason": reason,
        })
        if len(results) >= max_suggestions:
            break

    return results


def apply_day_add(
    plan: Dict[str, Any],
    *,
    session_id: str,
    target_date: str,
    slot: str = "evening",
    location: str,
    phase_id: Optional[str] = None,
    gym_id: Optional[str] = None,
    force: bool = False,
    prev_days: Optional[Sequence[Dict[str, Any]]] = None,
    today: Optional[str] = None,
    state: Optional[Dict[str, Any]] = None,
) -> tuple:
    """Append a session to an existing day (quick-add).

    Returns ``(updated_plan, warnings, adjustments)``.

    A301 (guards are alerts): the session is added as asked and NOTHING else
    in the week moves — no day+1 ripple, no reconcile downshift of the engine's
    sessions nearby, no neighbour guard on the added session itself (B287 /
    B366 / A254 used to rewrite one or the other). ``adjustments`` is always
    empty (kept for the response contract); ``warnings`` carries the guard
    alerts that involve the added session (``guards_v1``), plus the weekly hard
    cap message. *force* is a no-op compatibility flag: every quick-add is
    applied, so there is nothing left to force. *prev_days* / *today* only
    feed the alerts (Sunday→Monday gap; nothing before today is flagged);
    *state* too (heavy-pull loads read against the athlete's 1RM, pre-trip) —
    the router passes it so ``warnings`` agree with its ``guard_warnings``.
    """
    del force  # A301: compatibility only — the add always goes through.
    # --- Input validation ---
    if not session_id:
        raise ValueError("apply_day_add: session_id must be a non-empty string")
    if session_id not in _SESSION_META:
        raise ValueError(f"apply_day_add: unknown session_id '{session_id}'")
    try:
        datetime.strptime(target_date, "%Y-%m-%d")
    except (ValueError, TypeError) as exc:
        raise ValueError(f"apply_day_add: invalid target_date '{target_date}', expected YYYY-MM-DD") from exc

    updated = deepcopy(plan)
    updated.setdefault("adaptations", [])
    target_day = _find_day(updated, target_date)

    # Slot conflict check (sessions + other_activity slot)
    for s in target_day.get("sessions", []):
        if s.get("slot") == slot:
            raise ValueError(f"Slot '{slot}' already occupied on {target_date}")
    if slot in other_activity_slots(target_day):
        raise ValueError(f"Slot '{slot}' already occupied by other activity on {target_date}")

    meta = _meta_for(session_id)
    effective_phase = phase_id or (updated.get("profile_snapshot") or {}).get("phase_id", "base")
    effective_gym_id = gym_id or (_default_gym_id_from_plan(updated) if location == "gym" else None)

    new_session = {
        "slot": slot,
        "session_id": session_id,
        "location": location,
        "gym_id": effective_gym_id,
        "phase_id": effective_phase,
        "intensity": meta["intensity"],
        "estimated_load_score": _INTENSITY_TO_LOAD.get(meta["intensity"], 40),
        "constraints_applied": ["quick_add"],
        "tags": {"hard": meta["hard"], "finger": meta["finger"], **({"test": True} if meta.get("test") else {})},
        "explain": ["user quick-add session", f"added_session={session_id}"],
    }

    target_day.setdefault("sessions", []).append(new_session)
    target_day["sessions"].sort(key=_session_sort_key)

    warnings = _hard_cap_warnings(updated) + _guard_messages(
        updated, prev_days, today, target_date, slot, skip_codes=("hard_cap",), state=state,
    )

    updated["adaptations"].append({
        "type": "quick_add",
        "target_date": target_date,
        "session_id": session_id,
        "slot": slot,
        "adjustments": [],
    })

    return (updated, warnings, [])


def _hard_cap_warnings(p: Dict[str, Any]) -> List[str]:
    """The weekly hard-cap message of quick-add (a warning, never a block)."""
    out: List[str] = []
    hard_cap = _safe_hard_cap(p.get("profile_snapshot"))
    hard_count = sum(
        1 for d in p["weeks"][0]["days"]
        # B367: same counting as _enforce_caps (done counts, skipped not).
        if any(_counts_as_hard(s) for s in d.get("sessions", []))
    )
    if hard_count > hard_cap:
        out.append(f"Hard session count ({hard_count}) exceeds weekly cap ({hard_cap})")
    return out


def _guard_messages(
    plan: Dict[str, Any],
    prev_days: Optional[Sequence[Dict[str, Any]]],
    today: Optional[str],
    date_iso: str,
    slot: Optional[str],
    *,
    skip_codes: Sequence[str] = (),
    state: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """A301: the messages of the guard alerts that involve the session the
    user just placed at *date_iso* / *slot* (flagged, or the other side)."""
    from backend.engine import guards_v1

    try:
        alerts = guards_v1.evaluate(plan, prev_days, today, state)
    except Exception:  # an alert never breaks a user action
        logger.warning("A301: guard alerts failed", exc_info=True)
        return []
    return [
        w["message"] for w in alerts
        if w.get("code") not in skip_codes and guards_v1.involves(w, date_iso, slot)
    ]


def _recompute_day_status(day: Dict[str, Any]) -> None:
    """Derive day-level status from sessions, outdoor, and other-activity statuses."""
    statuses = [s.get("status") for s in (day.get("sessions") or [])]

    outdoor_st = day.get("outdoor_session_status")
    if outdoor_st == "done":
        statuses.append("done")
    elif outdoor_st is not None:
        statuses.append(None)  # blocks "done" until outdoor is completed

    # B276: a day is "done" only when every other activity is completed.
    for oa in normalize_other_activities(day):
        if oa.get("status") in ("done", "completed"):
            statuses.append("done")
        else:
            statuses.append(None)  # blocks "done" until this activity is completed

    if not statuses:
        day.pop("status", None)
        return
    if all(st == "done" for st in statuses):
        day["status"] = "done"
    elif all(st == "skipped" for st in statuses):
        day["status"] = "skipped"
    elif all(st in ("done", "skipped") for st in statuses):
        day["status"] = "done"
    else:
        day.pop("status", None)


def _is_preservable(session: Dict[str, Any]) -> bool:
    """Return True if *session* should survive a plan regeneration.

    B369: done/skipped (history) or user-owned (``user_owned.is_user_owned``:
    forced, custom, quick-add, override, key re-schedule, moved, custom/generated
    add, ``_user_edited``). It used to be done/skipped/quick-add only, so every
    other thing the user put on the plan was lost on regeneration.
    """
    return _uo.is_preservable(session)


def _preserve_floor(plan: Dict[str, Any], today: Optional[str] = None) -> str:
    """B287: canonical ``preserve_before`` floor for in-place regenerations.

    ``max(today, plan.start_date)`` — days strictly before this floor are copied
    wholesale from the old plan and can never be rewritten:

    - regenerating the CURRENT week → floor is today, so Mon..yesterday are frozen
      and only the remaining days are re-planned;
    - regenerating a FUTURE week → floor is that week's Monday (no day precedes
      it), so nothing is force-copied, while the session-level merge still keeps
      any day the user completed ahead of time (``_is_preservable``).

    Past weeks never reach this helper: they are rejected upstream by the B257
    guard on ``/override`` and ``/events``.
    """
    today_str = today or datetime.now().strftime("%Y-%m-%d")
    start = plan.get("start_date") or ""
    # Both operands are ISO dates → lexicographic max is chronological max.
    return max(today_str, start) if start else today_str


def _session_sort_key(s: Dict[str, Any]) -> tuple:
    return (
        SLOTS.index(s.get("slot") if s.get("slot") in SLOTS else "evening"),
        s.get("priority", 99),
        s.get("session_id", ""),
    )


#: Adaptation type of the guard alerts a regeneration used to raise (B369
#: review). B414: no longer written — the planner respects the finger gap, the
#: hard gap and the hard cap around the user's sessions (B369-P6 point 1) and
#: the alerts of the week are guards_v1's, at read time. A record left by an
#: older regeneration is dropped by the next merge.
_LEGACY_REGEN_GUARD_WARNINGS = "regeneration_guard_warnings"


def _skips_days(plan: Dict[str, Any], preserve_date: Any) -> bool:
    """Does *preserve_date* fall after the Monday of *plan*'s week and within
    it — i.e. did the planner skip some of its days?"""
    try:
        start = datetime.strptime(str(plan.get("start_date") or ""), "%Y-%m-%d").date()
    except ValueError:
        return False
    return start < preserve_date <= start + timedelta(days=6)


def _merge_user_content(
    old_plan: Dict[str, Any],
    new_plan: Dict[str, Any],
    preserve_before: Optional[str] = None,
    prev_days: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """B369: the one merge every regeneration goes through.

    *old_plan* is the plan the user has been looking at, *new_plan* the freshly
    generated one for the SAME week (callers check ``start_date``; a different
    week is never merged — see ``merge_prev_week_sessions``). Days are matched by
    exact date only: no weekday fallback, so nothing done/skipped is ever
    re-stamped onto another date.

    - days before *preserve_before* → copied wholesale from *old_plan* (past
      days are immutable);
    - the *preserve_before* day itself with a done session or a done outdoor
      day → copied wholesale;
    - B379: a day the user owns wholesale (``user_owned.engine_free_dates``:
      an outdoor day declared on the plan — spot, pitch ladder, outdoor block
      planned/done — or a whole-day override) → copied wholesale too, so a
      planned crag day never receives an engine session;
    - every other day → the generated day, plus every preservable session of
      the old day (done/skipped/user-owned) byte-identical in its slot. An
      engine session the user removed (or moved away), and every engine
      session of a day the user replaced wholesale with an override, does not
      come back;
    - the day-level outdoor / other-activity fields of the old day are kept;
    - ``adaptations`` (the record of the user's removals) is carried forward,
      so the NEXT regeneration still honours them.

    *prev_days* is accepted and unused since B414 (it fed the post-merge guard
    probe; the planner now respects the gaps and the cap around the user's
    sessions itself, B369-P6 point 1).
    """
    result = deepcopy(new_plan)

    preserve_date = (
        datetime.strptime(preserve_before, "%Y-%m-%d").date()
        if preserve_before
        else None
    )

    old_by_date: Dict[str, Dict[str, Any]] = {}
    for day in (old_plan.get("weeks") or [{}])[0].get("days", []):
        d = day.get("date")
        if d:
            old_by_date[d] = day

    removed = _uo.removed_refs(old_plan)
    emptied = _uo.slot_emptied(_uo.removal_records(old_plan))
    whole_day = set(_uo.whole_day_override_dates(old_plan))
    # B379: a day the user owns wholesale (outdoor declared on the plan, or a
    # whole-day override) is copied exactly as it was — no engine session
    # lands on a planned crag day.
    engine_free = set(_uo.engine_free_dates(old_plan))

    new_days = (result.get("weeks") or [{}])[0].get("days", [])
    copied: set = set()  # indices copied wholesale: byte-identical, no recompute
    for i, day in enumerate(new_days):
        date_key = day.get("date")
        if not date_key:
            continue
        try:
            day_d = datetime.strptime(date_key, "%Y-%m-%d").date()
        except ValueError:
            continue
        old_day = old_by_date.get(date_key)

        if old_day is not None and preserve_date:
            # B114: days before preserve_before → copy wholesale (exact date).
            if day_d < preserve_date:
                new_days[i] = deepcopy(old_day)
                copied.add(i)
                continue
            # Bug 2: today with a completed session / outdoor → copy wholesale.
            if day_d == preserve_date and (
                any(s.get("status") == "done" for s in old_day.get("sessions", []))
                or old_day.get("outdoor_session_status") == "done"
            ):
                new_days[i] = deepcopy(old_day)
                copied.add(i)
                continue

        # B379: from preserve_before on, a day the user owns wholesale keeps
        # the old day exactly (its sessions, its outdoor block, its status).
        if old_day is not None and date_key in engine_free:
            new_days[i] = deepcopy(old_day)
            copied.add(i)
            continue

        # Engine sessions of the generated day the user took out.
        engine = list(day.get("sessions") or [])
        if date_key in whole_day:
            engine = []
        else:
            day_removed = [(r, sl) for (d, r, sl) in removed if d == date_key]
            if day_removed:
                engine = [
                    s for s in engine
                    if not any(_uo.ref_matches(s, r, sl) for (r, sl) in day_removed)
                ]
            # B382: a slot the user emptied stays empty — no engine session
            # goes back into it, whatever its id.
            if emptied:
                engine = [s for s in engine if (date_key, s.get("slot")) not in emptied]

        if old_day is None:
            if len(engine) != len(day.get("sessions") or []):
                day["sessions"] = engine
            continue

        kept = [deepcopy(s) for s in old_day.get("sessions", []) if _uo.is_preservable(s)]
        kept_slots = {s.get("slot") for s in kept}
        # B369 review: an engine session leaves the day only through a recorded
        # removal (above). A slot that holds a kept session gives the engine
        # back only what the old day still had there next to it: a slot the
        # engine shared with the user (generated_add / quick-add appended next
        # to the planned session) keeps the engine's session; a slot where the
        # user's session took the engine's place (skip stub, done, edit) does
        # not get a second one.
        engine_slots = {
            s.get("slot") for s in old_day.get("sessions", []) if not _uo.is_preservable(s)
        }
        merged = [
            s for s in engine
            if s.get("slot") not in kept_slots or s.get("slot") in engine_slots
        ] + kept
        if kept or len(engine) != len(day.get("sessions") or []):
            merged.sort(key=_session_sort_key)
            day["sessions"] = merged

        extras = {k: deepcopy(old_day[k]) for k in _DAY_LEVEL_FIELDS if k in old_day}
        if extras:
            day.update(extras)

    # Recompute day-level status from merged sessions (B98) — not on a day
    # copied wholesale: a past day stays exactly as it was (B369).
    for i, day in enumerate(new_days):
        if i not in copied:
            _recompute_day_status(day)

    # B164: restore planned_load from old plan (regen calculates only future
    # days). B369 review: only when this regeneration really skipped days of
    # the week (preserve_before inside it) — a stale future week regenerated
    # with a new structure keeps its fresh summary.
    if preserve_date is not None and _skips_days(result, preserve_date):
        old_summary = old_plan.get("weekly_load_summary") or {}
        old_planned = old_summary.get("planned_load") or old_summary.get("total_load")
        if old_planned is not None:
            result.setdefault("weekly_load_summary", {})["planned_load"] = old_planned

    # B369: the user's removals stay on record for the next regeneration.
    # B414: a guard-alert record of an older regeneration is not carried
    # (none is written any more: the planner respects the gaps and the cap
    # around the user's sessions, B369-P6 point 1).
    old_adaptations = [
        a for a in old_plan.get("adaptations") or []
        if not (isinstance(a, dict) and a.get("type") == _LEGACY_REGEN_GUARD_WARNINGS)
    ]
    if old_adaptations:
        result["adaptations"] = deepcopy(old_adaptations) + list(result.get("adaptations") or [])

    # B369: monotonic across regenerations (it used to restart from the fresh
    # plan's 1 → always 2).
    result["plan_revision"] = max(
        int(old_plan.get("plan_revision") or 1), int(result.get("plan_revision") or 1)
    ) + 1
    return result


def merge_prev_week_sessions(
    prev_plan: Dict[str, Any],
    new_plan: Dict[str, Any],
    preserve_before: Optional[str] = None,
    prev_days: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Merge the user's content of a stashed plan into a regenerated week.

    B369/P5: a stashed plan of a DIFFERENT week is discarded — the new plan is
    returned unchanged. The weekday fallback (B114) used to copy done/skipped
    sessions and completed outdoor days of another week onto the same weekday
    of this one: training history that never happened, on future dates.
    """
    if not prev_plan or prev_plan.get("start_date") != new_plan.get("start_date"):
        if prev_plan:
            logger.warning(
                "merge_prev_week_sessions: stashed plan is for week %r, not %r — discarded",
                prev_plan.get("start_date"), new_plan.get("start_date"),
            )
        return deepcopy(new_plan)
    return _merge_user_content(prev_plan, new_plan, preserve_before, prev_days)


_DAY_LEVEL_FIELDS = (
    "outdoor_spot_name", "outdoor_spot_id", "outdoor_discipline",
    "outdoor_session_status",
    # B372 (B-OUTDOOR-LOAD-FIELD-DROP): written by ``complete_outdoor``, read by
    # the heatmap and by the guard alerts (``stimulus.outdoor_fatigue_days``).
    "outdoor_load_score",
    # A265: the day's pitch ladder (grades / attempts / rests). Lives at day
    # level like the rest of the outdoor block, so it MUST be preserved here —
    # a field missing from this tuple is dropped on the next week regeneration,
    # silently (the B276 / D263 failure mode).
    "outdoor_plan",
    # B276: new canonical list form. Legacy scalars kept for preserved
    # pre-B276 days that were never re-touched (single source: whichever exists).
    "other_activities",
    "other_activity", "other_activity_name",
    "other_activity_slot", "other_activity_status",
    "other_activity_feedback", "other_activity_load",
    "other_activity_duration_minutes",
)


def regenerate_preserving_completed(
    old_plan: Dict[str, Any],
    new_plan: Dict[str, Any],
    preserve_before: Optional[str] = None,
    prev_days: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Merge the user's content of *old_plan* into *new_plan* (same week).

    B369: done/skipped AND user-owned sessions survive, the user's removals are
    honoured — the same merge as ``merge_prev_week_sessions``
    (``_merge_user_content``). Days before *preserve_before* are copied
    wholesale from *old_plan*.
    """
    if old_plan.get("start_date") and new_plan.get("start_date") and (
        old_plan.get("start_date") != new_plan.get("start_date")
    ):
        raise ValueError(
            f"regenerate_preserving_completed: old plan is week {old_plan.get('start_date')!r}, "
            f"new plan is week {new_plan.get('start_date')!r}"
        )
    return _merge_user_content(old_plan, new_plan, preserve_before, prev_days)


def _adjustment(day_date: str, session: Dict[str, Any], previous_id: str, reason: str) -> Dict[str, Any]:
    """B287/R-5: machine-readable record of a reconciliation downshift.

    ``reason`` reuses the exact ``constraints_applied`` vocabulary already
    stamped on the session, so caller and payload share one source of truth.
    """
    return {
        "date": day_date,
        "slot": session.get("slot"),
        "action": "downgraded",
        "reason": reason,
        "previous_session_id": previous_id,
        "session_id": session.get("session_id"),
    }


def _is_rewritable(session: Dict[str, Any]) -> bool:
    """May a deterministic guard replace this session with a lighter one?

    Single source of truth for both downshifters (finger spacing and hard cap),
    which had grown the same list of exemptions independently.

    Three reasons a session is off-limits:

    * ``done`` / ``skipped`` — B287/R-8: past sessions are immutable, and the
      tendons do not care whether the entry is ticked.
    * ``forced`` — A254: the user explicitly asked for it, at their own risk.
    * ``is_custom`` — **B345**. This one is new and is what makes deriving real
      tags safe. The downshifters work by ``session.update({"session_id":
      "regeneration_easy", …})``, which on a user-authored session does not
      replace it cleanly: ``is_custom``, ``custom_session_id`` and
      ``exercises`` stay attached to a session_id that now claims to be
      recovery. The user's hand-written work vanishes from the card and what is
      left is an incoherent hybrid. So a custom session **constrains** the days
      around it — which is the whole point of giving it honest tags — but is
      never rewritten.

    Note the asymmetry is deliberate: exempt from rewriting is NOT exempt from
    counting. A custom finger session still anchors the 48h gap and still
    consumes a slot of the weekly hard cap, so the engine's own sessions move
    around it instead.
    """
    if session.get("status") in ("done", "skipped"):
        return False
    if session.get("forced"):
        return False
    if session.get("is_custom"):
        return False
    return True


def _frozen(day: Dict[str, Any], frozen_before: Optional[str]) -> bool:
    """A294 review: a day before *frozen_before* (the athlete's today) is past.

    Its sessions are immutable even when nobody ticked them (status still
    ``planned``): the guards may count them, never rewrite them. ``None`` keeps
    the pre-A294 behaviour for every caller that does not pass a today.
    """
    return bool(frozen_before) and str(day.get("date") or "") < str(frozen_before)


def _counts_as_hard(session: Dict[str, Any]) -> bool:
    """B367: a session that occupies a hard day for the weekly cap.

    Done sessions COUNT — the athlete really trained hard that day (the cap
    used to skip them, so after two completed hard days the week had room for
    two more). Skipped stubs never happened and never count (their tags are
    already non-hard; the explicit check keeps that true for any skipped
    session).
    """
    return bool((session.get("tags") or {}).get("hard")) and session.get("status") != "skipped"


def _enforce_caps(plan: Dict[str, Any], frozen_before: Optional[str] = None) -> List[Dict[str, Any]]:
    """Downshift hard sessions beyond the weekly cap. Returns what it changed.

    B367: every hard day counts (``_counts_as_hard``) — done ones included. The
    selection used to skip ``status == "done"``, so after two completed hard
    days the week had room for two more. Which days are downshifted is
    unchanged: the days past the cap position, latest first, and only their
    rewritable sessions — a protected session there (done / custom / forced /
    frozen) is kept, as A254 "add hard anyway" expects.
    """
    adjustments: List[Dict[str, Any]] = []
    hard_cap = _safe_hard_cap(plan.get("profile_snapshot"))
    days = plan["weeks"][0]["days"]
    hard_days = [d for d in days if any(_counts_as_hard(s) for s in d.get("sessions") or [])]
    if len(hard_days) > hard_cap:
        for day in reversed(hard_days[hard_cap:]):
            if _frozen(day, frozen_before):
                continue
            for session in day.get("sessions") or []:
                tags = session.get("tags") or {}
                # B345: the exemptions (done/skipped per B287/R-8, forced per
                # A254, custom per B345) now live in one place. All of them
                # still COUNT as hard days in the selection above (B367: done
                # included), so the cap is genuinely honoured for everything else.
                if not _is_rewritable(session):
                    continue
                if tags.get("hard"):
                    recovery_meta = _meta_for("regeneration_easy")
                    _previous_id = session.get("session_id")
                    session.update(
                        {
                            "downshifted_from": _previous_id,  # A294
                            "session_id": "regeneration_easy",
                            "intensity": recovery_meta["intensity"],
                            "tags": {"hard": False, "finger": False},
                            # B369 review: a rewritten user session stays the user's.
                            "constraints_applied": _uo.carry_user_markers(session, ["hard_cap_downshift"]),
                            "explain": ["hard cap exceeded after replanning", "deterministic downshift"],
                        }
                    )
                    adjustments.append(
                        _adjustment(day.get("date", ""), session, _previous_id, "hard_cap_downshift")
                    )
    return adjustments


def _seed_finger_date(prev_days: Optional[Sequence[Dict[str, Any]]]) -> Optional[Any]:
    """B287/R-5: latest finger day in the *preceding* week, for cross-week spacing.

    The in-week scan ignores ``status == "done"`` sessions, but the seed must
    NOT: a finger session actually performed last Sunday is exactly the one that
    has to block Monday. The 48h gap is injury protection — what happened counts
    more than what is still planned.
    """
    latest = None
    for day in prev_days or []:
        if not any((s.get("tags") or {}).get("finger") for s in day.get("sessions") or []):
            continue
        try:
            d = _parse_date(day["date"])
        except (KeyError, ValueError):
            continue
        if latest is None or d > latest:
            latest = d
    return latest


def _enforce_no_consecutive_finger(
    plan: Dict[str, Any],
    prev_days: Optional[Sequence[Dict[str, Any]]] = None,
    frozen_before: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Enforce the finger recovery gap. Returns what it changed.

    *prev_days* seeds the scan with the trailing days of the previous week so
    the Sunday→Monday boundary is checked too (the planner already seeds itself
    this way; the replanner used to start every scan blind at Monday).
    """
    adjustments: List[Dict[str, Any]] = []
    days = plan["weeks"][0]["days"]
    last_finger_date = _seed_finger_date(prev_days)
    for day in days:
        cur = _parse_date(day["date"])
        finger_sessions = [s for s in day.get("sessions") or [] if (s.get("tags") or {}).get("finger")]

        # B287/R-8: a finger session that was actually PERFORMED constrains the
        # following days exactly like a planned one — the tendons don't care
        # whether the entry is ticked. The old scan excluded status == "done"
        # from the whole computation, so a finger session completed on Tuesday
        # never became the anchor and a Wednesday quick-add sailed through the
        # 48h gap. Skipped sessions never happened, so they constrain nothing.
        constrains = [s for s in finger_sessions if s.get("status") != "skipped"]
        # ...but only sessions that are neither done nor skipped may be REWRITTEN.
        # The inner loop used to downshift every finger session on the day,
        # completed ones included, silently rewriting immutable history.
        # A254: a user-forced session is likewise exempt from rewriting (kept at
        # the user's own risk) — but it still constrains the following days below.
        # B345: same exemption list as the hard cap, via _is_rewritable —
        # which now also spares user-authored (custom / coach ad-hoc) sessions.
        # A294 review: a past day (before *frozen_before*) is immutable even when
        # unmarked — it still constrains, it is never rewritten.
        frozen = _frozen(day, frozen_before)
        downshiftable = [] if frozen else [s for s in finger_sessions if _is_rewritable(s)]

        violates = bool(constrains) and last_finger_date is not None \
            and (cur - last_finger_date).days <= _recovery_gap(plan)

        if violates and downshiftable:
            for session in downshiftable:
                recovery_meta = _meta_for("regeneration_easy")
                _previous_id = session.get("session_id")
                session.update(
                    {
                        "downshifted_from": _previous_id,  # A294
                        "session_id": "regeneration_easy",
                        "intensity": recovery_meta["intensity"],
                        "tags": {"hard": False, "finger": False},
                        "constraints_applied": _uo.carry_user_markers(session, ["finger_spacing_downshift"]),
                        "explain": ["no consecutive finger days", "deterministic downshift"],
                    }
                )
                adjustments.append(
                    _adjustment(day.get("date", ""), session, _previous_id, "finger_spacing_downshift")
                )
            # The day stops being an anchor only if EVERY finger session on it
            # was actually rewritten. Anything the guard could not touch — an
            # immutable done session, an A254-forced one, or (B345) a
            # user-authored custom one — still constrains what follows. The
            # tendons don't care why the guard kept its hands off.
            if not frozen and all(_is_rewritable(s) for s in constrains):
                continue

        if constrains:
            last_finger_date = cur
    return adjustments


def _reconcile(
    plan: Dict[str, Any],
    prev_days: Optional[Sequence[Dict[str, Any]]] = None,
    frozen_before: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Run both enforcers. Returns the aggregated list of downshifts.

    A294 review: *frozen_before* (ISO today) makes every day before it
    immutable for both enforcers — it counts, it is never rewritten.

    A301: no user action calls this on the real plan any more (guards are
    alerts — ``guards_v1``). B414: nor does the regeneration (its post-merge
    probe ``_regen_guard_warnings`` is gone); no engine caller is left — the
    enforcers stay pinned by their tests (b287, b165b, b367) until a brief
    removes them.
    """
    adjustments = _enforce_no_consecutive_finger(plan, prev_days=prev_days, frozen_before=frozen_before)
    adjustments.extend(_enforce_caps(plan, frozen_before=frozen_before))
    return adjustments


def apply_events(
    plan: Dict[str, Any],
    events: Sequence[Dict[str, Any]],
    *,
    availability: Optional[Dict[str, Any]] = None,
    planning_prefs: Optional[Dict[str, Any]] = None,
    gyms: Optional[List[Dict[str, Any]]] = None,
    custom_sessions: Optional[List[Dict[str, Any]]] = None,
    prev_days: Optional[Sequence[Dict[str, Any]]] = None,
    today: Optional[str] = None,
    home_equipment: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Apply *events* to a copy of *plan*.

    B414 (A319-CHANGE-GYM): *home_equipment* is the athlete's saved home kit
    (``state.equipment.home``, the planner's reading: None = unknown, a list =
    what is there, even empty). ``change_gym`` to home checks it when the event
    carries no ``home_equipment`` of its own (the app never sends one).

    A301 (guards are alerts): every event is a user action, and after it
    NOTHING the user did not touch is rewritten — no final reconcile (finger
    gap / hard cap downshifts), no outdoor ripple on the next day, no finger
    compensation after a change of gym. What the guards object to is computed
    at read time by ``guards_v1.evaluate`` and returned next to the plan.
    *prev_days* and *today* are kept in the signature for the callers (they
    feed those alerts on the router side); *prev_days* no longer changes the
    plan.

    A326: ``change_gym`` keeps the stimulus of a session its new place cannot
    host (``_find_gym_change_replacement``); at home it reads the keys still
    open this week, where a planned session counts from *today* on (every
    planned session when *today* is None) — the write and the /events dry run
    pass the same *today*.
    """
    # A301: alerts only, computed by the caller. A315: *today* still bounds
    # undo_auto_reschedule (a past re-schedule is never taken back).
    del prev_days
    updated = deepcopy(plan)
    updated.setdefault("adaptations", [])

    for event in events:
        event_type = event.get("event_type")
        # B369: what goes into the adaptations log (move_session enriches it).
        log_event = event
        if event_type == "move_session":
            from_date = event.get("from_date")
            to_date = event.get("to_date")
            to_slot = event.get("to_slot")
            if not from_date:
                raise ValueError("move_session requires 'from_date'")
            if not to_date:
                raise ValueError("move_session requires 'to_date'")
            if not to_slot:
                raise ValueError("move_session requires 'to_slot'")
            from_day = _find_day(updated, from_date)
            # B120: block moving completed/skipped sessions (immutability pillar)
            ref = event.get("session_ref")
            from_slot = event.get("from_slot")
            for s in from_day.get("sessions") or []:
                if _session_matches(s, session_ref=ref, slot=from_slot):
                    if s.get("status") in ("done", "skipped"):
                        raise ValueError(
                            f"Cannot move a session with status '{s['status']}'"
                        )
                    break
            to_day = _find_day(updated, to_date)
            # A301: the destination slot is the target of the move, so a
            # planned session there (engine or the user's) is replaced — but
            # never a done/skipped one (immutability pillar).
            for s in to_day.get("sessions") or []:
                if s.get("slot") == to_slot and s.get("status") in ("done", "skipped"):
                    raise ValueError(
                        f"Cannot move onto {to_date} {to_slot}: the session there is '{s['status']}'"
                    )
            moved = _extract_session(from_day, session_ref=ref, slot=from_slot)
            # B369: a moved session is the user's — a regeneration keeps it
            # where it was put, and the log names what left the source slot so
            # the regenerated source day does not get it back.
            _ca = list(moved.get("constraints_applied") or [])
            if "user_moved" not in _ca:
                moved["constraints_applied"] = _ca + ["user_moved"]
            log_event = {**event, "moved_session_id": moved.get("session_id")}
            replaced = _insert_or_replace(to_day, moved, to_slot)
            if replaced is not None:
                # B369 review: the move overwrote what sat in the target slot —
                # a removal the next regeneration must honour too.
                log_event["replaced_session_id"] = replaced.get("session_id")

            # B354: the slot the user vacated stays empty. It used to be refilled
            # with regeneration_easy (or complementary_conditioning next to a hard
            # session) — a session nobody asked for, which read as the app
            # rearranging the week behind the user's back. Moving a session is an
            # explicit edit: what is left behind is rest. A301: the 48h finger
            # gap and the hard cap only raise alerts (guards_v1).
            if not from_day.get("sessions"):
                from_day.pop("status", None)

        elif event_type == "remove_session":
            day = _find_day(updated, event["date"])
            session_ref = event.get("session_ref")
            slot = event.get("slot")
            # Block removal of done/skipped sessions
            for s in day.get("sessions") or []:
                if _session_matches(s, session_ref=session_ref, slot=slot):
                    if s.get("status") in ("done", "skipped"):
                        raise ValueError(
                            f"Cannot remove a session with status '{s['status']}'"
                        )
                    break
            removed_s = _extract_session(day, session_ref=session_ref, slot=slot)
            # B382: the log names the slot the session really sat in (the app
            # sends the session id only) and whether it was the user's own, so
            # a regeneration keeps the slot empty instead of filling it with a
            # different session id. The event itself is left untouched.
            log_event = {**event, "removed_slot": removed_s.get("slot"),
                         "removed_owned": _uo.is_user_owned(removed_s)}
            # If no sessions left, clear day-level status
            if not day.get("sessions"):
                day.pop("status", None)

        elif event_type == "mark_skipped":
            day = _find_day(updated, event["date"])
            removed = _extract_session(day, session_ref=event.get("session_ref"), slot=event.get("slot"))
            slot = removed.get("slot") or event.get("slot") or "evening"
            recovery = _build_fill_session(updated, day, slot, kind="recovery", replaces=removed)
            recovery["status"] = "skipped"
            # A294: the stub keeps the id and tags of what was skipped — the
            # key-session status needs them, and the completion log has no slot.
            if removed.get("session_id"):
                recovery["skipped_session_id"] = removed.get("session_id")
                recovery["skipped_tags"] = dict(removed.get("tags") or {})
            # B367: the session itself travels with the stub, so undoing the
            # skip restores it (custom exercises, resolved prescription and all)
            # instead of leaving a planned regeneration_easy behind.
            recovery["skipped_original"] = deepcopy(removed)
            day.setdefault("sessions", []).append(recovery)
            _recompute_day_status(day)

        elif event_type == "mark_done":
            day = _find_day(updated, event["date"])
            for s in day.get("sessions") or []:
                if _session_matches(s, session_ref=event.get("session_ref"), slot=event.get("slot")):
                    s["status"] = "done"
                    break
            else:
                # B414 (ORPHAN): nothing on that day matches — refuse instead
                # of logging a completion for a session that is not there.
                raise SessionNotInPlan(event.get("date"), event.get("session_ref"), event.get("slot"))
            _recompute_day_status(day)

        elif event_type == "mark_planned":
            # B192: undo must clear ALL feedback-derived fields on the session,
            # not just `status`. Leaving `actual_exercises`, `feedback_summary`,
            # `exercise_feedback`, `session_duration_seconds` populated caused
            # ghost "OK" pills + "Completed · ~NN min" text after undo.
            #
            # NOT reverted on purpose: working_loads mutations from
            # progression_v1.apply_feedback (closed-loop adaptation). Reversing
            # closed-loop is complex and undo is rare — trade-off accepted.
            # Append-only logs (feedback_log) also stay intact.
            day = _find_day(updated, event["date"])
            matched = False
            s = undo_target(day, session_ref=event.get("session_ref"), slot=event.get("slot"))
            if s is not None and s.get("status") == "skipped" and (
                s.get("skipped_original") or s.get("skipped_session_id") in _SESSION_META
            ):
                # B367: undoing a skip puts back the session that was skipped,
                # not the regeneration_easy stub that stood in for it.
                sessions = day["sessions"]
                sessions[sessions.index(s)] = _restore_skipped(updated, s)
                sessions.sort(key=lambda x: (SLOTS.index(x.get("slot") if x.get("slot") in SLOTS else "evening"),
                                             x.get("priority", 99), x.get("session_id", "")))
                matched = True
            elif s is not None:
                s.pop("status", None)
                # B367: a legacy stub (no original to restore) stops claiming a skip.
                for _k in ("skipped_session_id", "skipped_tags", "skipped_original"):
                    s.pop(_k, None)
                for _k in (
                    "actual_exercises",
                    "feedback_summary",
                    "exercise_feedback",
                    "session_duration_seconds",
                    "session_load_actual",  # B312: also feedback-derived
                ):
                    s.pop(_k, None)
                matched = True
            if not matched:
                logger.warning(
                    "mark_planned no-op: session not found (date=%r, session_ref=%r, slot=%r)",
                    event.get("date"), event.get("session_ref"), event.get("slot"),
                )
            # If any session is no longer done/skipped, clear day-level status
            if not all(s.get("status") in ("done", "skipped") for s in day.get("sessions") or []):
                day.pop("status", None)

        elif event_type == "complete_other_activity":
            # B276: keyed by slot; falls back to the sole activity when no slot.
            day = _find_day(updated, event["date"])
            items = ensure_other_activities_list(day)
            item = select_activity(items, event.get("slot"))
            if item is None:
                raise ValueError(f"Date {event['date']} is not an other-activity day")
            feedback = event.get("feedback", "ok")
            item["status"] = "completed"
            item["feedback"] = feedback
            item["load"] = COMPLEMENTARY_LOAD_MAP.get(feedback, COMPLEMENTARY_LOAD_OK)
            # B127: optional duration from user input
            if event.get("duration_minutes") is not None:
                item["duration_minutes"] = int(event["duration_minutes"])
            _recompute_day_status(day)

        elif event_type == "edit_other_activity":
            day = _find_day(updated, event["date"])
            items = ensure_other_activities_list(day)
            item = select_activity(items, event.get("slot"))
            if item is None:
                raise ValueError(f"Date {event['date']} is not an other-activity day")
            if event.get("activity_name") is not None:
                item["name"] = event["activity_name"]
            if event.get("feedback") is not None:
                feedback = event["feedback"]
                item["feedback"] = feedback
                item["load"] = COMPLEMENTARY_LOAD_MAP.get(feedback, COMPLEMENTARY_LOAD_OK)
            if event.get("duration_minutes") is not None:
                item["duration_minutes"] = int(event["duration_minutes"])

        elif event_type == "undo_other_activity":
            day = _find_day(updated, event["date"])
            items = ensure_other_activities_list(day)
            item = select_activity(items, event.get("slot"))
            if item is not None:
                item.pop("status", None)
                item.pop("feedback", None)
                item.pop("load", None)
                item.pop("duration_minutes", None)
            day.pop("status", None)

        elif event_type == "add_other_activity":
            day = _find_day(updated, event["date"])
            items = ensure_other_activities_list(day)
            slot = event.get("slot")
            name = event.get("activity_name")
            # One other-activity per slot: update in place if the slot is taken,
            # otherwise append a new item.
            existing = next((it for it in items if slot and it.get("slot") == slot), None)
            if existing is not None:
                if name:
                    existing["name"] = name
            else:
                new_item: Dict[str, Any] = {}
                if slot:
                    new_item["slot"] = slot
                if name:
                    new_item["name"] = name
                items.append(new_item)
            sort_other_activities(items)
            # A pending activity blocks the day from being "done".
            _recompute_day_status(day)

        elif event_type == "remove_other_activity":
            day = _find_day(updated, event["date"])
            items = ensure_other_activities_list(day)
            slot = event.get("slot")
            if slot:
                day["other_activities"] = [it for it in items if it.get("slot") != slot]
            else:
                # No slot → legacy behaviour: clear the whole day.
                day["other_activities"] = []
            if not day["other_activities"]:
                day.pop("other_activities", None)
            _recompute_day_status(day)

        elif event_type == "add_outdoor":
            # B341: a day can hold more than one crag (rare, but real — e.g. a
            # multi-sector day at Kalymnos). outdoor_spot_name stays a single
            # string for every existing consumer (day-card, coach prompt,
            # reports); a second, distinct spot is appended with " - " rather
            # than overwriting the first. spot_id keeps the first crag (it
            # drives weather/pitch-ladder lookups, which are single-spot);
            # discipline merges to "both" when the crags differ.
            day = _find_day(updated, event["date"])
            spot_name = event.get("spot_name")
            if not spot_name:
                raise ValueError("add_outdoor requires 'spot_name'")
            existing_name = day.get("outdoor_spot_name")
            existing_parts = [p.strip() for p in existing_name.split(" - ")] if existing_name else []
            # B360 — il placeholder non è una falesia: la prima falesia vera lo
            # SOSTITUISCE invece di accodarcisi ("Outdoor - Grande Grotta").
            # Filtra solo il placeholder, mai le vecchie etichette-intent: una
            # falesia che si chiama davvero "Volume" può esistere.
            if spot_name != OUTDOOR_SPOT_PLACEHOLDER:
                existing_parts = [p for p in existing_parts if p != OUTDOOR_SPOT_PLACEHOLDER]
            if spot_name not in existing_parts:
                existing_parts.append(spot_name)
            day["outdoor_spot_name"] = " - ".join(existing_parts)
            new_discipline = event.get("discipline", "both")
            existing_discipline = day.get("outdoor_discipline")
            if existing_discipline and existing_discipline != new_discipline:
                new_discipline = "both"
            day["outdoor_discipline"] = new_discipline
            if event.get("spot_id") and not day.get("outdoor_spot_id"):
                day["outdoor_spot_id"] = event["spot_id"]
            day["outdoor_session_status"] = "planned"

        elif event_type == "complete_outdoor":
            day = _find_day(updated, event["date"])
            if not day.get("outdoor_spot_name"):
                raise ValueError(f"Date {event['date']} has no outdoor session to complete")
            day["outdoor_session_status"] = "done"

            # Store the outdoor load score on the day. A301: no ripple any
            # more — a hard/finger session the day after a big outdoor day stays
            # as planned and guards_v1 raises ``post_outdoor`` instead.
            # ``allow_ripple`` (B343) is accepted and ignored.
            day["outdoor_load_score"] = event.get("outdoor_load_score", 0)

            _recompute_day_status(day)

        elif event_type == "set_outdoor_plan":
            # A265: attach (or clear) the day's pitch ladder. The payload is
            # stored verbatim — it is either the deterministic ladder from
            # outdoor_pitch_ladder or the user's hand-edited version of it, and
            # the engine has no opinion on which.
            day = _find_day(updated, event["date"])
            if not day.get("outdoor_spot_name"):
                raise ValueError(f"Date {event['date']} has no outdoor day to plan")
            if day.get("outdoor_session_status") == "done":
                raise ValueError("Cannot change the plan of a completed outdoor session")
            plan = event.get("plan")
            if plan is None:
                day.pop("outdoor_plan", None)
            else:
                day["outdoor_plan"] = plan

        elif event_type == "undo_outdoor":
            day = _find_day(updated, event["date"])
            day["outdoor_session_status"] = "planned"
            _recompute_day_status(day)

        elif event_type == "remove_outdoor":
            day = _find_day(updated, event["date"])
            if day.get("outdoor_session_status") == "done":
                raise ValueError("Cannot remove a completed outdoor session")
            for k in ("outdoor_spot_name", "outdoor_discipline", "outdoor_spot_id",
                      "outdoor_session_status", "outdoor_plan"):
                day.pop(k, None)

        elif event_type == "change_gym":
            day = _find_day(updated, event["date"])
            new_location = event.get("location", "gym")
            new_gym_id = event.get("gym_id")
            # B414 (B369-P6): a named slot changes that slot only (the coach
            # sends one); without it the whole day moves, as the app does.
            only_slot = event.get("slot") or None

            gym_equipment: set = set()
            if new_location == "gym" and gyms and new_gym_id:
                for g in (gyms or []):
                    if g.get("gym_id") == new_gym_id:
                        # A326: with the implicit pull-up bar, as planner_v2.
                        gym_equipment = _gym_equipment(g)
                        break
                else:
                    logger.warning(
                        "change_gym: gym_id %r not found in user gyms (%d total) — equipment set is empty, all sessions may downshift",
                        new_gym_id, len(gyms),
                    )

            # B414 (A319-CHANGE-GYM): the home kit the event carries, else the
            # athlete's saved one (the router passes ``state.equipment.home``).
            # None = unknown → not checked (as before); a list is what is there.
            _home_kit = event.get("home_equipment") or home_equipment
            home_eq: Optional[set] = set(expand_equipment(_home_kit)) if _home_kit is not None else None

            change_warnings: list = []
            lost_finger = False

            for s in day.get("sessions", []):
                if s.get("status") in ("done", "skipped"):
                    continue
                if only_slot and s.get("slot") != only_slot:
                    continue

                sid = s.get("session_id", "")
                meta = _meta_for(sid)

                # A326: location (widened as planner_v2 widens it) and equipment
                # in one check, the same one the candidates go through.
                location_ok, missing = _venue_check(sid, new_location, gym_equipment, _home_kit, home_eq)

                if not location_ok or missing:
                    # B414 (A319-CHANGE-GYM): the combined test keeps its max
                    # hang where the new place has the hangboard (equipment
                    # only, never the catalog location); the pull-up waits.
                    avail = gym_equipment if new_location == "gym" else home_eq
                    keeps_hang = (
                        sid == _COMBINED_TEST_SID and location_ok and avail is not None
                        and set(_get_required_equipment(_CHANGE_GYM_HANG_SID)).issubset(avail)
                    )
                    why: Optional[str] = None
                    if keeps_hang:
                        replacement = _CHANGE_GYM_HANG_SID
                    else:
                        # A326 (D287 E1/E2): a session that keeps the stimulus
                        # first (a key it carries, the same load, at home a key
                        # still open or strength maintenance), then the B414
                        # chain. Read on the session BEFORE it is rewritten.
                        replacement, why = _find_gym_change_replacement(
                            s, new_location, gym_equipment,
                            plan=updated, home_kit=_home_kit, home_eq=home_eq, today=today,
                            date_iso=event["date"],
                        )
                    if meta.get("finger") and not _meta_for(replacement).get("finger"):
                        lost_finger = True
                    rep_meta = _meta_for(replacement)
                    reason = (f"incompatible_location={new_location}" if not location_ok
                              else f"missing_equipment={_fmt_missing(missing)}")
                    stamps = _finger_stamps_of_combined(s.get("explain")) if keeps_hang else []
                    s["session_id"] = replacement
                    s["location"] = new_location
                    s["gym_id"] = new_gym_id if new_location == "gym" else None
                    s["intensity"] = rep_meta["intensity"]
                    s["estimated_load_score"] = _INTENSITY_TO_LOAD.get(rep_meta["intensity"], 40)
                    s["tags"] = {"hard": rep_meta["hard"], "finger": rep_meta["finger"], **({"test": True} if rep_meta.get("test") else {})}
                    s["explain"] = [f"gym_change: {sid} → {replacement}", reason] + ([why] if why else []) + stamps
                    # A326: the engine constraints of the session that left
                    # (a downshift, an undone skip, an automatic re-schedule)
                    # do not describe its replacement; the user's markers stay
                    # (``carry_user_markers``, as every in-place rewrite here —
                    # marker semantics unchanged: a moved session stays the user's).
                    if "constraints_applied" in s:
                        s["constraints_applied"] = _uo.carry_user_markers(s, [])
                    s.pop("resolved", None)
                    if keeps_hang:
                        change_warnings.append(
                            f"{sid} → {replacement} ({reason}): the pull-up test waits for its next turn"
                        )
                    else:
                        change_warnings.append(f"{sid} → {replacement} ({reason})")
                else:
                    # Compatible — update gym_id/location, clear resolved to force re-resolution
                    s["location"] = new_location
                    s["gym_id"] = new_gym_id if new_location == "gym" else None
                    s.pop("resolved", None)

            # A301: a finger session lost to the gym change is NOT compensated
            # by swapping another day's session (that rewrote a day the user
            # did not touch). It is said instead.
            if lost_finger:
                change_warnings.append(
                    f"finger session lost on {event['date']} (the new location has no equipment "
                    "for it) — nothing else in the week was changed"
                )

            # B414: the record is what the planner re-reads on a regeneration
            # of this week (``user_owned.gym_changes``, Option B).
            updated.setdefault("adaptations", []).append({
                "type": "change_gym",
                "date": event["date"],
                "new_location": new_location,
                "new_gym_id": new_gym_id,
                **({"slot": only_slot} if only_slot else {}),
                "warnings": change_warnings,
                **({"lost_finger": True} if lost_finger else {}),
            })

        elif event_type == "set_availability":
            # B367: retired. It regenerated the week with a fraction of the
            # inputs GET /api/week uses (no tests, no retest decisions, no
            # pre-trip taper, no finger device, no previous week) and replaced
            # the profile snapshot, losing retest_decisions. No client ever
            # sent it; availability changes go through the weekly override
            # (PUT /api/weekly-override/{week_start}) and the settings, which
            # regenerate through the full path.
            raise ValueError(RETIRED_SET_AVAILABILITY)

        elif event_type == "add_custom_session":
            # A207: add a user-defined custom session to a day. Custom sessions
            # bypass the replanner entirely (no ripple, no spacing checks) and
            # never feed closed-loop / progression. The custom session pool is
            # passed as kwarg from the router (source of truth: user_state).
            cs_id = event.get("custom_session_id")
            target_date = event.get("target_date")
            slot = event.get("slot") or "evening"
            location = event.get("location") or "home"
            gym_id = event.get("gym_id")
            # B418: every malformed add is refused (422), never skipped — a
            # skip answered 200 and the caller thought the session was placed.
            if not cs_id or not target_date:
                raise ValueError(
                    "add_custom_session requires 'custom_session_id' and 'target_date'"
                )
            cs = next(
                (s for s in (custom_sessions or []) if s.get("id") == cs_id),
                None,
            )
            if not cs:
                raise CustomSessionNotFound(cs_id)
            day = _find_day(updated, target_date)
            # Slot conflict check (consistent with apply_day_add behaviour)
            for existing in day.get("sessions", []):
                if existing.get("slot") == slot:
                    raise ValueError(
                        f"Slot '{slot}' already occupied on {target_date}"
                    )
            if slot in other_activity_slots(day):
                raise ValueError(
                    f"Slot '{slot}' already occupied by other activity on {target_date}"
                )

            _cs_tags, _cs_intensity = derive_session_tags(cs.get("exercises"))
            # A327: the finger-load tier (high | low), derived once like the
            # tags — only on a session that loads the fingers.
            _cs_tags = tags_with_finger_load(_cs_tags, cs.get("exercises"))
            new_session = {
                "slot": slot,
                "session_id": f"custom_{cs_id}",
                "custom_session_id": cs_id,
                "session_mode": "custom_build",
                "is_custom": True,
                "name": cs.get("name", "Custom session"),
                "location": location,
                "gym_id": gym_id if location == "gym" else None,
                "status": "planned",
                # B345: tags derived from the exercises, not hardcoded. The 48h
                # finger gap and the weekly hard cap read nothing but these —
                # a coach-composed max hang used to sail past both.
                "intensity": _cs_intensity,
                "estimated_load_score": cs.get("estimated_load_score", 0),
                "target_duration_min": cs.get("estimated_duration_minutes", 0),
                "exercises": cs.get("exercises", []),
                "tags": _cs_tags,
                "constraints_applied": ["custom_add"],
                "explain": ["user-added custom session", f"custom_session_id={cs_id}"],
            }
            day.setdefault("sessions", []).append(new_session)
            day["sessions"].sort(
                key=lambda s: (
                    SLOTS.index(s.get("slot") if s.get("slot") in SLOTS else "evening"),
                    s.get("priority", 99),
                    s.get("session_id", ""),
                )
            )

        elif event_type == "add_planned_session":
            # A294: put a CATALOG session on a day exactly as the planner would
            # have placed it — the re-schedule proposal of a missed key
            # session. Unlike quick-add there is no day+1 ripple (the proposal
            # validator already checked the neighbours, and a ripple would
            # rewrite sessions the user was shown as untouched); A301: nothing
            # downshifts afterwards either — the guards only raise alerts.
            # Unlike add_generated_session the
            # session is NOT custom: it feeds the closed loop like any planned
            # catalog session.
            session_id = event.get("session_id")
            target_date = event.get("target_date")
            slot = event.get("slot") or "evening"
            if not session_id or session_id not in _SESSION_META:
                raise ValueError(f"add_planned_session: unknown session_id '{session_id}'")
            if not target_date:
                raise ValueError("add_planned_session requires 'target_date'")
            day = _find_day(updated, target_date)
            # A315: a key re-schedule may take the slot of a planned engine
            # session (``replace_session_ref``) — checked here again, whoever
            # sent the event: never history, never a session the user owns.
            replace_ref = event.get("replace_session_ref")
            replaced_original = None
            for existing in day.get("sessions", []):
                if existing.get("slot") != slot:
                    continue
                if not replace_ref or existing.get("session_id") != replace_ref:
                    raise ValueError(f"Slot '{slot}' already occupied on {target_date}")
                if existing.get("status") in ("done", "skipped") or _uo.is_preservable(existing):
                    raise ValueError(
                        f"add_planned_session: '{replace_ref}' on {target_date} {slot} cannot be replaced"
                    )
                replaced_original = existing
                break
            else:
                if replace_ref:
                    raise ValueError(
                        f"add_planned_session: '{replace_ref}' not found on {target_date} {slot}"
                    )
            if slot in other_activity_slots(day):
                raise ValueError(f"Slot '{slot}' already occupied by other activity on {target_date}")
            if replaced_original is not None:
                day["sessions"].remove(replaced_original)
            meta = _meta_for(session_id)
            location = event.get("location") or ("gym" if "gym" in (meta.get("location") or ()) else "home")
            phase = event.get("phase_id") or (updated.get("profile_snapshot") or {}).get("phase_id", "base")
            new_session = {
                "slot": slot,
                "session_id": session_id,
                "location": location,
                "gym_id": event.get("gym_id") if location == "gym" else None,
                "phase_id": phase,
                "intensity": meta["intensity"],
                "estimated_load_score": _INTENSITY_TO_LOAD.get(meta["intensity"], 40),
                "constraints_applied": ["key_reschedule"],
                "tags": {"hard": meta["hard"], "finger": meta["finger"],
                         **({"test": True} if meta.get("test") else {})},
                "explain": ["key session re-scheduled", f"added_session={session_id}"],
            }
            if replaced_original is not None:
                # A315: the snapshot the undo puts back, byte for byte.
                new_session["replaced_original"] = deepcopy(replaced_original)
                log_event = {**event, "replaced_session_id": replaced_original.get("session_id"),
                             "replaced_slot": slot}
            if event.get("auto"):
                # A315: applied by the engine after the user's action, not by
                # a tap — undoable through undo_auto_reschedule.
                adaptation_id = event.get("adaptation_id")
                if not adaptation_id:
                    raise ValueError("add_planned_session: an automatic re-schedule needs 'adaptation_id'")
                new_session["constraints_applied"] = ["key_reschedule", "auto_reschedule"]
                new_session["auto_reschedule_id"] = adaptation_id
                updated["adaptations"].append({
                    "type": "auto_reschedule", "id": adaptation_id,
                    "keys": list(event.get("keys") or []),
                    "date": target_date, "slot": slot, "session_id": session_id,
                    "replaced_session_id": (replaced_original or {}).get("session_id"),
                })
            day.setdefault("sessions", []).append(new_session)
            day["sessions"].sort(
                key=lambda s: (
                    SLOTS.index(s.get("slot") if s.get("slot") in SLOTS else "evening"),
                    s.get("priority", 99),
                    s.get("session_id", ""),
                )
            )

        elif event_type == "undo_auto_reschedule":
            # A315: take back an automatic key re-schedule — only while the
            # added session is still untouched and not in the past; the session
            # it replaced comes back byte for byte. The key is then not
            # re-scheduled automatically again this week (the manual proposal
            # stays).
            adaptation_id = event.get("adaptation_id")
            record = next((a for a in updated.get("adaptations") or []
                           if isinstance(a, dict) and a.get("type") == "auto_reschedule"
                           and a.get("id") == adaptation_id), None)
            if not adaptation_id or record is None:
                raise ValueError(f"undo_auto_reschedule: unknown adaptation '{adaptation_id}'")
            if any(isinstance(a, dict) and a.get("type") == "auto_reschedule_declined"
                   and a.get("adaptation_id") == adaptation_id for a in updated.get("adaptations") or []):
                raise ValueError(f"undo_auto_reschedule: '{adaptation_id}' was already undone")
            today_iso = today or datetime.now().strftime("%Y-%m-%d")
            if str(record.get("date")) < today_iso:
                raise ValueError("undo_auto_reschedule: the re-scheduled session is in the past")
            day = _find_day(updated, record["date"])
            added = next((s for s in day.get("sessions") or []
                          if s.get("auto_reschedule_id") == adaptation_id), None)
            if added is None:
                raise ValueError("undo_auto_reschedule: the re-scheduled session is no longer on the plan")
            if added.get("status") not in (None, "planned") or added.get("_user_edited"):
                raise ValueError("undo_auto_reschedule: the re-scheduled session was already used or edited")
            day["sessions"].remove(added)
            original = added.get("replaced_original")
            if original is not None:
                day["sessions"].append(deepcopy(original))
                day["sessions"].sort(key=_session_sort_key)
            _recompute_day_status(day)
            updated["adaptations"].append({
                "type": "auto_reschedule_declined", "adaptation_id": adaptation_id,
                "keys": list(record.get("keys") or []), "week": updated.get("start_date"),
            })

        elif event_type == "add_generated_session":
            # A213: add a session generated inline (body-part picker, etc.).
            # Unlike add_custom_session, the payload IS the session — no
            # custom_sessions[] lookup. Sessions added this way still carry
            # session_mode="custom_build" + is_custom=True so the frontend
            # renders them via the existing custom-session UI, and the
            # closed-loop skips progression_v1.
            session_payload = event.get("session_payload") or {}
            target_date = event.get("target_date")
            slot = event.get("slot") or "evening"
            # B418: refused (422), never skipped — same as add_custom_session.
            if not session_payload or not target_date:
                raise ValueError(
                    "add_generated_session requires 'session_payload' and 'target_date'"
                )
            day = _find_day(updated, target_date)
            # B218 Bug 1: generated sessions (body-part picker etc.) stack on
            # top of any existing planned session, same as quick-add. We only
            # reject when the day is marked as a rest/other-activity slot.
            if slot in other_activity_slots(day):
                raise ValueError(
                    f"Slot '{slot}' already occupied by other activity on {target_date}"
                )

            # Stable, unique session_id for downstream feedback linking
            build_kind = session_payload.get("build_kind") or "generated"
            session_id = session_payload.get("session_id") or (
                f"generated_{build_kind}_{target_date}_{slot}"
            )

            # B345: same blindness by a different route — `**session_payload`
            # means a payload without `tags` produced a slot with NO tags key at
            # all. Derive from content and merge upward, so a caller that
            # already knows better (body_part_picker derives its own `finger`)
            # keeps its answer and an under-declaring one gets corrected.
            _gen_tags, _gen_intensity = merge_declared_tags(
                session_payload.get("tags"),
                session_payload.get("intensity"),
                *derive_session_tags(session_payload.get("exercises")),
            )
            # A327: the finger-load tier, raised to a declared one (upwards only).
            _gen_tags = tags_with_finger_load(
                _gen_tags, session_payload.get("exercises"),
                declared=(session_payload.get("tags") or {}).get("finger_load"))
            new_session = {
                **session_payload,
                "tags": _gen_tags,
                "intensity": _gen_intensity,
                "session_id": session_id,
                "slot": slot,
                "session_mode": session_payload.get("session_mode", "custom_build"),
                "is_custom": True,
                "status": "planned",
                "location": event.get("location") or session_payload.get("location") or "home",
                "gym_id": event.get("gym_id") if (event.get("location") == "gym") else session_payload.get("gym_id"),
                "constraints_applied": ["generated_add"],
                "explain": [
                    f"user-added generated session ({build_kind})",
                    f"body_parts={session_payload.get('body_parts_selected')}",
                ],
                "target_duration_min": session_payload.get("estimated_duration_minutes", 0),
            }
            day.setdefault("sessions", []).append(new_session)
            day["sessions"].sort(
                key=lambda s: (
                    SLOTS.index(s.get("slot") if s.get("slot") in SLOTS else "evening"),
                    s.get("priority", 99),
                    s.get("session_id", ""),
                )
            )

        else:
            # B418: an event the engine does not know is refused, not ignored —
            # ignoring it answered 200 and still bumped the plan revision.
            raise ValueError(f"apply_events: unknown event_type {event_type!r}")

        updated["adaptations"].append({"type": "event", "event": log_event})

    updated["plan_revision"] = int(updated.get("plan_revision") or 1) + 1
    return updated


def _resolve_intent_for_equipment(
    intent: str,
    gym_equipment: Optional[set],
) -> str:
    """B96: Resolve intent → session_id, respecting gym equipment constraints.

    If the primary session for the intent requires equipment the gym doesn't have,
    fall back to an alternative session for the same intent family.
    """
    session_id = INTENT_TO_SESSION.get(intent)
    if session_id is None:
        raise ValueError(f"Unsupported override intent: {intent}")
    if gym_equipment is None:
        return session_id

    # Check equipment compatibility
    req = _get_required_equipment(session_id)
    if not req or all(eq in gym_equipment for eq in req):
        return session_id

    # Intent-family fallbacks: try alternatives that serve the same training goal
    _INTENT_FALLBACKS: Dict[str, List[str]] = {
        "strength": ["strength_long", "finger_strength_home", "pulling_strength_gym"],
        "power": ["power_contact_gym", "boulder_circuit_gym"],
        "power_endurance": ["power_endurance_gym", "boulder_circuit_gym", "route_endurance_gym"],
        "endurance": ["endurance_aerobic_gym", "route_endurance_gym", "finger_aerobic_base"],
        "aerobic_endurance": ["endurance_aerobic_gym", "route_endurance_gym", "finger_aerobic_base"],
        "projecting": ["power_contact_gym", "boulder_circuit_gym"],
        # B262: degrade to a hard NON-climbing session (pulling strength) when no
        # wall/board/hangboard is available. Dropped boulder_circuit_gym — it is
        # hard=False (a medium session) and unreachable here (needs gym_boulder,
        # same as power_contact_gym which precedes it).
        "hard": ["strength_long", "power_contact_gym", "pulling_strength_gym"],
        "technique": ["technique_focus_gym", "easy_climbing_deload"],
    }

    fallbacks = _INTENT_FALLBACKS.get(intent, [])
    for fb_sid in fallbacks:
        if fb_sid == session_id:
            continue
        fb_meta = _SESSION_META.get(fb_sid)
        if fb_meta is None:
            continue
        fb_req = _get_required_equipment(fb_sid)
        if not fb_req or all(eq in gym_equipment for eq in fb_req):
            return fb_sid

    # No compatible fallback found — use original (will work with whatever equipment is there)
    logger.warning(
        "_resolve_intent_for_equipment: no equipment-compatible fallback for %r — returning original session unchanged",
        session_id,
    )
    return session_id


def apply_day_override(
    plan: Dict[str, Any],
    *,
    intent: str,
    location: str,
    reference_date: str,
    slot: Optional[str] = None,
    phase_id: Optional[str] = None,
    target_date: Optional[str] = None,
    gym_id: Optional[str] = None,
    gyms: Optional[List[Dict[str, Any]]] = None,
    session_index: Optional[int] = None,
    # B360 — falesia scelta dall'utente per un override outdoor. Default None
    # ⇒ i call site esistenti non cambiano.
    spot_id: Optional[str] = None,
    spot_name: Optional[str] = None,
    # B367: same reconcile inputs as apply_events / apply_day_add — the trailing
    # days of the previous week (Sunday→Monday finger gap) and the athlete's
    # today (days before it are frozen: counted, never rewritten). Default None
    # ⇒ old behaviour.
    prev_days: Optional[Sequence[Dict[str, Any]]] = None,
    today: Optional[str] = None,
    # A301 review: replace every ENGINE session of the day (the "Skip day"
    # button). None ⇒ True for ``intent == "rest"`` sent without index/slot
    # (what that button sends), False otherwise.
    whole_day: Optional[bool] = None,
) -> Dict[str, Any]:
    """Replace the session of one slot of a day by intent (or make the day
    outdoor).

    A301 (guards are alerts):

    - the override replaces only the TARGETED slot: ``session_index``'s
      session, else every session of *slot*. With neither, the slot is
      INFERRED from the engine's pending sessions (the only one's slot, else
      the evening when an engine session is there, else the first engine
      session's slot, else the evening) and only ENGINE sessions of that slot
      are replaced — a user-owned session (custom, forced, quick-add,
      override, moved, edited) is never replaced by inference; with nothing
      replaceable the new session is added next to it.
    - *whole_day* (default: ``intent == "rest"`` with no index/slot — the
      "Skip day" button): every pending ENGINE session of the day is replaced
      by the one new session; user-owned and done/skipped sessions stay.
    - B120: a done/skipped session is never overwritten; with nothing
      replaceable and a done/skipped session in the target, it is a 422.
    - nothing else in the week moves: no day+1/day+2 recovery ripple, no
      finger compensation on another day, no reconcile downshift, no neighbour
      guard downshifting the override itself. ``adjustments`` / ``warnings``
      of the ``day_override`` adaptation stay empty lists (response contract);
      the alerts are ``guards_v1`` warnings computed by the caller.
    - an outdoor override keeps the user's own sessions of the day and drops
      the engine's.

    *prev_days* / *today* are accepted for the callers and no longer change the
    plan.
    """
    del prev_days, today  # A301: alerts only, computed by the caller.
    updated = deepcopy(plan)

    # Resolve target day: explicit target_date or reference_date + 1
    if target_date:
        target = _parse_date(target_date)
    else:
        target = _parse_date(reference_date) + timedelta(days=1)
    target_key = target.isoformat()

    effective_phase = phase_id or (updated.get("profile_snapshot") or {}).get("phase_id", "base")

    # B97: outdoor override — mark day as outdoor, clear indoor sessions
    outdoor_discipline = OUTDOOR_INTENT_TO_DISCIPLINE.get(intent)
    if location == "outdoor" or outdoor_discipline is not None:
        if outdoor_discipline is None:
            outdoor_discipline = "both"
        target_day = _find_day(updated, target_key)
        # B120: refuse to clear completed/skipped sessions (immutability pillar)
        completed_in_target = [
            s for s in target_day.get("sessions", [])
            if s.get("status") in ("done", "skipped")
        ]
        if completed_in_target:
            raise ValueError(
                f"Cannot override day {target_key} with outdoor: "
                f"{len(completed_in_target)} session(s) already completed/skipped"
            )
        # A301: the user's own sessions of the day stay (an outdoor day is not
        # a slot target); the engine's make room for the crag.
        target_day["sessions"] = [
            s for s in target_day.get("sessions") or [] if _uo.is_user_owned(s)
        ]
        # B360 — la falesia arriva dall'utente, non dall'intent. Prima qui
        # finiva intent.replace("outdoor_", "") → "projecting"/"volume"/"easy":
        # nomi che il geocoder del coach non risolve (niente meteo).
        new_name = (spot_name or "").strip()
        if new_name:
            target_day["outdoor_spot_name"] = new_name
            if spot_id:
                target_day["outdoor_spot_id"] = spot_id
            else:
                # niente puntatore stantio verso un'altra falesia
                target_day.pop("outdoor_spot_id", None)
        elif not target_day.get("outdoor_spot_name"):
            # L'utente ha detto "outdoor" ma non dove: dirlo, non inventarlo.
            target_day["outdoor_spot_name"] = OUTDOOR_SPOT_PLACEHOLDER
        # else: il giorno porta già una falesia vera → l'override cambia il tipo
        #       di giornata, non cancella dove vai. (Prima la cancellava.)
        target_day["outdoor_discipline"] = outdoor_discipline
        target_day["outdoor_session_status"] = "planned"
        target_day.pop("status", None)

        updated.setdefault("adaptations", []).append({
            "type": "day_override",
            "reference_date": reference_date,
            "target_date": target_key,
            "outdoor": True,
            "discipline": outdoor_discipline,
        })
        return updated

    # B96: resolve intent respecting gym equipment
    gym_equipment: Optional[set] = None
    if location == "gym" and gyms and gym_id:
        for g in gyms:
            if g.get("gym_id") == gym_id:
                gym_equipment = set(expand_equipment(g.get("equipment", [])))
                break
        else:
            logger.warning(
                "apply_day_override: gym_id %r not found in user gyms (%d total) — equipment check skipped",
                gym_id, len(gyms),
            )
    elif location == "gym" and gyms:
        # No specific gym_id — use first gym by priority
        sorted_g = sorted(gyms, key=lambda g: (g.get("priority", 999), g.get("gym_id", "")))
        if sorted_g:
            gym_equipment = set(expand_equipment(sorted_g[0].get("equipment", [])))

    session_id = _resolve_intent_for_equipment(intent, gym_equipment)
    meta = _meta_for(session_id)

    # B262: surface equipment-driven changes so the UI can tell the user why the
    # session differs. Only meaningful when we actually know the gym equipment
    # (gym_equipment is None for home/no-gym overrides → no equipment gating).
    equipment_notice = None
    if gym_equipment is not None:
        primary_sid = INTENT_TO_SESSION.get(intent)
        if session_id != primary_sid:
            # Intent fell back to an equipment-compatible alternative.
            equipment_notice = {
                "type": "equipment_downgrade",
                "intent": intent,
                "requested_session": primary_sid,
                "resolved_session": session_id,
                "reason": "no_climbing_equipment",
            }
        elif set(_get_required_equipment(session_id)) - set(gym_equipment):
            # Terminal case: no compatible fallback existed, so the primary was
            # kept even though its equipment is unavailable here.
            equipment_notice = {
                "type": "no_compatible_hard_session",
                "intent": intent,
                "session": session_id,
            }

    # NEW-F6: detect phase mismatch
    current_phase = (updated.get("profile_snapshot") or {}).get("phase_id", "base")
    phase_mismatch_warning = None
    if effective_phase != current_phase:
        phase_mismatch_warning = {
            "type": "phase_mismatch_warning",
            "requested_phase": effective_phase,
            "current_phase": current_phase,
            "message": f"Override session uses phase '{effective_phase}' but current plan phase is '{current_phase}'",
        }

    target_day = _find_day(updated, target_key)
    effective_gym_id = gym_id or (_default_gym_id_from_plan(updated) if location == "gym" else None)

    original_sessions = list(target_day.get("sessions") or [])

    def _slot_of(s: Dict[str, Any]) -> str:
        return s.get("slot") or "evening"

    def _done(s: Dict[str, Any]) -> bool:
        return s.get("status") in ("done", "skipped")

    # A301: what this override targets — see the docstring.
    inferred = session_index is None and slot is None
    if whole_day is None:
        whole_day = inferred and intent == "rest"
    whole_day = bool(whole_day) and session_index is None and slot is None
    if session_index is not None:
        if not (0 <= session_index < len(original_sessions)):
            raise ValueError(
                f"session_index {session_index} out of range "
                f"(day has {len(original_sessions)} sessions)"
            )
        indexed = original_sessions[session_index]
        if _done(indexed):
            # B120: immutability pillar.
            raise ValueError(
                f"Cannot override session at index {session_index}: "
                f"status is '{indexed['status']}'"
            )
        if slot is None:
            slot = _slot_of(indexed)
        replaced = [indexed]
    else:
        # Engine sessions that can still change: the only ones an inferred
        # target may replace.
        engine = [s for s in original_sessions if not _done(s) and not _uo.is_user_owned(s)]
        if whole_day:
            replaced = engine
            if any(_slot_of(s) == "evening" for s in engine) or not engine:
                slot = "evening"
            else:
                slot = _slot_of(engine[0])
            done_there = [s for s in original_sessions if _done(s)] if not replaced else []
            where = f"day {target_key}"
        else:
            if slot is None:
                if len(engine) == 1:
                    slot = _slot_of(engine[0])
                elif any(_slot_of(s) == "evening" for s in engine) or not engine:
                    slot = "evening"
                else:
                    slot = _slot_of(engine[0])
                replaced = [s for s in engine if _slot_of(s) == slot]
            else:
                # An explicit slot is the user's target: everything there.
                replaced = [s for s in original_sessions if _slot_of(s) == slot]
            done_there = [s for s in original_sessions if _slot_of(s) == slot and _done(s)]
            if inferred and replaced:
                done_there = []  # the engine session goes, the done one stays
            where = f"{target_key} {slot}"
        if done_there:
            # B120: immutability pillar.
            raise ValueError(
                f"Cannot override {where}: "
                f"{len(done_there)} session(s) already completed/skipped"
            )

    new_session = {
        "slot": slot,
        "session_id": session_id,
        "location": location,
        "gym_id": effective_gym_id,
        "phase_id": effective_phase,
        "intensity": meta["intensity"],
        "estimated_load_score": _INTENSITY_TO_LOAD.get(meta["intensity"], 40),
        "constraints_applied": ["manual_override"],
        "tags": {"hard": meta["hard"], "finger": meta["finger"], **({"test": True} if meta.get("test") else {})},
        "explain": ["user day override applied", f"override_intent={intent}"],
    }

    replaced_ids = {id(s) for s in replaced}
    kept = [s for s in original_sessions if id(s) not in replaced_ids]
    if session_index is not None:
        # In place of the indexed session (its position in the day).
        target_day["sessions"] = list(original_sessions)
        target_day["sessions"][session_index] = new_session
    else:
        target_day["sessions"] = sorted(kept + [new_session], key=_session_sort_key)
    _recompute_day_status(target_day)

    # B369 review: what the override took off the day, so a regeneration does
    # not bring it back. A301: always the targeted slot only.
    replaced_info: Dict[str, Any] = {}
    if whole_day:
        if replaced:
            replaced_info = {"replaced_slots": sorted({_slot_of(s) for s in replaced},
                                                      key=lambda x: _session_sort_key({"slot": x}))}
    elif len(replaced) == 1:
        replaced_info = {
            "replaced_session_id": replaced[0].get("session_id"),
            "replaced_slot": replaced[0].get("slot") or "evening",
        }
    elif replaced:
        replaced_info = {"replaced_slots": [slot]}
    lost_finger = any((s.get("tags") or {}).get("finger") for s in replaced) and not meta["finger"]
    updated.setdefault("adaptations", []).append(
        {
            "type": "day_override",
            "reference_date": reference_date,
            "target_date": target_key,
            # A301: the targeted slot only, unless whole_day (engine sessions
            # of the day — always recorded with replaced_slots, so it is never
            # read as a legacy whole-date override).
            "whole_day": bool(whole_day),
            "slot": slot,
            **replaced_info,
            # A301: nothing rewritten around the override (alerts are computed
            # at read time by guards_v1). Kept as empty lists for the contract.
            "adjustments": [],
            "warnings": (
                [f"finger session replaced on {target_key} — not compensated elsewhere"]
                if lost_finger else []
            ),
        }
    )

    # NEW-F6: append phase mismatch warning if detected
    if phase_mismatch_warning:
        updated["adaptations"].append(phase_mismatch_warning)

    # B262: append equipment downgrade / no-compatible-session notice
    if equipment_notice:
        updated["adaptations"].append(equipment_notice)

    return updated

"""B364 — official max vs working load: the single ``anchored_load``.

The athlete's MAX (official) and the load they TRAIN with (working load) are
two different numbers:

- **Official max** = ``tests.*`` / ``baselines``, written ONLY by test logs
  (``progression_v1._update_test_from_log``). Read through
  ``retest_policy.official_max`` — the freshest test, hang durations converted.
- **Working load** = ``working_loads.entries[]``, written by feedback. It moves
  in kg steps from the load actually used; it never touches the max and never
  schedules a test.

``anchored_load`` turns both into the prescription for the four anchored
exercises (weighted_pullup, weighted_chinup, max_hang_5s, max_hang_7s). Every
consumer — planned sessions (``inject_targets``), the body-part picker, the
custom-session builder proposal, custom sessions resolved at read time, the
coach composer, the deterministic ad-hoc builder, the coach prompt — calls this
one function, so the same date gives the same number on every screen.

Scope (DECISIONS 2026-10-04): the anchor rules apply ONLY to a TESTED baseline
(``retest_policy.is_tested``: source test/test_session — at any age since
B414, model A: an expired test keeps the anchored loads and their closed loop).
For anyone else ``anchored_load`` returns ``None`` and the caller keeps its
pre-B364 path, bit for bit.

Clamp order (one place, documented because R4's pain hook depends on it):
  starting point (working load normalised, or phase target)
  → structural cap (Prilepin band + (r+2)RM for pulls, 3 s of reserve + phase
    cap for hangs) — B413: no re-entry factor any more (it was × 0.90 / 0.95)
  → pain (−10 %, pain cap)            [read-only hook, R4 writes pain_blocks]
  → guards (heavy-pull week, same-session finger work, finger-hard yesterday)
  → floor_eff = min(phase floor, cap_eff)   (the floor never lifts the cap)
  → fatigue (3 hard in 14 days → floor)
Rounding: cap DOWN, floor UP, load to the nearest half kilo.

A328 (D288 R3): a max hang in the DELOAD is the previous phase's prescription
(intensity "hard", the whole order above) x DELOAD_LOAD_FACTOR 0.90
(`_deload_hang`); its feedback never rewrites the working load.

Pure and deterministic: never writes state, never calls ``date.today()``.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from backend.engine import retest_policy as rp
from backend.engine.stimulus import (
    FAMILY_FINGER_MAX,
    FAMILY_PULLING_MAX,
    exposures,
    finger_hard_days,
    logged_entry_counts,
    stimulus_of,
)

# ---------------------------------------------------------------------------
# Scope
# ---------------------------------------------------------------------------

ANCHORED_EXERCISES: Tuple[str, ...] = ("weighted_pullup", "weighted_chinup", "max_hang_5s", "max_hang_7s")
PULL_EXERCISES: Tuple[str, ...] = ("weighted_pullup", "weighted_chinup")
HANG_SECONDS: Dict[str, int] = {"max_hang_7s": 7, "max_hang_5s": 5}
# B414 (Daniele, 2026-11-07 «togli il tetto»): no re-entry set cap on max
# hangs any more (it was 5 sets in the first 2 exposures after a 14-day gap) —
# B413 had already removed the re-entry factor on the load cap. The sets are
# the prescribed ones. Stored prescriptions keep their legacy
# ``anchored.ramp`` / ``reentry_sets`` guard; nothing writes them again.
#: Catalog rep scheme each pull is calibrated on (prescription_defaults.reps).
CATALOG_REPS: Dict[str, int] = {"weighted_pullup": 3, "weighted_chinup": 5}
#: Catalog intensity of the cold-start hang target (attributes.intensity_pct).
CATALOG_HANG_INTENSITY: Dict[str, float] = {"max_hang_7s": 0.90, "max_hang_5s": 0.92}
CATALOG_SETS: Dict[str, int] = {"weighted_pullup": 4, "weighted_chinup": 4, "max_hang_7s": 5, "max_hang_5s": 5}

EXERCISE_PROTOCOL: Dict[str, str] = {
    "weighted_pullup": rp.PROTOCOL_PULLUP_2RM,
    "weighted_chinup": rp.PROTOCOL_PULLUP_2RM,
    "max_hang_7s": rp.PROTOCOL_HANG_7S,
    "max_hang_5s": rp.PROTOCOL_HANG_5S,
}
_PROTOCOL_SECONDS: Dict[str, int] = {rp.PROTOCOL_HANG_7S: 7, rp.PROTOCOL_HANG_5S: 5}

AXIS_PULLING = "pulling"
AXIS_FINGER = "finger"


def axis_of(exercise_id: str) -> str:
    return AXIS_PULLING if exercise_id in PULL_EXERCISES else AXIS_FINGER


def family_of(exercise_id: str) -> str:
    return FAMILY_PULLING_MAX if exercise_id in PULL_EXERCISES else FAMILY_FINGER_MAX


# ---------------------------------------------------------------------------
# Constants. Values without a published source are ENGINEERING CONSTANTS
# (decisions 2026-10-04) and are labelled as such.
# ---------------------------------------------------------------------------

#: ENGINEERING CONSTANT (conservative): a chin-up is prescribed off the
#: pull-up 2RM at ratio 1.0 — no transfer bonus is assumed.
CHINUP_TO_PULLUP_RATIO = 1.0

#: ENGINEERING CONSTANT: a mapping of Prilepin's chart bands to a cap on the
#: share of 1RM, by total reps of the session and reps per set. To train at
#: 90 % the SCHEME changes (3-4x2); the cap of a 4x3 never rises.
PRILEPIN_BANDS: Tuple[Tuple[int, int, float], ...] = (
    (10, 2, 0.90),   # ≤ 10 total reps, ≤ 2 per set
    (20, 4, 0.85),   # ≤ 20 total reps, ≤ 4 per set
    (24, 6, 0.80),   # ≤ 24 total reps, ≤ 6 per set
)
PRILEPIN_DEFAULT = 0.75

#: ENGINEERING CONSTANT: a hang is capped at the load holdable for
#: (prescribed seconds + RESERVE_S) — three seconds left in the tank.
RESERVE_S = 3

#: ENGINEERING CONSTANTS: hang cap / floor / reference intensity by phase, as a
#: share of the official max at the prescribed duration. 100 % appears only in
#: test sessions.
HANG_PHASE_CAP: Dict[str, float] = {
    "strength_power": 0.95, "performance": 0.95, "power_endurance": 0.90,
    "base": 0.85, "deload": 0.70,
}
HANG_PHASE_FLOOR: Dict[str, float] = {
    "base": 0.75, "strength_power": 0.80, "power_endurance": 0.75,
    "performance": 0.80, "deload": 0.60,
}
HANG_PHASE_PCT: Dict[Tuple[str, str], float] = {
    ("strength_power", "hard"): 0.90, ("strength_power", "medium"): 0.85, ("strength_power", "easy"): 0.80,
    ("power_endurance", "hard"): 0.85, ("power_endurance", "medium"): 0.80, ("power_endurance", "easy"): 0.75,
    ("base", "hard"): 0.80, ("base", "medium"): 0.75, ("base", "easy"): 0.70,
    ("performance", "hard"): 0.90, ("performance", "medium"): 0.85, ("performance", "easy"): 0.80,
    ("deload", "hard"): 0.65, ("deload", "medium"): 0.65, ("deload", "easy"): 0.65,
}
HANG_PHASE_DEFAULT_CAP = 0.85
HANG_PHASE_DEFAULT_FLOOR = 0.75
HANG_PHASE_DEFAULT_PCT = 0.80
# A328 (D288 R3, decided 2026-11-13 — supersedes the deload row of the D282 §6
# table for hangs): a hang in the deload is NOT read on the deload rows above
# any more. It is the previous phase's anchored load at intensity "hard" x
# macrocycle_v1.DELOAD_LOAD_FACTOR (0.90), under the structural cap
# (`_deload_hang`). The deload rows stay for one reading only: converting a
# legacy working entry logged in a deload before A328 (`phase_id_at_log`).

#: A working entry is trusted for this many days (same gate the planned path
#: has always used for maxes and hangs). Older → phase target.
WORKING_ENTRY_MAX_AGE_D = 60

#: Custom / ad-hoc / picker sessions have no session intent: they are read as
#: hard sessions (the athlete chose the exercise to train it).
CUSTOM_INTENSITY = "hard"

#: Heavy pulling (decision 2026-10-04): at most HEAVY_PULL_WEEKLY_MAX sessions at
#: ≥ HEAVY_PULL_PCT_1RM in 7 days (chin-up included). The next one is capped at
#: HEAVY_PULL_GUARD_CAP_PCT (ENGINEERING CONSTANT, R3 "guardia gomito").
HEAVY_PULL_WEEKLY_MAX = 2
HEAVY_PULL_GUARD_CAP_PCT = 0.80
#: ENGINEERING CONSTANT (R3): with a max-finger exercise in the same session the
#: pull stays at or below this share of 1RM.
SAME_SESSION_PULL_CAP_PCT = 0.875
#: ENGINEERING CONSTANT (R3): a finger-hard day in the previous N calendar days
#: freezes the hang at the last load used (no rise; never a cut).
FINGER_FREEZE_WINDOW_D = 2

#: Fatigue (decision 2026-10-04): FATIGUE_HARD_COUNT hard/very_hard days on an
#: axis within FATIGUE_WINDOW_D days → the load goes to the phase floor + flag.
FATIGUE_HARD_COUNT = 3
FATIGUE_WINDOW_D = 14
#: hard_labels dates are kept this long (2 windows).
HARD_LABELS_KEEP_D = 28

#: Label steps on the working load (decision 2026-10-04, revised by Daniele:
#: he does exactly the prescribed reps, so an easy label IS the signal).
PULL_LABEL_STEP_KG: Dict[str, float] = {"very_easy": 5.0, "easy": 2.5, "ok": 0.0}
PULL_LABEL_STEP_PCT: Dict[str, float] = {"hard": -0.025, "very_hard": -0.075}
HANG_LABEL_STEP_KG: Dict[str, float] = {
    "very_easy": 4.0, "easy": 2.0, "ok": 0.0, "hard": -2.0, "very_hard": -4.0,
}
#: Escalation limits: pulls ≤ +5 kg per session; fingers ≤ +5 % of the official
#: max per 7 days (ENGINEERING CONSTANTS, decision 2026-10-04).
PULL_MAX_STEP_KG = 5.0
FINGER_MAX_RISE_PCT = 0.05
FINGER_RISE_WINDOW_D = 7

#: Early retest evidence (decision 2026-10-04), measured only:
#: pull-up last set (AMRAP, stop one before failure) e1RM > official 1RM;
#: hang held > target + RETEST_HANG_OVERHOLD_S (timed overhold, capped at
#: target + RETEST_HANG_OVERHOLD_CAP_S) at ≥ RETEST_HANG_MIN_PCT of the max.
RETEST_HANG_OVERHOLD_S = 5.0
RETEST_HANG_OVERHOLD_CAP_S = 6.0
RETEST_HANG_MIN_PCT = 0.90

#: A302: a MEASURED session (hang margin / timed hold, pull-up last set) shows
#: what the athlete can do now. The structural ceiling is computed on
#: max(official max, the max implied by the latest measure) — the official max
#: itself never moves. A measure counts for EVIDENCE_MAX_AGE_D days, only
#: against the current test, only with every set done, no pain on the axis and
#: no hard label. A label alone never lifts the ceiling (decision 2026-10-05).
EVIDENCE_MAX_AGE_D = 28
#: Lower bound of each hang-margin band, in seconds (conservative read).
HANG_MARGIN_EVIDENCE_S: Dict[str, float] = {">5": 5.0, "3-5": 3.0, "0-2": 0.0}

#: R3 §8: a hang tested less than this many days ago is not "stale": an
#: assisted (negative external) hang shows the assistance, not "re-test".
TESTED_NO_WARNING_D = 30

#: Pain (decision 2026-10-04; written by R4 into progression_counters.pain_blocks,
#: read here): score 2 → −10 % (+ hang ≤ 85 %); score 3 → −10 % and cap 80 %.
#: A295: a pain reported on "other" (site not given) covers every loaded
#: exercise, the anchored four included.
PAIN_SITES: Dict[str, Tuple[str, ...]] = {
    AXIS_FINGER: ("fingers", "other"), AXIS_PULLING: ("elbow", "shoulder", "other"),
}
PAIN_MULT = 0.90
PAIN_CAP_SCORE2_HANG = 0.85
PAIN_CAP_SCORE3 = 0.80

#: Registry of exposures: entries older than this are pruned.
REGISTRY_KEEP_D = 120

_NO_DATE_AS_OF = "9999-12-31"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse(value: Any) -> Optional[date]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def round_half(value: float) -> float:
    return round(float(value) / 0.5) * 0.5


def floor_half(value: float) -> float:
    return math.floor(float(value) * 2 + 1e-9) / 2


def ceil_half(value: float) -> float:
    return math.ceil(float(value) * 2 - 1e-9) / 2


def rep_factor(reps: float) -> float:
    """NON-rounded Epley/Brzycki mean: 1RM = load × rep_factor(reps).

    Not ``estimate_1rm_from_reps``: that one rounds to 0.1 kg, which makes
    f(3) = f(4) = f(5) on small numbers and the rep conversion vanish (R4).
    Reps clamped to [1, 12].
    """
    r = max(1.0, min(12.0, float(reps)))
    if r <= 1.0:
        return 1.0
    return ((1 + r / 30.0) + 36.0 / (37.0 - r)) / 2.0


def prilepin_cap(sets: int, reps: int) -> float:
    total = int(sets) * int(reps)
    for max_total, max_reps, pct in PRILEPIN_BANDS:
        if total <= max_total and int(reps) <= max_reps:
            return pct
    return PRILEPIN_DEFAULT


def _bodyweight(state: Mapping[str, Any]) -> float:
    return float(state.get("bodyweight_kg") or ((state.get("body") or {}).get("weight_kg") or 0.0))


def phase_on(state: Mapping[str, Any], on: Optional[date]) -> str:
    """Phase id on ``on``, pause-aware (A223) via macro_position."""
    if on is None:
        return "base"
    from backend.engine.macro_position import position_on

    pos = position_on(state.get("macrocycle"), on)
    if pos and pos.get("phase_id"):
        return str(pos["phase_id"])
    phases = (state.get("macrocycle") or {}).get("phases") or []
    return str(phases[0].get("phase_id", "base")) if phases else "base"


def deload_source_phase(state: Mapping[str, Any]) -> str:
    """A328: the phase the deload's finger dose is cut from — the last
    non-deload phase of the macrocycle (``performance`` in a full cycle, and
    the fallback without one)."""
    ids = [str(p.get("phase_id")) for p in ((state.get("macrocycle") or {}).get("phases") or [])
           if isinstance(p, Mapping) and p.get("phase_id") and p.get("phase_id") != "deload"]
    return ids[-1] if ids else "performance"


def _pulling_pct(phase: str, intensity: str) -> float:
    from backend.engine.progression_v1 import PULLING_1RM_PCT, PULLING_1RM_PCT_DEFAULT

    return PULLING_1RM_PCT.get((phase, intensity), PULLING_1RM_PCT_DEFAULT)


def _hang_pct(phase: str, intensity: str) -> float:
    return HANG_PHASE_PCT.get((phase, intensity), HANG_PHASE_DEFAULT_PCT)


# ---------------------------------------------------------------------------
# Official max, tested gate
# ---------------------------------------------------------------------------

def official_for(state: Mapping[str, Any], exercise_id: str, on: Optional[date]) -> Optional[Dict[str, Any]]:
    """``retest_policy.official_max`` for the exercise's protocol.

    Without a date (B364 §2e) the freshest test is used with no freshness
    check: ``tested`` then only means "comes from a test".
    """
    protocol = EXERCISE_PROTOCOL.get(exercise_id)
    if protocol is None:
        return None
    if on is None:
        om = rp.official_max(state, protocol, _NO_DATE_AS_OF)
        if om is None:
            return None
        om = dict(om)
        om["tested"] = rp._cand_tested(om)
        om["age_days"] = None
        om["fresh"] = None
        return om
    return rp.official_max(state, protocol, on)


def is_anchored_and_tested(state: Mapping[str, Any], exercise_id: str, as_of: Any) -> bool:
    if exercise_id not in ANCHORED_EXERCISES:
        return False
    on = _parse(as_of)
    if on is None:
        return False
    om = official_for(state, exercise_id, on)
    return bool(om and om.get("tested"))


def _test_dates(state: Mapping[str, Any], family: str) -> List[str]:
    """Days of ``tests.*`` entries of a family (a test is an exposure)."""
    out: List[str] = []
    tests = state.get("tests") or {}
    if family == FAMILY_FINGER_MAX:
        for t in tests.get("max_strength") or []:
            if isinstance(t, Mapping) and str(t.get("test_id") or "") in _PROTOCOL_SECONDS and t.get("date"):
                out.append(str(t["date"])[:10])
        for b in ((state.get("baselines") or {}).get("loading_pin") or []):
            if isinstance(b, Mapping) and b.get("source") == "test" and b.get("updated_at"):
                out.append(str(b["updated_at"])[:10])
        hb = (state.get("baselines") or {}).get("hangboard") or []
        # Baselines only when a test log wrote them (an onboarding self-report
        # is persisted as source='test' with the onboarding day — not a test).
        if hb and isinstance(hb[0], Mapping) and hb[0].get("source") in rp._BASELINE_TESTED_SOURCES and hb[0].get("updated_at"):
            out.append(str(hb[0]["updated_at"])[:10])
    elif family == FAMILY_PULLING_MAX:
        for t in tests.get("pulling_strength") or []:
            if isinstance(t, Mapping) and t.get("test_id") == rp.PROTOCOL_PULLUP_2RM and t.get("date"):
                out.append(str(t["date"])[:10])
        pb = (state.get("baselines") or {}).get("pulling") or {}
        if isinstance(pb, Mapping) and pb.get("source") in rp._BASELINE_TESTED_SOURCES and pb.get("updated_at"):
            out.append(str(pb["updated_at"])[:10])
    return sorted(set(out))


# ---------------------------------------------------------------------------
# Working entry, pain, fatigue, guards
# ---------------------------------------------------------------------------

def working_entry(
    state: Mapping[str, Any], exercise_id: str, on: Optional[date],
    official_date: Optional[str], setup: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """The valid working entry: fresher than the official test (strictly),
    ≤ WORKING_ENTRY_MAX_AGE_D days old, with a ``next_total_load_kg``."""
    if on is None:
        return None
    from backend.engine.progression_v1 import _best_entry

    entry = _best_entry(dict(state), exercise_id, dict(setup or {}), on.isoformat(),
                        freshness_days=WORKING_ENTRY_MAX_AGE_D)
    if not entry or _num(entry.get("next_total_load_kg")) is None:
        return None
    upd = str(entry.get("updated_at") or "")[:10]
    if official_date and upd <= str(official_date)[:10]:
        return None
    return entry


def measured_evidence(
    item: Mapping[str, Any], axis: str, used_total: float, *, work_seconds: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """A302: the max implied by a measured set, or None without a measure.

    Hang: holding ``used_total`` for ``work_seconds`` + m seconds → the load
    holdable for exactly ``work_seconds`` is ``used × (1 + HANG_PCT_PER_S × m)``
    (timed hold capped at +RETEST_HANG_OVERHOLD_CAP_S, band read at its lower
    bound, a failed hang implies nothing). Pull: the last set stops one rep
    before failure → e1RM = used × rep_factor(last + 1) (the early-retest read).
    """
    if axis == AXIS_PULLING:
        last = _num(item.get("last_set_reps"))
        if last is None or last < 1:
            return None
        return {"one_rm_kg": round(used_total * rep_factor(last + 1), 1)}
    t = float(work_seconds or 0.0)
    if t <= 0:
        return None
    held = _num(item.get("hang_held_s"))
    if held is not None:
        over = min(held - t, RETEST_HANG_OVERHOLD_CAP_S)
    else:
        over = HANG_MARGIN_EVIDENCE_S.get(str(item.get("hang_margin") or ""))
    if over is None or over < 0:
        return None
    return {"total_kg": round(used_total * (1 + rp.HANG_PCT_PER_S * over), 1), "work_seconds": t}


def evidence_max(
    entry: Optional[Mapping[str, Any]], axis: str, on: Optional[date], official_date: Any,
    *, work_seconds: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """A302: the valid evidence of ``entry`` on ``on`` — measured against the
    current test, not in the future, ≤ EVIDENCE_MAX_AGE_D days old — as
    ``{value, date}``: a 1RM for pulls, the max at ``work_seconds`` for hangs."""
    if not entry or on is None:
        return None
    ev = entry.get("evidence")
    if not isinstance(ev, Mapping):
        return None
    if str(ev.get("official_date") or "")[:10] != str(official_date or "")[:10]:
        return None
    ev_d = _parse(ev.get("date"))
    if ev_d is None or ev_d > on or (on - ev_d).days > EVIDENCE_MAX_AGE_D:
        return None
    if axis == AXIS_PULLING:
        value = _num(ev.get("one_rm_kg"))
    else:
        value = _num(ev.get("total_kg"))
        ev_t = _num(ev.get("work_seconds"))
        if value is not None and ev_t and work_seconds and float(ev_t) != float(work_seconds):
            value = rp.convert_hang_seconds(value, int(ev_t), float(work_seconds))
    if value is None:
        return None
    return {"value": float(value), "date": ev_d.isoformat()}


def pain_for(state: Mapping[str, Any], axis: str, on: Optional[date]) -> Optional[Dict[str, Any]]:
    """Active pain block for the axis on ``on`` (R4 writes them; read-only here)."""
    if on is None:
        return None
    blocks = ((state.get("progression_counters") or {}).get("pain_blocks") or {})
    if not isinstance(blocks, Mapping):
        return None
    worst: Optional[Dict[str, Any]] = None
    for site in PAIN_SITES[axis]:
        b = blocks.get(site)
        if not isinstance(b, Mapping):
            continue
        start, until = _parse(b.get("from")), _parse(b.get("until"))
        score = int(_num(b.get("score")) or 0)
        if start is None or until is None or not (start <= on <= until) or score < 2:
            continue
        if worst is None or score > worst["score"]:
            worst = {"site": site, "score": score, "from": start.isoformat(), "until": until.isoformat()}
    return worst


def fatigue_for(state: Mapping[str, Any], axis: str, on: Optional[date]) -> Optional[Dict[str, Any]]:
    """3 hard/very_hard days on the axis in the 14 days before ``on``."""
    if on is None:
        return None
    days = ((state.get("progression_counters") or {}).get("hard_labels") or {}).get(axis) or []
    start = on - timedelta(days=FATIGUE_WINDOW_D)
    hits = sorted({str(d)[:10] for d in days
                   if (_parse(d) is not None and start <= _parse(d) < on)})
    if len(hits) >= FATIGUE_HARD_COUNT:
        return {"axis": axis, "hard_days": hits, "since": hits[FATIGUE_HARD_COUNT - 1]}
    return None


def _heavy_pull_days(state: Mapping[str, Any], on: date, one_rm: float, bw: float) -> List[str]:
    """Days in the 7 before ``on`` with a weighted pull ≥ 85 % of 1RM (measured
    load only) or a 2RM test."""
    since, until = on - timedelta(days=7), on - timedelta(days=1)
    days = set()
    for r in exposures(state, since=since, until=until, families=[FAMILY_PULLING_MAX]):
        total = r.get("used_total_load_kg")
        if total is None and r.get("used_external_load_kg") is not None:
            total = bw + float(r["used_external_load_kg"])
        if r.get("is_test") or (total is not None and total >= rp.HEAVY_PULL_PCT_1RM * one_rm):
            days.add(r["date"])
    for d in _test_dates(state, FAMILY_PULLING_MAX):
        pd = _parse(d)
        if pd is not None and since <= pd <= until:
            days.add(d)
    return sorted(days)


# ---------------------------------------------------------------------------
# anchored_load
# ---------------------------------------------------------------------------

def anchored_load(
    state: Mapping[str, Any],
    exercise_id: str,
    *,
    date: Any,
    phase_id: Optional[str] = None,
    intensity: str = CUSTOM_INTENSITY,
    sets: Optional[int] = None,
    reps: Optional[int] = None,
    work_seconds: Optional[float] = None,
    session_exercise_ids: Optional[Iterable[str]] = None,
    setup: Optional[Mapping[str, Any]] = None,
    catalog_intensity: Optional[float] = None,
    temporary_cuts: bool = True,
) -> Optional[Dict[str, Any]]:
    """The prescription of an anchored exercise on ``date``, or ``None``.

    ``None`` = not an anchored exercise, no official max, or not tested: the
    caller keeps its pre-B364 path. ``state`` must be the PERSISTED state
    (never the output of ``estimate_missing_baselines``).

    ``temporary_cuts=False`` (B413, D3 — the feedback's reference read only):
    the same prescription without the cuts of the day — the heavy-pull /
    same-session / finger-hard guards and the fatigue floor (pain has its own
    hold, ``measured_feedback.pain_hold_next``). Structural cap and phase
    floor stay.

    Returns::

        {exercise_id, axis, total, external, source: working_load|phase_target,
         phase_id, intensity, sets, reps | work_seconds, rep_scheme,
         official: {protocol, total, one_rm?, date, source, age_days,
                    confidence, converted},
         floor, cap, clamped,
         pct_of_official, guards: [...], pain?, fatigue?, ceiling_note?,
         no_date: bool}
    """
    if exercise_id not in ANCHORED_EXERCISES:
        return None
    on = _parse(date)
    om = official_for(state, exercise_id, on)
    if not om or not om.get("tested"):
        return None

    bw = _bodyweight(state)
    phase = (phase_id or phase_on(state, on)) if on is not None else "base"
    if intensity not in ("easy", "medium", "hard"):
        intensity = CUSTOM_INTENSITY
    axis = axis_of(exercise_id)
    if phase == "deload" and axis == AXIS_FINGER:
        return _deload_hang(state, exercise_id, date=date, intensity=intensity, sets=sets,
                            work_seconds=work_seconds, session_exercise_ids=session_exercise_ids,
                            setup=setup, temporary_cuts=temporary_cuts)
    entry = working_entry(state, exercise_id, on, om.get("date"), setup)
    guards: List[Dict[str, Any]] = []
    n_sets = int(sets or CATALOG_SETS[exercise_id])
    evidence_out: Optional[Dict[str, Any]] = None

    official_out: Dict[str, Any] = {
        "protocol": om.get("protocol"),
        "total": om.get("total_kg"),
        "date": om.get("date"),
        "source": om.get("source"),
        "age_days": om.get("age_days"),
        "confidence": om.get("stored_confidence"),
        "converted": bool(om.get("converted")),
    }

    if axis == AXIS_PULLING:
        r = int(reps or CATALOG_REPS[exercise_id])
        ratio = CHINUP_TO_PULLUP_RATIO if exercise_id == "weighted_chinup" else 1.0
        one_rm = float(om["one_rm_kg"]) * ratio
        official_out["one_rm"] = round(one_rm, 1)
        ref = one_rm
        # A302: the ceiling follows a measured 1RM above the official one.
        ev = evidence_max(entry, axis, on, om.get("date"))
        cap_rm = one_rm
        if ev is not None and ev["value"] > one_rm:
            cap_rm = ev["value"]
            evidence_out = {"one_rm": round(cap_rm, 1), "date": ev["date"]}
        cap = min(prilepin_cap(n_sets, r) * cap_rm, cap_rm / rep_factor(r + 2))
        floor = _pulling_pct(phase, "easy") * one_rm
        if entry is not None:
            last_r = _num(entry.get("last_reps")) or CATALOG_REPS[exercise_id]
            total0 = float(entry["next_total_load_kg"]) * rep_factor(last_r) / rep_factor(r)
            lp, li = entry.get("phase_id_at_log"), entry.get("intensity_at_log")
            if lp and li:
                total0 *= _pulling_pct(phase, intensity) / _pulling_pct(str(lp), str(li))
            source = "working_load"
        else:
            total0 = (_pulling_pct(phase, intensity) * one_rm
                      * rep_factor(CATALOG_REPS[exercise_id]) / rep_factor(r))
            source = "phase_target"
        rep_scheme = f"{n_sets}x{r}"
        dose: Dict[str, Any] = {"reps": r}
    else:
        t = float(work_seconds or HANG_SECONDS[exercise_id])
        proto_s = _PROTOCOL_SECONDS[om["protocol"]]
        official_t = float(om["total_kg"])
        if t != proto_s:
            official_t = rp.convert_hang_seconds(official_t, proto_s, t)
        official_out["total_at_duration"] = round(official_t, 1)
        ref = official_t
        # A302: the ceiling follows a measured max above the official one.
        ev = evidence_max(entry, axis, on, om.get("date"), work_seconds=t)
        cap_t = official_t
        if ev is not None and ev["value"] > official_t:
            cap_t = ev["value"]
            evidence_out = {"total_at_duration": round(cap_t, 1), "date": ev["date"]}
        hold_cap = cap_t / (1 + rp.HANG_PCT_PER_S * RESERVE_S)
        cap = min(hold_cap, HANG_PHASE_CAP.get(phase, HANG_PHASE_DEFAULT_CAP) * cap_t)
        floor = HANG_PHASE_FLOOR.get(phase, HANG_PHASE_DEFAULT_FLOOR) * official_t
        if entry is not None:
            last_t = _num(entry.get("last_work_seconds")) or float(HANG_SECONDS[exercise_id])
            total0 = float(entry["next_total_load_kg"]) * (1 + rp.HANG_PCT_PER_S * (last_t - t))
            lp, li = entry.get("phase_id_at_log"), entry.get("intensity_at_log")
            if lp and li:
                total0 *= _hang_pct(phase, intensity) / _hang_pct(str(lp), str(li))
            source = "working_load"
        else:
            # Cold target unchanged (B364 §2): catalog intensity × the 7 s max,
            # exactly what _max_hang_suggested has always done — the 5 s does
            # not count the seconds twice.
            om7 = rp.official_max(state, rp.PROTOCOL_HANG_7S, on or _NO_DATE_AS_OF) or om
            intensity_pct = catalog_intensity or CATALOG_HANG_INTENSITY[exercise_id]
            total0 = float(intensity_pct) * float(om7["total_kg"])
            source = "phase_target"
        rep_scheme = f"{n_sets}x{int(t) if float(t).is_integer() else t}s"
        dose = {"work_seconds": t}

    # B413: the cap is the full structural cap — no re-entry factor.
    cap_eff = cap

    pain = pain_for(state, axis, on)
    if pain is not None:
        cap_eff *= PAIN_MULT
        total0 *= PAIN_MULT
        # B364 review: the phase floor moves down with the pain cut. Otherwise
        # floor_eff = min(floor, cap after pain) stays at the phase floor
        # whenever the cap is above it, and a working load near the floor is
        # lifted straight back up: score 2 → −2 % instead of −10 %.
        floor *= PAIN_MULT
        pain_cap = PAIN_CAP_SCORE3 if pain["score"] >= 3 else (PAIN_CAP_SCORE2_HANG if axis == AXIS_FINGER else None)
        if pain_cap is not None:
            cap_eff = min(cap_eff, pain_cap * ref)

    if axis == AXIS_PULLING and on is not None and temporary_cuts:
        heavy = _heavy_pull_days(state, on, ref, bw)
        if len(heavy) >= HEAVY_PULL_WEEKLY_MAX:
            guard_cap = HEAVY_PULL_GUARD_CAP_PCT * ref
            if guard_cap < cap_eff:
                cap_eff = guard_cap
                guards.append({"guard": "heavy_pull_week", "heavy_days": heavy})
        ids = [str(i) for i in (session_exercise_ids or [])]
        if any(stimulus_of(i) == FAMILY_FINGER_MAX for i in ids):
            same_cap = SAME_SESSION_PULL_CAP_PCT * ref
            if same_cap < cap_eff:
                cap_eff = same_cap
                guards.append({"guard": "same_session_finger"})
    if axis == AXIS_FINGER and on is not None and entry is not None and temporary_cuts:
        last_total = _num(entry.get("last_total_load_kg"))
        hard_days = finger_hard_days(state, since=on - timedelta(days=FINGER_FREEZE_WINDOW_D),
                                     until=on - timedelta(days=1))
        if last_total is not None and hard_days:
            last_t = _num(entry.get("last_work_seconds")) or float(HANG_SECONDS[exercise_id])
            frozen = last_total * (1 + rp.HANG_PCT_PER_S * (last_t - float(dose["work_seconds"])))
            if frozen < cap_eff:
                cap_eff = frozen
                guards.append({"guard": "finger_hard_recent", "days": sorted({d["date"] for d in hard_days})})

    cap_r = floor_half(cap_eff)
    floor_eff = min(floor, cap_eff)
    floor_r = min(ceil_half(floor_eff), cap_r)
    total = round_half(total0)
    clamped: Optional[str] = None
    if total > cap_r:
        total, clamped = cap_r, "cap"
    elif total < floor_r:
        total, clamped = floor_r, "floor"

    fatigue = fatigue_for(state, axis, on) if temporary_cuts else None
    if fatigue is not None and total > floor_r:
        total, clamped = floor_r, "fatigue_floor"

    external = round_half(total - bw)
    out: Dict[str, Any] = {
        "exercise_id": exercise_id,
        "axis": axis,
        "total": total,
        "external": external,
        "source": source,
        "phase_id": phase,
        "intensity": intensity,
        "sets": n_sets,
        **dose,
        "rep_scheme": rep_scheme,
        "official": official_out,
        "floor": floor_r,
        "cap": cap_r,
        "clamped": clamped,
        "pct_of_official": round(total / ref, 3) if ref else None,
        "guards": guards,
        "no_date": on is None,
    }
    if pain is not None:
        out["pain"] = pain
    if fatigue is not None:
        out["fatigue"] = fatigue
    if evidence_out is not None:
        out["evidence"] = evidence_out
    if clamped == "cap" and entry is not None and str(entry.get("last_feedback_label") or "") in ("easy", "very_easy"):
        measure = "the last-set reps" if axis == AXIS_PULLING else "the hang margin"
        out["ceiling_note"] = (
            f"You are at the ceiling of your max — log {measure} when it feels easy and the ceiling follows."
        )
    return out


def _deload_hang(
    state: Mapping[str, Any],
    exercise_id: str,
    *,
    date: Any,
    intensity: str,
    sets: Optional[int],
    work_seconds: Optional[float],
    session_exercise_ids: Optional[Iterable[str]],
    setup: Optional[Mapping[str, Any]],
    temporary_cuts: bool,
) -> Optional[Dict[str, Any]]:
    """A328 (D288 R3): a max hang in the deload — "the phase working load
    −10 %, ≥ 3 s in reserve".

    The previous phase's prescription at intensity "hard" on the same date
    (its working load normalised, or its cold target; its pain, guards and
    fatigue already applied) x DELOAD_LOAD_FACTOR, never above that
    prescription's structural cap (3 s of reserve). The deload rows of the
    phase tables (cap 0.70) no longer apply to hangs. Pure."""
    from backend.engine.macrocycle_v1 import DELOAD_LOAD_FACTOR

    src = deload_source_phase(state)
    base = anchored_load(state, exercise_id, date=date, phase_id=src, intensity="hard", sets=sets,
                         work_seconds=work_seconds, session_exercise_ids=session_exercise_ids,
                         setup=setup, temporary_cuts=temporary_cuts)
    if base is None:
        return None
    cap_r = float(base["cap"])
    cut = round_half(float(base["total"]) * DELOAD_LOAD_FACTOR)
    total = min(cut, cap_r)
    floor_r = min(ceil_half(float(base["floor"]) * DELOAD_LOAD_FACTOR), total)
    ref = _num((base.get("official") or {}).get("total_at_duration"))
    out = dict(base)
    out.pop("ceiling_note", None)  # the deload dose is a cut, never "at the ceiling"
    out.update({
        "total": total,
        "external": round_half(total - _bodyweight(state)),
        "phase_id": "deload",
        "intensity": intensity,
        "floor": floor_r,
        "cap": cap_r,
        # The previous phase's clamp is its business (kept in `deload`).
        "clamped": "cap" if cut > cap_r else None,
        "pct_of_official": round(total / ref, 3) if ref else None,
        "deload": {"factor": DELOAD_LOAD_FACTOR, "from_phase": src, "from_total": base["total"],
                   "from_clamped": base.get("clamped")},
    })
    return out


def anchored_suggested_fields(anch: Mapping[str, Any]) -> Dict[str, Any]:
    """Fields to merge into an instance's ``suggested`` (resolver shape included:
    ``target_total_load_kg`` / ``added_weight_kg`` / ``assistance_kg`` are
    overwritten so no field of the instance disagrees with the prescription)."""
    total, external = float(anch["total"]), float(anch["external"])
    fields: Dict[str, Any] = {
        "schema_version": "progression_targets.v1",
        "suggested_total_load_kg": total,
        "suggested_external_load_kg": external,
        "suggested_rep_scheme": anch["rep_scheme"],
        "load_source": "anchored",
        "anchored": anchor_summary(anch),
        "target_total_load_kg": total,
        "added_weight_kg": external if external >= 0 else 0.0,
        "assistance_kg": -external if external < 0 else 0.0,
    }
    if anch["exercise_id"] == "weighted_pullup" or anch["exercise_id"] == "weighted_chinup":
        fields["reference_2rm_total_kg"] = anch["official"]["total"]
    if anch.get("ceiling_note"):
        fields["ceiling_note"] = anch["ceiling_note"]
    return fields


def anchor_summary(anch: Mapping[str, Any]) -> Dict[str, Any]:
    """Compact, UI/coach-safe description of an anchored prescription."""
    keys = ("source", "phase_id", "intensity", "floor", "cap", "clamped", "pct_of_official",
            "official", "evidence", "guards", "pain", "fatigue", "no_date", "deload")
    return {k: anch[k] for k in keys if k in anch}


# ---------------------------------------------------------------------------
# Custom sessions resolved at read time
# ---------------------------------------------------------------------------

LOAD_MODES = ("anchored", "fixed")


def effective_load_mode(exercise: Mapping[str, Any]) -> Optional[str]:
    """'anchored' | 'fixed' for an anchored exercise (missing → 'anchored'), None otherwise."""
    if str(exercise.get("exercise_id") or "") not in ANCHORED_EXERCISES:
        return None
    mode = exercise.get("load_mode")
    return mode if mode in LOAD_MODES else "anchored"


#: A302: catalog load models whose custom rows follow the working load.
FOLLOWED_LOAD_MODELS = ("external_load", "total_load")


def custom_working_load(
    state: Mapping[str, Any], exercise: Mapping[str, Any], on: Any,
) -> Optional[Dict[str, Any]]:
    """A302: the working load a NON-anchored custom row carries on ``on``.

    Same read as a planned session (``inject_targets``): the working entry of
    the exercise (external_load: wide B288 window; total_load: 60 days), its
    ``next_external_load_kg`` (or ``next_total_load_kg`` − bodyweight),
    rescaled to the row's reps when the entry's load belongs to another rep
    target (B427, ``progression_v1.working_external_at_reps``: ``rescale`` in
    the result). None — the stored kg stays — for a row in mode 'fixed', a
    ladder row (A298 sets its dose), a loading-pin exercise (per-hand loads), a
    model that carries no kg, or no working entry yet.
    """
    eid = str(exercise.get("exercise_id") or "")
    if not eid or eid in ANCHORED_EXERCISES or exercise.get("load_mode") == "fixed":
        return None
    if exercise.get("progress_mode") == "ladder" or exercise.get("progress_source") == "bw_ladder":
        return None
    day = _parse(on)
    if day is None:
        return None
    from backend.engine import measured_feedback as mf
    from backend.engine.progression_v1 import (
        EXTERNAL_LOAD_FRESHNESS_DAYS,
        _best_entry,
        _load_catalog_cache,
        working_external_at_reps,
    )

    cat = _load_catalog_cache().get(eid, {})
    model = cat.get("load_model") or exercise.get("load_model")
    if model not in FOLLOWED_LOAD_MODELS or cat.get("loading_pin"):
        return None
    fresh = EXTERNAL_LOAD_FRESHNESS_DAYS if model == "external_load" else WORKING_ENTRY_MAX_AGE_D
    entry = _best_entry(dict(state), eid, {}, day.isoformat(), freshness_days=fresh)
    if not entry:
        return None
    if _num(entry.get("next_external_load_kg")) is not None:
        external = round_half(float(entry["next_external_load_kg"]))
    elif _num(entry.get("next_total_load_kg")) is not None:
        external = round_half(float(entry["next_total_load_kg"]) - _bodyweight(state))
    else:
        return None
    # B427 (D291-02): the row's reps against the entry's dp_target_reps — the
    # same rescale as a planned session (bench 75 kg at 6 → 79.5 kg at 4).
    reps = _int(exercise.get("reps")) or mf.prescribed_reps_of(eid)
    external, rescale = working_external_at_reps(
        entry, eid, reps, external, bodyweight=_bodyweight(state), load_model=model,
    )
    out: Dict[str, Any] = {"external": external, "updated_at": str(entry.get("updated_at") or "")[:10]}
    if rescale is not None:
        out["rescale"] = rescale
    return out


def resolve_custom_exercises(
    state: Mapping[str, Any], exercises: Sequence[Mapping[str, Any]], on: Any,
) -> List[Dict[str, Any]]:
    """Copies of a custom session's exercises with the anchored loads of ``on``.

    - anchored exercise, mode 'anchored', tested athlete → ``load_kg`` is the
      external load of ``anchored_load`` on that date (≥ 0; an assisted hang
      shows 0 + ``suggested_external_load_kg`` < 0), the stored kg moves to
      ``stored_load_kg``; the stored ``sets`` are kept (B414: no re-entry
      set cap any more);
    - mode 'fixed' → the user's kg, untouched, ``load_source: 'user_fixed'``;
    - untested athlete → stored kg untouched (pre-B364 behaviour);
    - A302: any other loaded row (curl, RDL, wrist curl…) carries the working
      load of ``on`` (``custom_working_load``), the stored kg in
      ``stored_load_kg``, ``load_source: 'working_load'`` — the feedback moves
      the custom like it moves a planned session. Mode 'fixed' keeps the kg.
    Never mutates the input.
    """
    out: List[Dict[str, Any]] = []
    for ex in exercises or []:
        if not isinstance(ex, Mapping):
            continue
        copy = dict(ex)
        mode = effective_load_mode(copy)
        if mode is None:
            if copy.get("load_mode") == "fixed":
                copy["load_source"] = "user_fixed"
            else:
                wl = custom_working_load(state, copy, on)
                if wl is not None:
                    copy["stored_load_kg"] = ex.get("load_kg")
                    copy["load_kg"] = max(0.0, wl["external"])
                    copy["suggested_external_load_kg"] = wl["external"]
                    copy["load_source"] = "working_load"
                    copy["working_load_from"] = wl["updated_at"]
                    if wl.get("rescale") is not None:
                        copy["load_rescale"] = wl["rescale"]
            out.append(copy)
            continue
        copy["load_mode"] = mode
        if mode == "fixed":
            copy["load_source"] = "user_fixed"
            out.append(copy)
            continue
        anch = anchored_load(
            state, str(copy["exercise_id"]), date=on, intensity=CUSTOM_INTENSITY,
            sets=_int(copy.get("sets")), reps=_int(copy.get("reps")),
            work_seconds=_num(copy.get("work_seconds")),
        )
        if anch is not None:
            copy["stored_load_kg"] = ex.get("load_kg")
            copy["load_kg"] = max(0.0, float(anch["external"]))
            copy["suggested_external_load_kg"] = anch["external"]
            copy["suggested_total_load_kg"] = anch["total"]
            copy["load_source"] = "anchored"
            copy["anchored"] = anchor_summary(anch)
            if anch.get("ceiling_note"):
                copy["ceiling_note"] = anch["ceiling_note"]
        out.append(copy)
    return out


def _int(value: Any) -> Optional[int]:
    n = _num(value)
    return int(n) if n is not None and n > 0 else None


# ---------------------------------------------------------------------------
# Feedback: working-load progression, fatigue labels, retest signals, registry
# ---------------------------------------------------------------------------

def _used_total(item: Mapping[str, Any], bw: float) -> Optional[float]:
    total = _num(item.get("used_total_load_kg"))
    if total is not None:
        return total
    ext = _num(item.get("used_external_load_kg"))
    if ext is not None:
        return ext + bw
    return None


def _hang_measured_step(item: Mapping[str, Any], target_s: float) -> Optional[float]:
    held = _num(item.get("hang_held_s"))
    if held is not None:
        over = held - target_s
        if over >= 5:
            return 4.0
        if over >= 3:
            return 2.0
        if over >= 0:
            return 0.0
        return -4.0 if over < -2 else -2.0
    margin = str(item.get("hang_margin") or "")
    return {">5": 4.0, "3-5": 2.0, "0-2": 0.0, "failed": -2.0}.get(margin)


def _pull_measured_step(item: Mapping[str, Any], reps: int, used_total: float) -> Optional[float]:
    last = _num(item.get("last_set_reps"))
    if last is None:
        return None
    if last >= reps + 3:
        return 5.0
    if last >= reps + 1:
        return 2.5
    if last >= reps:
        return 0.0
    return round_half(used_total * -0.025) or -0.5


def _record_hard_label(counters: Dict[str, Any], axis: str, date_value: str) -> None:
    hl = counters.setdefault("hard_labels", {})
    if not isinstance(hl, dict):
        hl = {}
        counters["hard_labels"] = hl
    days = sorted({str(d)[:10] for d in (hl.get(axis) or [])} | {date_value})
    newest = _parse(days[-1])
    if newest is not None:
        floor_d = (newest - timedelta(days=HARD_LABELS_KEEP_D)).isoformat()
        days = [d for d in days if d >= floor_d]
    hl[axis] = days


def _record_retest_signal(counters: Dict[str, Any], exercise_id: str, date_value: str, official_date: str) -> None:
    sig = counters.setdefault("retest_signals", {})
    if not isinstance(sig, dict):
        sig = {}
        counters["retest_signals"] = sig
    cur = sig.get(exercise_id) if isinstance(sig.get(exercise_id), dict) else {}
    if str(cur.get("official_date") or "") != str(official_date):
        cur = {"official_date": str(official_date), "dates": []}
    dates = sorted({str(d)[:10] for d in (cur.get("dates") or [])} | {date_value})
    sig[exercise_id] = {
        "count": len(dates),
        "last_date": dates[-1],
        "dates": dates,
        "official_date": str(official_date),
    }


def apply_anchored_feedback(
    updated: Dict[str, Any],
    item: Mapping[str, Any],
    *,
    feedback_label: Optional[str],
    date_value: str,
    planned_session: Optional[Mapping[str, Any]],
    planned_prescription: Mapping[str, Any],
    setup_source: Mapping[str, Any],
    session_key: Optional[str] = None,
) -> bool:
    """Working-load progression of an anchored exercise for a TESTED athlete.

    Returns False when it does not apply (not anchored, no date, not tested on
    that date) so the caller keeps the pre-B364 branch. Returns True when it
    handled the item — even if nothing was written (no load, a log older than
    the official test or than the stored entry).

    Never touches tests/baselines. Idempotent: next = used + step, so the same
    log applied twice writes the same entry.
    """
    from backend.engine.progression_v1 import (
        _find_working_load_entry,
        _intensity_label,
        _progression_setup_and_key,
    )

    exercise_id = str(item.get("exercise_id") or "")
    if exercise_id not in ANCHORED_EXERCISES:
        return False
    on = _parse(date_value)
    if on is None:
        return False
    om = rp.official_max(updated, EXERCISE_PROTOCOL[exercise_id], on)
    if not om or not om.get("tested"):
        return False

    bw = _bodyweight(updated)
    used_total = _used_total(item, bw)
    if used_total is None:
        return True
    if date_value < str(om["date"]):
        return True  # older than the test: the test supersedes it

    setup, key = _progression_setup_and_key(exercise_id, dict(setup_source))
    existing = next(
        (e for e in ((updated.get("working_loads") or {}).get("entries") or [])
         if isinstance(e, dict) and str(e.get("key") or "") == key),
        None,
    )
    if existing is not None and str(existing.get("updated_at") or "") > date_value:
        return True  # a newer log already moved the working load

    axis = axis_of(exercise_id)
    # A295: ``feedback_label`` None = not rated → hold (same as 'ok').
    label = feedback_label if feedback_label in HANG_LABEL_STEP_KG else "ok"
    completed = item.get("completed") is not False and str(item.get("feedback_label") or "") != "skipped"
    # A295 (R4 §3a): fewer sets than prescribed may be a skipped set — never a
    # reason to go up (a hard label can still bring the load down).
    sets_done, sets_presc = _num(item.get("completed_sets")), (
        _num(item.get("prescribed_sets")) or _num(planned_prescription.get("sets")))
    all_sets = not (sets_done is not None and sets_presc is not None and sets_done < sets_presc)
    # A295: a pain block on this axis freezes upward steps and retest signals.
    pain_now = pain_for(updated, axis, on)
    phase = phase_on(updated, on)
    intensity = _intensity_label(dict(planned_session)) if planned_session else CUSTOM_INTENSITY
    counters = updated.setdefault("progression_counters", {})
    if phase == "deload" and axis == AXIS_FINGER:
        # A328 (D288 R3): the deload hang is a cut of the previous phase's
        # load (`_deload_hang`), not a new level — its feedback never rewrites
        # the working load (frozen, like the bodyweight ladders). Written with
        # phase 'deload' (pct 0.65) it would come back x 1.23 in the next base
        # (0.80 / 0.65). A hard / very_hard label still counts (fatigue), pain
        # is the pain blocks' business, as before. Pulls: unchanged (no pull in
        # the deload form; the B414 expiry test pins their closed loop).
        if feedback_label in ("hard", "very_hard"):
            _record_hard_label(counters, axis, date_value)
        return True
    fields: Dict[str, Any] = {}
    # A302: this session's measure becomes the evidence only when it is clean.
    evidence_ok = completed and all_sets and pain_now is None and feedback_label not in ("hard", "very_hard")

    if axis == AXIS_PULLING:
        reps_raw = (item.get("reps") if item.get("reps") is not None else
                    item.get("prescribed_reps") if item.get("prescribed_reps") is not None else
                    planned_prescription.get("reps"))
        reps = int(_num(reps_raw) or CATALOG_REPS[exercise_id]) or CATALOG_REPS[exercise_id]
        if label in PULL_LABEL_STEP_KG:
            step = PULL_LABEL_STEP_KG[label]
        else:
            step = round_half(used_total * PULL_LABEL_STEP_PCT[label])
        measured = _pull_measured_step(item, reps, used_total)
        if measured is not None:
            step = measured
        step = min(step, PULL_MAX_STEP_KG)
        if not completed or not all_sets or pain_now is not None:
            step = min(step, 0.0)
        next_total = round_half(used_total + step)
        ratio = CHINUP_TO_PULLUP_RATIO if exercise_id == "weighted_chinup" else 1.0
        one_rm = float(om["one_rm_kg"]) * ratio
        new_ev = measured_evidence(item, axis, used_total) if evidence_ok else None
        if new_ev is not None:
            fields["evidence"] = {**new_ev, "date": date_value, "official_date": str(om["date"])[:10]}
        ev = evidence_max(fields if new_ev is not None else existing, axis, on, om["date"])
        cap_rm = max(one_rm, ev["value"]) if ev is not None else one_rm
        # Structural clamp at write: never above the (r+2)RM of the 1RM
        # (A302: of the measured 1RM when it is higher).
        next_total = min(next_total, floor_half(cap_rm / rep_factor(reps + 2)))
        fields["last_reps"] = reps
        last_set = _num(item.get("last_set_reps"))
        if last_set is not None:
            fields["last_set_reps"] = int(last_set)
            if used_total * rep_factor(last_set + 1) > one_rm and pain_now is None and all_sets:
                _record_retest_signal(counters, exercise_id, date_value, str(om["date"]))
    else:
        t = float(_num(planned_prescription.get("work_seconds")) or _num(item.get("work_seconds"))
                  or _num(item.get("prescribed_work_seconds")) or HANG_SECONDS[exercise_id])
        official_t = float(om["total_kg"])
        proto_s = _PROTOCOL_SECONDS[om["protocol"]]
        if t != proto_s:
            official_t = rp.convert_hang_seconds(official_t, proto_s, t)
        step = HANG_LABEL_STEP_KG[label]
        measured = _hang_measured_step(item, t)
        if measured is not None:
            step = measured
        if not completed or not all_sets or pain_now is not None:
            step = min(step, 0.0)
        next_total = round_half(used_total + step)
        # Escalation: ≤ +5 % of the official max per rolling 7-day window.
        anchor = (existing or {}).get("escalation_anchor") if existing else None
        anchor_d = _parse((anchor or {}).get("date"))
        if anchor is None or anchor_d is None or (on - anchor_d).days >= FINGER_RISE_WINDOW_D:
            anchor = {"date": date_value, "total_kg": round_half(used_total)}
        rise_cap = floor_half(float(anchor["total_kg"]) + FINGER_MAX_RISE_PCT * official_t)
        next_total = min(next_total, rise_cap)
        new_ev = measured_evidence(item, axis, used_total, work_seconds=t) if evidence_ok else None
        if new_ev is not None:
            fields["evidence"] = {**new_ev, "date": date_value, "official_date": str(om["date"])[:10]}
        ev = evidence_max(fields if new_ev is not None else existing, axis, on, om["date"], work_seconds=t)
        cap_t = max(official_t, ev["value"]) if ev is not None else official_t
        # Structural clamp at write: never above the 3-s-reserve load
        # (A302: of the measured max when it is higher).
        next_total = min(next_total, floor_half(cap_t / (1 + rp.HANG_PCT_PER_S * RESERVE_S)))
        fields["last_work_seconds"] = t
        fields["escalation_anchor"] = anchor
        held = _num(item.get("hang_held_s"))
        if held is not None:
            fields["last_hang_held_s"] = held
            held_c = min(held, t + RETEST_HANG_OVERHOLD_CAP_S)
            if (held_c > t + RETEST_HANG_OVERHOLD_S and used_total >= RETEST_HANG_MIN_PCT * official_t
                    and pain_now is None):
                _record_retest_signal(counters, exercise_id, date_value, str(om["date"]))

    # A295 review: under a pain block the read side prescribed −10 %; storing
    # the reduced load as the new working load compounded the cut every
    # session. Hold the pre-block working load (down steps still apply).
    from backend.engine import measured_feedback as mf

    # The reference reads of this date (pain hold, B413 unrated keep).
    read_kw = dict(
        date=date_value, intensity=intensity,
        sets=_num(planned_prescription.get("sets")) and int(_num(planned_prescription.get("sets"))),
        reps=reps if axis == AXIS_PULLING else None,
        work_seconds=t if axis != AXIS_PULLING else None,
        session_exercise_ids=[str(i.get("exercise_id") or "") for i in
                              ((planned_session or {}).get("exercise_instances") or [])],
        setup=setup,
    )
    if pain_now is not None:
        # The pre-block reference: this date's prescription without the block
        # (exact whether it came from the working load or the phase target).
        unpained = anchored_load(mf.state_without_pain(updated), exercise_id, **read_kw)
        pained = anchored_load(updated, exercise_id, **read_kw)
        held_next, hold = mf.pain_hold_next(
            existing, field="next_total_load_kg", used=used_total, computed_next=next_total,
            session_key=session_key or f"{date_value}|", date_value=date_value,
            reference_before=(unpained or {}).get("total"), reference_cut=(pained or {}).get("total"),
        )
        if axis == AXIS_PULLING:
            held_next = min(held_next, floor_half(cap_rm / rep_factor(reps + 2)))
        else:
            held_next = min(held_next, floor_half(cap_t / (1 + rp.HANG_PCT_PER_S * RESERVE_S)))
            if fields["escalation_anchor"].get("date") == date_value:
                # A reset anchor must not sit on the pain-reduced load either.
                fields["escalation_anchor"] = {"date": date_value, "total_kg": round_half(max(held_next, used_total))}
        next_total = held_next
        fields["pain_hold"] = hold
    elif existing is not None:
        # B413 (D3): a done item with no label and no measure is an 'ok' that
        # never rewrites the memory lower than what the memory proposed for
        # this session without the temporary cuts (guards, fatigue floor —
        # B413 also removed the re-entry factor). The athlete did the cut
        # prescription: the entry stays as it was (escalation anchor
        # included), only its date is refreshed. Not done, skipped, a measure
        # or a rated 'ok' keep following the load used.
        sid = str(session_key or "").split("|", 1)[-1] if session_key else ""
        presc_sets = _num(planned_prescription.get("sets")) or _num(item.get("prescribed_sets"))
        if mf.unrated_done(item, feedback_label, player_session=sid.startswith(("custom_", "generated_")),
                           dose_sets=int(presc_sets) if presc_sets else None):
            uncut = anchored_load(updated, exercise_id, temporary_cuts=False, **read_kw)
            if uncut is not None and uncut["source"] == "working_load" and next_total < float(uncut["total"]) - 1e-9:
                existing["updated_at"] = max(str(existing.get("updated_at") or ""), date_value)
                return True

    if feedback_label in ("hard", "very_hard"):
        _record_hard_label(counters, axis, date_value)

    entry = _find_working_load_entry(updated, exercise_id, setup)
    if pain_now is None:
        entry.pop("pain_hold", None)
    for stale in ("e2rm_total_kg", "next_external_load_kg_legacy"):
        entry.pop(stale, None)
    entry.update({
        "exercise_id": exercise_id,
        "key": key,
        "setup": setup,
        "last_completed": bool(completed),
        "last_feedback_label": feedback_label,
        "last_rated": feedback_label is not None or any(
            item.get(k) is not None for k in ("last_set_reps", "hang_margin", "hang_held_s")),
        "last_total_load_kg": round_half(used_total),
        "last_external_load_kg": round_half(used_total - bw),
        "next_total_load_kg": next_total,
        "next_external_load_kg": round_half(next_total - bw),
        "phase_id_at_log": phase,
        "intensity_at_log": intensity,
        "anchored": True,
        "updated_at": date_value,
        **fields,
    })
    return True


def hang_write_cap(state: Mapping[str, Any], work_seconds: float, date_value: Any) -> Optional[float]:
    """A295 review — write-side cap of a measured or labelled finger hang
    OUTSIDE the anchored four (max_hang_10s, horst_7_53): the same structural
    ceiling as the anchored hang (3 s of reserve, phase cap) on the official
    7 s max converted to ``work_seconds`` (A302: or on the measured max of the
    7 s hang when it is higher). ``None`` for an untested athlete
    (no official max → pre-B364 behaviour, only the 7-day rise limit)."""
    on = _parse(date_value)
    if on is None:
        return None
    om = rp.official_max(state, rp.PROTOCOL_HANG_7S, on)
    if not om or not om.get("tested") or _num(om.get("total_kg")) is None:
        return None
    official_t = float(om["total_kg"])
    t = float(work_seconds or _PROTOCOL_SECONDS[rp.PROTOCOL_HANG_7S])
    if t != _PROTOCOL_SECONDS[rp.PROTOCOL_HANG_7S]:
        official_t = rp.convert_hang_seconds(official_t, _PROTOCOL_SECONDS[rp.PROTOCOL_HANG_7S], t)
    # A302: a measured 7 s max hang above the official max lifts this ceiling too.
    ev = evidence_max(working_entry(state, "max_hang_7s", on, om.get("date")), AXIS_FINGER, on,
                      om.get("date"), work_seconds=t)
    if ev is not None and ev["value"] > official_t:
        official_t = ev["value"]
    phase = phase_on(state, on)
    if phase == "deload":
        phase = deload_source_phase(state)  # A328: the deload cap 0.70 no longer applies to hangs
    return floor_half(min(official_t / (1 + rp.HANG_PCT_PER_S * RESERVE_S),
                          HANG_PHASE_CAP.get(phase, HANG_PHASE_DEFAULT_CAP) * official_t))


def record_exposures(updated: Dict[str, Any], log_entry: Mapping[str, Any]) -> None:
    """Append the log's stimulus exposures to the persisted registry
    ``progression_counters.stimulus_exposures`` (the ONE registry, A288 view
    reads it). One row per (date, exercise_id); the "was it done" rule is
    ``stimulus.row_done`` (through ``logged_entry_counts``, B414). Pruned to
    REGISTRY_KEEP_D days."""
    from backend.engine.progression_v1 import _is_test_log

    date_value = str(log_entry.get("date") or "")[:10]
    if _parse(date_value) is None:
        return
    sid = str(log_entry.get("session_id") or "")
    player = sid.startswith("custom_") or sid.startswith("generated_")
    session_is_test = _is_test_log(dict(log_entry))
    bw = _bodyweight(updated)
    planned_sets: Dict[str, Any] = {}
    for s in log_entry.get("planned") or []:
        for inst in (s or {}).get("exercise_instances") or []:
            eid = str(inst.get("exercise_id") or "")
            if eid and eid not in planned_sets:
                planned_sets[eid] = (inst.get("prescription") or {}).get("sets")
    items = ((log_entry.get("actual") or {}).get("exercise_feedback_v1") or [])
    rows: List[Tuple[str, Dict[str, Any]]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        eid = str(item.get("exercise_id") or "")
        fam = stimulus_of(eid)
        # B414 review: the dose of a completed:false item is its planned twin
        # (as the stimulus views and the ladder seed read it), else its own
        # prescribed_sets — one verdict for the registry and the views.
        planned_dose = _num(planned_sets.get(eid))
        if not fam or not logged_entry_counts(
                item, player_session=player,
                dose_sets=int(planned_dose) if planned_dose and planned_dose > 0 else None):
            continue
        sets_done = _num(item.get("completed_sets"))
        sets_presc = _num(item.get("prescribed_sets")) or _num(planned_sets.get(eid))
        total = _used_total(item, bw)
        rows.append((fam, {
            "date": date_value,
            "exercise_id": eid,
            "session_id": sid or None,
            "total_kg": round_half(total) if total is not None else None,
            "sets_done": int(sets_done) if sets_done is not None else None,
            "sets_prescribed": int(sets_presc) if sets_presc is not None else None,
            "is_test": bool(session_is_test or eid.startswith("test_")),
            "evidence": "measured",
        }))
    if not rows:
        return
    counters = updated.setdefault("progression_counters", {})
    reg = counters.setdefault("stimulus_exposures", {})
    if not isinstance(reg, dict):
        reg = {}
        counters["stimulus_exposures"] = reg
    for fam, row in rows:
        lst = [r for r in (reg.get(fam) or []) if isinstance(r, dict)
               and not (str(r.get("date"))[:10] == row["date"] and r.get("exercise_id") == row["exercise_id"])]
        lst.append(row)
        reg[fam] = lst
    newest = max(str(r.get("date"))[:10] for lst in reg.values() if isinstance(lst, list) for r in lst if isinstance(r, dict))
    floor_d = (_parse(newest) - timedelta(days=REGISTRY_KEEP_D)).isoformat()
    for fam in list(reg):
        if not isinstance(reg[fam], list):
            continue
        reg[fam] = sorted(
            (r for r in reg[fam] if isinstance(r, dict) and str(r.get("date"))[:10] >= floor_d),
            key=lambda r: (str(r.get("date")), str(r.get("exercise_id") or "")),
        )


__all__ = [
    "ANCHORED_EXERCISES", "PULL_EXERCISES", "CHINUP_TO_PULLUP_RATIO", "PRILEPIN_BANDS",
    "RESERVE_S", "HANG_PHASE_CAP", "HANG_PHASE_FLOOR", "HANG_PHASE_PCT", "CUSTOM_INTENSITY",
    "rep_factor", "prilepin_cap", "phase_on", "official_for", "is_anchored_and_tested",
    "working_entry", "anchored_load", "anchored_suggested_fields", "anchor_summary",
    "effective_load_mode", "resolve_custom_exercises", "apply_anchored_feedback",
    "record_exposures", "fatigue_for", "pain_for", "hang_write_cap", "deload_source_phase",
]

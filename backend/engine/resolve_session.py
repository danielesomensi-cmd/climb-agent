import hashlib
import json
import logging
import math
import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from backend.engine.equipment_utils import expand_equipment

from backend.engine.cluster_utils import parse_date
from backend.engine.load_score import fatigue_map_from_catalog, load_score_from_ids
from backend.engine.progression_v1 import inject_targets

logger = logging.getLogger(__name__)

# B126: conditional resolver trace — set TRACE_RESOLVE=true on Railway to debug
TRACE_RESOLVE = os.environ.get("TRACE_RESOLVE", "false").lower() == "true"

# B159b: how many past weeks of completed sessions to scan for exercise recency
RECENCY_LOOKBACK_WEEKS = 3

# B227: ordinal mapping for intensity_max enforcement.
# Catalog uses 7 values; drift singletons (moderate=1, very_high=1) absorbed
# into medium/high respectively. Singleton normalization tracked in C231.
_INTENSITY_ORDER: Dict[str, int] = {
    "very_low": 0,
    "low": 1,
    "moderate": 2,
    "medium": 2,
    "high": 3,
    "very_high": 3,
    "max": 4,
}


# ---------------------------
# IO helpers
# ---------------------------
def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def ensure_exercise_list(ex_data: Any) -> List[Dict[str, Any]]:
    """
    Supports shapes:
      - [ {exercise}, ... ]
      - { "exercises": [ ... ] }
      - { "items": [ ... ] }
      - { "data": [ ... ] }
    """
    if isinstance(ex_data, list):
        return ex_data
    if isinstance(ex_data, dict):
        for key in ("exercises", "items", "data"):
            if key in ex_data and isinstance(ex_data[key], list):
                return ex_data[key]
    raise ValueError("Unsupported exercises.json structure.")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------------------------
# Normalization helpers
# ---------------------------
def norm_str(x: Any) -> str:
    return str(x).strip().lower()


# ---------------------------
# P0.5: Load parameterization (deterministic, explainable)
# ---------------------------
def _round_to_step(x: float, step: float = 0.5) -> float:
    return round(x / step) * step

def _apply_deload_sets(
    prescription: Dict[str, Any],
    *,
    user_state: Optional[Dict[str, Any]],
    target_date: Any,
) -> Dict[str, Any]:
    """A312: a catalog block may declare ``deload_sets`` in its
    ``prescription_overrides``. In a deload week (the macrocycle phase of
    ``target_date``, progression_v1's own reading) ``sets`` becomes that value
    and the catalog one moves to ``stored_sets``. The key itself never reaches
    the output, so a session without it — or outside a deload — is unchanged.

    A328 (D288 R3, "sets x 0.5"): a value strictly between 0 and 1 is a
    FACTOR on the picked exercise's own sets (rounded up, at least 1) — for a
    block that selects by filters (the technique drills: 1 to 6 sets), where
    one fixed number would raise a 1-set drill. An integer keeps its A312
    meaning.
    """
    if "deload_sets" not in prescription:
        return prescription
    out = dict(prescription)
    deload_sets = out.pop("deload_sets")
    if not user_state or not target_date:
        return out
    from backend.engine.progression_v1 import _get_current_phase_id

    if _get_current_phase_id(user_state, str(target_date)[:10]) != "deload":
        return out
    try:
        if isinstance(deload_sets, float) and 0 < deload_sets < 1:
            n = max(1, math.ceil(int(out.get("sets") or 1) * deload_sets - 1e-9))
        else:
            n = int(deload_sets)
    except (TypeError, ValueError):
        return out
    if n >= 1 and out.get("sets") != n:
        out["stored_sets"] = out.get("sets")
        out["sets"] = n
        out["deload_sets_applied"] = True
    return out

def _module_active(
    cond: Any,
    *,
    user_state: Optional[Dict[str, Any]],
    target_date: Any,
) -> bool:
    """A333: a catalog module (inline block or template reference) may declare
    ``active_when`` — the module exists only where every condition holds:

    - ``phases``: the macrocycle phase of ``target_date`` (progression_v1's own
      reading, the one A312 ``deload_sets`` uses) is in the list;
    - ``tested``: ``"finger"`` | ``"pulling"`` — the athlete has a tested
      official max on that axis (``retest_policy.is_tested``).

    Fail-closed: no state, no date, a malformed condition or an unknown key
    → the module is absent. A module without ``active_when`` never reaches
    this function, so every other session resolves exactly as before. An
    inactive module leaves nothing in the output (no skipped block), so a
    phase where it does not apply is bit for bit the pre-A333 resolution.
    """
    if not isinstance(cond, dict) or not user_state or not target_date:
        return False
    known = {"phases", "tested"}
    if set(cond) - known:
        logger.warning("resolve_session: active_when has unknown keys %s — module skipped",
                       sorted(set(cond) - known))
        return False
    day = str(target_date)[:10]
    phases = cond.get("phases")
    if phases is not None:
        from backend.engine.progression_v1 import _get_current_phase_id
        if not isinstance(phases, list) or _get_current_phase_id(user_state, day) not in phases:
            return False
    tested = cond.get("tested")
    if tested is not None:
        from backend.engine import retest_policy as _rp
        protocol = {"finger": _rp.PROTOCOL_HANG_7S, "pulling": _rp.PROTOCOL_PULLUP_2RM}.get(str(tested))
        if protocol is None:
            logger.warning("resolve_session: active_when.tested %r unknown — module skipped", tested)
            return False
        if not _rp.is_tested(user_state, protocol, day):
            return False
    return True


def _apply_load_override(
    prescription: Dict[str, Any],
    *,
    user_state: Optional[Dict[str, Any]],
    exercise_id: str,
    rounding_step: float = 0.5,
) -> Dict[str, Any]:
    if not user_state:
        return prescription
    if "load_kg" not in prescription:
        return prescription

    overrides = user_state.setdefault("overrides", {})
    per_exercise = overrides.setdefault("per_exercise", {})
    override = per_exercise.get(exercise_id)
    if not isinstance(override, dict):
        return prescription

    mode = override.get("mode")
    if mode not in {"absolute_load_kg", "delta_kg", "multiplier"}:
        return prescription

    value = override.get("value")
    if value is None:
        return prescription

    base_load = float(prescription["load_kg"])
    if mode == "absolute_load_kg":
        adjusted = float(value)
    elif mode == "delta_kg":
        adjusted = base_load + float(value)
    else:
        adjusted = base_load * float(value)

    updated = dict(prescription)
    updated["load_kg"] = _round_to_step(adjusted, rounding_step)

    expires = override.get("expires") or {}
    if expires.get("type") == "occurrences":
        try:
            remaining = int(expires.get("n", 0))
        except (TypeError, ValueError):
            remaining = 0
        remaining -= 1
        if remaining <= 0:
            per_exercise.pop(exercise_id, None)
        else:
            override["expires"] = {**expires, "n": remaining}

    return updated

def _pick_hangboard_baseline(user_state: Dict[str, Any], edge_mm: int, grip: str, hang_seconds: int) -> Optional[Dict[str, Any]]:
    baselines = ((user_state.get("baselines") or {}).get("hangboard") or [])
    for b in baselines:
        if int(b.get("edge_mm", -1)) == int(edge_mm) and str(b.get("grip","")).strip().lower() == str(grip).strip().lower() and int(b.get("hang_seconds",-1)) == int(hang_seconds):
            return b
    if baselines:
        logger.warning(
            "_pick_hangboard_baseline: no match for edge=%s grip=%s hang_seconds=%s — using baselines[0] as fallback",
            edge_mm, grip, hang_seconds,
        )
        return baselines[0]
    return None

def suggest_max_hang_load(user_state: Optional[Dict[str, Any]], prescription: Dict[str, Any], exercise_attrs: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    '''
    Given user_state baselines (max_total_load_kg) and prescription intensity,
    return suggested target_total_load_kg and added_weight_kg / assistance_kg.
    '''
    if not user_state:
        return None
    bw = user_state.get("bodyweight_kg")
    if bw is None:
        return None

    attrs = exercise_attrs or {}
    intensity = prescription.get("intensity_pct_of_total_load")
    if intensity is None:
        intensity = attrs.get("intensity_pct")
    if intensity is None:
        return None

    # Defaults (deterministic)
    edge_mm = 20
    grip = "half_crimp"
    hang_seconds = int(prescription.get("work_seconds") or prescription.get("hang_seconds") or prescription.get("hang_seconds_range", [7])[0] or 7)

    b = _pick_hangboard_baseline(user_state, edge_mm=edge_mm, grip=grip, hang_seconds=hang_seconds)
    if not b:
        # Fallback: derive baseline from assessment test data
        tests = (user_state.get("assessment") or {}).get("tests") or {}
        test_total = tests.get("max_hang_20mm_7s_total_kg") or tests.get("max_hang_20mm_5s_total_kg")
        if test_total is not None:
            b = {"max_total_load_kg": float(test_total), "edge_mm": edge_mm, "grip": grip, "hang_seconds": hang_seconds, "load_method": "added_weight", "baseline_id": "from_assessment_test", "protocol_version": f"max_hang_{hang_seconds}s.v1"}
        else:
            return None

    max_total = b.get("max_total_load_kg")
    if max_total is None:
        return None

    target_total = float(intensity) * float(max_total)
    added = target_total - float(bw)

    out = {
        "baseline_id": b.get("baseline_id"),
        "protocol_version": b.get("protocol_version", f"max_hang_{hang_seconds}s.v1"),
        "based_on": {"max_total_load_kg": float(max_total), "bodyweight_kg": float(bw)},
        "setup": {"edge_mm": int(b.get("edge_mm", edge_mm)), "grip": b.get("grip", grip), "load_method": b.get("load_method", "added_weight")},
        "intensity_pct_of_total_load": float(intensity),
        "target_total_load_kg": _round_to_step(target_total, 0.5),
        "added_weight_kg": 0.0,
        "assistance_kg": 0.0,
        "rationale": "target_total_load = intensity_pct * max_total_load; added = target_total - bodyweight; rounded to 0.5kg"
    }

    if added >= 0:
        out["added_weight_kg"] = _round_to_step(added, 0.5)
        out["assistance_kg"] = 0.0
    else:
        out["added_weight_kg"] = 0.0
        out["assistance_kg"] = _round_to_step(-added, 0.5)

    return out

def as_list(x: Any) -> List[Any]:
    if x is None:
        return []
    if isinstance(x, list):
        return x
    return [x]


def norm_list_str(x: Any) -> List[str]:
    return [norm_str(v) for v in as_list(x) if norm_str(v)]


def ex_patterns(ex: Dict[str, Any]) -> List[str]:
    if "pattern" in ex:
        return norm_list_str(ex.get("pattern"))
    return norm_list_str(ex.get("movement"))


def get_ex_id(ex: Dict[str, Any]) -> str:
    return ex.get("exercise_id") or ex.get("id") or "unknown_exercise"


def ex_roles(ex: Dict[str, Any]) -> List[str]:
    out = []
    out += norm_list_str(ex.get("role"))
    out += norm_list_str(ex.get("roles"))  # legacy support
    # dedup preservando ordine
    seen = set()
    res = []
    for x in out:
        if x not in seen:
            seen.add(x)
            res.append(x)
    return res


def ex_domains(ex: Dict[str, Any]) -> List[str]:
    return norm_list_str(ex.get("domain"))

def ex_location_allowed(ex: Dict[str, Any]) -> List[str]:
    return norm_list_str(ex.get("location_allowed"))

def ex_equipment_required(ex: Dict[str, Any]) -> List[str]:
    return norm_list_str(ex.get("equipment_required"))

def ex_equipment_required_any(ex: Dict[str, Any]) -> List[str]:
    return norm_list_str(ex.get("equipment_required_any"))

def _pin_equipment_ok(ex: Dict[str, Any], available_equipment: List[str]) -> bool:
    """B261: same hard equipment gate as pick_best_exercise_p0 Stage 2 —
    ``equipment_required`` must be a subset of available, and
    ``equipment_required_any`` (if present) must intersect available. Used to
    validate an explicit ``exercise_id`` pin before honoring it: a pin that
    needs equipment the user doesn't have must NOT bypass the filter."""
    avail = set(norm_list_str(available_equipment))
    req = set(ex_equipment_required(ex))
    if req and not req.issubset(avail):
        return False
    req_any = ex_equipment_required_any(ex)
    if req_any and set(req_any).isdisjoint(avail):
        return False
    return True

def _is_test_exercise(ex: Dict[str, Any]) -> bool:
    """B261: a measurement exercise (role contains ``test``). An incompatible
    test pin must be skipped, never substituted via P0 — substituting a
    different test would silently measure the wrong axis."""
    return "test" in [norm_str(r) for r in (ex.get("role") or [])]


# B414 (B381-FALLBACK): a pinned block may list ordered fallbacks after its pin
# and declare what happens when none of them has its equipment.
PIN_EXHAUSTED_VALUES = ("p0", "skip", "fail")


def _pin_exhausted_mode(spec: Dict[str, Any]) -> str:
    """B414: the declared outcome of a pin chain with no usable candidate.

    ``pin_exhausted`` (``p0`` | ``skip`` | ``fail``) wins; without it
    ``pin_strict: true`` (C274) is the alias of ``fail``; neither = ``p0``,
    the B261 behaviour. An unknown value reads as ``p0`` (the catalog lint
    rejects it)."""
    mode = norm_str(spec.get("pin_exhausted") or "")
    if mode in PIN_EXHAUSTED_VALUES:
        return mode
    return "fail" if spec.get("pin_strict") is True else "p0"


def _pin_candidate_ids(spec: Dict[str, Any]) -> List[str]:
    """B414: ``[exercise_id] + fallback_exercise_ids``, catalog order, no repeats."""
    out: List[str] = []
    seen: set = set()
    for raw in [spec.get("exercise_id")] + list(spec.get("fallback_exercise_ids") or []):
        if not raw:  # norm_str(None) is "none"
            continue
        eid = norm_str(raw)
        if eid and eid not in seen:
            seen.add(eid)
            out.append(eid)
    return out


def _resolve_pin_chain(
    spec: Dict[str, Any],
    exercises: List[Dict[str, Any]],
    available_equipment: List[str],
    *,
    block_id: str,
    session_id: Optional[str] = None,
) -> Tuple[Optional[str], Optional[Dict[str, Any]], Dict[str, Any]]:
    """B414 (B381-FALLBACK): one pin chain for the inline and the template branch.

    ``spec`` is where the block declares its pin: ``selection.primary`` of an
    inline block, the block itself in a template. Candidates are the pin then
    ``fallback_exercise_ids``, in catalog order; the first whose equipment is
    available wins (``_pin_equipment_ok`` — the gate checks equipment only, as
    a pin always has: no recency, no weekly seed, no rotation, no location, so
    "the same movement every time"). A candidate missing from the catalog is
    logged and skipped.

    Returns ``(outcome, exercise, trace)``:

    - ``(None, None, {})``: the block declares no pin — P0 as before;
    - ``("explicit_exercise_id", ex, trace)``: a candidate passed;
    - ``("pin_test_incompatible_skip", None, trace)``: the first pin is a test
      that cannot run — block skipped whatever the catalog says (B261: a
      measurement is never substituted);
    - ``("pin_strict_incompatible_failed", None, trace)``: ``fail`` (or
      ``pin_strict``, C274) — block failed;
    - ``("pin_exhausted_skip", None, trace)``: ``skip`` — block skipped;
    - ``("p0", None, extra)``: ``p0`` — the caller runs P0 with the block's
      own filters (never bypassed); ``extra`` is merged into the P0 trace.

    Pure: same catalog and equipment → same answer. Without
    ``fallback_exercise_ids`` / ``pin_exhausted`` the outcome and the trace are
    exactly the pre-B414 ones, so no existing output moves.
    """
    cand_ids = _pin_candidate_ids(spec)
    if not cand_ids:
        return None, None, {}
    has_chain = bool(spec.get("fallback_exercise_ids"))
    by_id = {norm_str(get_ex_id(e)): e for e in exercises}
    rejects: List[Dict[str, str]] = []
    first = by_id.get(cand_ids[0])
    for idx, eid in enumerate(cand_ids):
        ex = by_id.get(eid)
        if ex is None:
            logger.warning(
                "resolve_session: pinned exercise_id '%s' not found in catalog for block '%s' (session=%s) — skipped",
                eid, block_id, session_id,
            )
            rejects.append({"exercise_id": eid, "reason": "not_in_catalog"})
            continue
        if _pin_equipment_ok(ex, available_equipment):
            trace: Dict[str, Any] = {"counts": {}, "domain_filter_applied": None,
                                     "note": "explicit_exercise_id: bypassed P0 filters"}
            if has_chain:
                trace["pin_index"] = idx
                trace["pin_rejects"] = rejects
            return "explicit_exercise_id", ex, trace
        rejects.append({"exercise_id": eid, "reason": "equipment"})

    chain_extra: Dict[str, Any] = {"pin_rejects": rejects} if has_chain else {}
    if first is not None and _is_test_exercise(first):
        logger.warning(
            "resolve_session: pinned test exercise '%s' incompatible with available equipment for block '%s' — skipping block",
            cand_ids[0], block_id,
        )
        return "pin_test_incompatible_skip", None, {
            "counts": {}, "domain_filter_applied": None,
            "note": "pinned test exercise incompatible with equipment — block skipped (B261)",
            **chain_extra,
        }
    mode = _pin_exhausted_mode(spec)
    if mode == "fail":
        # C274: the pin IS the block (e.g. the 4x4 treadmill intervals of
        # treadmill_hiit_4x4). Without its equipment no substitute keeps the
        # session's meaning — P0 would land on an easy incline walk and call
        # it a HIIT session. Fail the block loudly: never a silent downgrade.
        logger.warning(
            "resolve_session: strict pin '%s' incompatible with available equipment for block '%s' — block failed",
            cand_ids[0], block_id,
        )
        return "pin_strict_incompatible_failed", None, {
            "counts": {}, "domain_filter_applied": None,
            "note": "strict pin incompatible with equipment — block failed (C274)",
            **chain_extra,
        }
    if mode == "skip":
        # B414 (B261-TEST-FALLBACK): e.g. the 2RM of a pulling test without
        # weights — the measurement is skipped, never replaced by another pull.
        logger.warning(
            "resolve_session: no pinned candidate of block '%s' has its equipment (session=%s) — block skipped",
            block_id, session_id,
        )
        return "pin_exhausted_skip", None, {
            "counts": {}, "domain_filter_applied": None,
            "note": "no pinned candidate has its equipment — block skipped (pin_exhausted: skip)",
            **chain_extra,
        }
    if first is not None:
        logger.info(
            "resolve_session: pinned exercise '%s' incompatible with available equipment for block '%s' — delegating to P0",
            cand_ids[0], block_id,
        )
    return "p0", None, chain_extra


def _pin_failed_message(explicit_ex_id: Any) -> str:
    """C274 / B414: message of a block failed by its pin chain (``fail``)."""
    return (f"Pinned exercise '{explicit_ex_id}' needs equipment that is not available; "
            "the block has no equivalent substitute (C274 pin_strict).")


def _pin_skipped_message(explicit_ex_id: Any) -> str:
    """B414: message of a block skipped by its pin chain (``skip``)."""
    return (f"Pinned exercise '{explicit_ex_id}' needs equipment that is not available; "
            "the block is skipped, never substituted (pin_exhausted: skip).")

# B263: device-anchored block prescriptions (hangboard / loading-pin) must not
# bleed their device-specific notes/fields onto a NON-device exercise that was
# substituted into the block (e.g. archer_pullup filling a finger_max_strength
# block at a no-hangboard gym → card showed "Prefer 20mm half crimp … Rest fully
# 2.5–4 min" on a pull-up). The exercise's modality is the reliable signal —
# `intensity_pct` is not (e.g. horst_7_53 is a hangboard exercise with no
# intensity_pct).
_FINGER_DOMAINS = {"finger_strength", "finger_max_strength", "finger_endurance"}
_FINGER_DEVICES = {"hangboard", "loading_pin"}
_DEVICE_PRESCRIPTION_FIELDS = (
    "hang_seconds", "hang_seconds_range",
    "intensity_pct_of_total_load", "intensity_pct_of_total_load_range",
)

def _is_device_modality_exercise(ex: Dict[str, Any]) -> bool:
    dom = set(norm_list_str(ex.get("domain")))
    eq = set(ex_equipment_required(ex)) | set(ex_equipment_required_any(ex))
    return bool(dom & _FINGER_DOMAINS) or bool(eq & _FINGER_DEVICES)

def _strip_device_prescription(
    merged: Dict[str, Any],
    block_prescription: Dict[str, Any],
    ex_defaults: Optional[Dict[str, Any]],
    selected_ex: Dict[str, Any],
) -> None:
    """B263: if the block carries device-specific prescription params but the
    selected exercise is not a finger/device exercise, drop those params and the
    block's device notes (fall back to the exercise's own notes). Mutates
    ``merged`` in place. No-op for device exercises (correct case) and for blocks
    with no device-specific params (generic blocks)."""
    if not isinstance(block_prescription, dict):
        return
    if not any(k in block_prescription for k in _DEVICE_PRESCRIPTION_FIELDS):
        return
    if _is_device_modality_exercise(selected_ex):
        return
    for k in _DEVICE_PRESCRIPTION_FIELDS:
        merged.pop(k, None)
    if "notes" in block_prescription:
        ex_notes = (ex_defaults or {}).get("notes") if isinstance(ex_defaults, dict) else None
        if ex_notes is not None:
            merged["notes"] = ex_notes
        else:
            merged.pop("notes", None)


# ---------------------------
# Limitation helpers (B38)
# ---------------------------
ZONE_TO_CONTRAINDICATION = {
    "elbow": "elbow_sensitive",
    "finger": "finger_sensitive",
    "shoulder": "shoulder_sensitive",
    "wrist": "wrist_sensitive",
}

SEVERITY_ORDER = {"monitor": 0, "active": 1, "severe": 2}

_SEVERITY_MIGRATION = {
    "mild": "monitor",
    "moderate": "active",
    "lieve": "monitor",
    "moderato": "active",
}


def normalize_limitations(user_state: Dict[str, Any]) -> Dict[str, str]:
    """Build limitation_map {zone: severity} from user_state.limitations.

    Handles current format ({active_flags, details}), new list-of-dicts format,
    and legacy list-of-strings format.  Always picks the highest severity when
    a zone appears more than once.
    """
    limitations = user_state.get("limitations")
    if not limitations:
        return {}

    result: Dict[str, str] = {}

    def _ingest(zone: str, raw_severity: str) -> None:
        severity = _SEVERITY_MIGRATION.get(norm_str(raw_severity), norm_str(raw_severity))
        if zone in ZONE_TO_CONTRAINDICATION and severity in SEVERITY_ORDER:
            if zone not in result or SEVERITY_ORDER[severity] > SEVERITY_ORDER.get(result[zone], -1):
                result[zone] = severity

    if isinstance(limitations, dict):
        details = limitations.get("details") or []
        if details:
            for d in details:
                _ingest(norm_str(d.get("area") or d.get("zone") or ""), d.get("severity") or "active")
            return result
        for flag in (limitations.get("active_flags") or []):
            for zone in ZONE_TO_CONTRAINDICATION:
                if norm_str(flag).startswith(zone):
                    result.setdefault(zone, "active")
        return result

    if isinstance(limitations, list):
        for item in limitations:
            if isinstance(item, str):
                for zone, contra in ZONE_TO_CONTRAINDICATION.items():
                    if item == contra or norm_str(item).startswith(zone):
                        result.setdefault(zone, "active")
            elif isinstance(item, dict):
                _ingest(norm_str(item.get("zone") or item.get("area") or ""), item.get("severity") or "active")
        return result

    return {}


def _check_exercise_limitation(
    exercise: Dict[str, Any],
    limitation_map: Dict[str, str],
) -> Optional[Dict[str, str]]:
    """Return worst limitation match {zone, severity} for exercise, or None."""
    if not limitation_map:
        return None
    ex_contras = set(norm_list_str(exercise.get("contraindications")))
    if not ex_contras:
        return None
    worst: Optional[Dict[str, str]] = None
    for zone, severity in limitation_map.items():
        contra = ZONE_TO_CONTRAINDICATION.get(zone)
        if contra and contra in ex_contras:
            if worst is None or SEVERITY_ORDER[severity] > SEVERITY_ORDER[worst["severity"]]:
                worst = {"zone": zone, "severity": severity}
    return worst


def _apply_limitation_to_instance(
    inst: Dict[str, Any],
    selected_ex: Dict[str, Any],
    limitation_map: Dict[str, str],
) -> None:
    """Tag instance with limitation info and apply load modifier if needed."""
    lim = _check_exercise_limitation(selected_ex, limitation_map)
    if not lim:
        return
    inst["limitation_warning"] = lim["severity"]
    inst["limitation_zone"] = lim["zone"]
    if lim["severity"] == "active":
        inst["limitation_load_modifier"] = 0.8
        presc = inst.get("prescription") or {}
        presc.setdefault("multiplier", 1.0)
        presc["multiplier"] = float(presc["multiplier"]) * 0.8


def _variety_seed_from_date(target_date: Any) -> Optional[str]:
    """B274: weekly variety seed — ISO Monday of target_date's week.

    Same week → same seed → stable re-resolution within the week; new week →
    new seed → the tie-break rotation changes. None (no date in context) →
    None → legacy alphabetical tie-break, so date-less callers are unchanged.
    """
    if target_date is None:
        return None
    try:
        monday = target_date - timedelta(days=target_date.weekday())
        return monday.isoformat()
    except (AttributeError, TypeError):
        return None


def _variety_key(ex_id: str, variety_seed: Optional[str]) -> str:
    """B274: deterministic tie-break key.

    Without a seed, ties break on the alphabetical exercise_id (legacy — biases
    against `tech_*` ids). With a seed, ties break on a stable md5 of
    (exercise_id, seed): deterministic for the same (state, week) input but
    free of the alphabetical bias, so the eligible pool rotates week by week.
    """
    if not variety_seed:
        return ex_id
    return hashlib.md5(f"{ex_id}|{variety_seed}".encode("utf-8")).hexdigest()


def pick_best_exercise_p0(
    *,
    exercises: List[Dict[str, Any]],
    location: str,
    available_equipment: List[str],
    role_req: Any,
    domain_req: Any,
    pattern_req: Any = None,
    required_equipment: Any = None,
    intensity_max: Optional[str] = None,
    exclude_ids: Optional[set] = None,
    recent_ex_ids: Optional[List[str]] = None,
    recent_recency_groups: Optional[set] = None,
    limitation_map: Optional[Dict[str, str]] = None,
    finger_device: Optional[str] = None,
    user_age: Optional[int] = None,
    experience_years: Optional[float] = None,
    variety_seed: Optional[str] = None,
    rotation: Optional[Dict[str, Any]] = None,
    session_local_ids: Optional[set] = None,
    active_only: bool = False,
    strict_test_exemption: bool = False,
    dedup_after_filters: bool = False,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """
    P0: hard filters only:
      - location_allowed includes location
      - equipment_required subset of available_equipment
      - equipment_required_any has at least one available item
      - required_equipment: block-level preference (soft — falls back if no match)
      - role matches (ANY)
      - intensity_max: HARD (zeroing) — exercises above ceiling excluded.
        Missing intensity_level → excluded (R3 strict policy).
      - domain matches only if it doesn't zero candidates (ANY)
      - pattern matches only if it doesn't zero candidates (ANY)
    Deterministic tie-break: md5(exercise_id | variety_seed) when a seed is
    provided (B274 — weekly rotation, no alphabetical bias); exercise_id
    ascending otherwise (legacy, date-less callers).

    A290 (tested athletes only — every new kwarg defaults to the pre-A290
    behaviour, so untested callers are bit-for-bit unchanged):
      - ``active_only``: Stage 0 drops ``active: false`` exercises.
      - ``strict_test_exemption``: the D35 gate exempts a test exercise only
        when the BLOCK asks for role ``test`` (max_hang_7s is role
        ['main','test'] and used to slip through to beginners as a main).
      - ``dedup_after_filters``: Stage 3b (history dedup) runs after Stage 6,
        on a pool already narrowed by intensity/domain/pattern/limitations, so
        a saturated history can no longer push the pick out of the target
        (no more 'dip' as a pull, 'glute_bridge' as core).
      - ``rotation``: a ``phase_anchor.plan_block`` plan. History is ignored
        (no 3b, no recency score); only ``session_local_ids`` are avoided; the
        pick follows the anchor list or the A/B alternation.
    """
    loc = norm_str(location)
    avail = set(norm_list_str(available_equipment))

    role_set = set(norm_list_str(role_req))
    dom_set = set(norm_list_str(domain_req))
    pat_set = set(norm_list_str(pattern_req))

    trace = {"counts": {}}

    # Stage 0
    base0 = exercises[:]
    trace["counts"]["start"] = len(base0)
    if active_only:
        base0 = [e for e in base0 if e.get("active") is not False]
        trace["counts"]["after_active"] = len(base0)

    # Stage 1: location_allowed
    base1 = [e for e in base0 if loc in set(ex_location_allowed(e))]
    trace["counts"]["after_location"] = len(base1)

    # Stage 2: equipment hard constraints
    base2 = []
    for e in base1:
        req = set(ex_equipment_required(e))
        if req and not req.issubset(avail):
            continue
        req_any = ex_equipment_required_any(e)
        if req_any and set(req_any).isdisjoint(avail):
            continue
        base2.append(e)
    trace["counts"]["after_equipment"] = len(base2)

    # Stage 2b: block-level equipment preference (soft — falls back if no match)
    req_eq_block = set(norm_list_str(required_equipment))
    if req_eq_block:
        base2b = [e for e in base2 if req_eq_block.issubset(set(ex_equipment_required(e)))]
        if base2b:
            base2 = base2b
    trace["counts"]["after_equipment_pref"] = len(base2)

    # Stage 2c: finger device preference (soft — prefers user's device among
    # finger-device exercises only).  Non-finger exercises (climbing, bodyweight,
    # campus, etc.) are left untouched.  B126: the old code replaced the ENTIRE
    # pool with only hangboard/lp exercises, killing all climbing candidates.
    _FINGER_DEVICE_EQ = {"hangboard", "loading_pin"}
    if finger_device and len(base2) > 1:
        preferred_eq = "loading_pin" if finger_device == "loading_pin" else "hangboard"

        finger_pool: List[Dict[str, Any]] = []
        other_pool: List[Dict[str, Any]] = []
        for e in base2:
            if set(ex_equipment_required(e)) & _FINGER_DEVICE_EQ:
                finger_pool.append(e)
            else:
                other_pool.append(e)

        # Among finger-device exercises, prefer the user's chosen device
        if finger_pool:
            preferred = [e for e in finger_pool if preferred_eq in set(ex_equipment_required(e))]
            if preferred:
                finger_pool = preferred

        base2 = other_pool + finger_pool
    trace["counts"]["after_finger_device"] = len(base2)

    # Stage 2d: age gate (D80) — block exercises with age_minimum > user_age
    if user_age is not None:
        base2 = [e for e in base2 if user_age >= (e.get("age_minimum") or 0)]
    trace["counts"]["after_age_gate"] = len(base2)

    # Stage 2e: D35 — hangboard experience gate
    # Block advanced hangboard training for users with < 2 years climbing experience.
    # Test exercises (role=["test"]) are NEVER blocked — tests are single measurements.
    _ADVANCED_HANGBOARD_IDS = {
        "max_hang_5s", "max_hang_7s", "max_hang_10s",
        "max_hang_ladder", "min_edge_hang", "one_arm_hang_assisted",
    }
    if experience_years is not None and experience_years < 2:
        if strict_test_exemption:
            # A290: the exemption is for a TEST block, not for an exercise
            # that merely also carries the test role.
            _block_is_test = "test" in role_set
            base2 = [
                e for e in base2
                if norm_str(e.get("id", "")) not in _ADVANCED_HANGBOARD_IDS
                or (_block_is_test and "test" in [norm_str(r) for r in (e.get("role") or [])])
            ]
        else:
            base2 = [
                e for e in base2
                if norm_str(e.get("id", "")) not in _ADVANCED_HANGBOARD_IDS
                or "test" in [norm_str(r) for r in (e.get("role") or [])]
            ]
    trace["counts"]["after_experience_gate"] = len(base2)

    # Stage 2f: generic experience_minimum_years gate (B159a/D43)
    # Block exercises whose experience_minimum_years > user's experience.
    if experience_years is not None:
        base2 = [e for e in base2 if experience_years >= (e.get("experience_minimum_years") or 0)]
    trace["counts"]["after_exp_min_gate"] = len(base2)

    # Stage 3: role (ANY match)
    base3 = base2
    if role_set:
        base3 = []
        for e in base2:
            if not set(ex_roles(e)).isdisjoint(role_set):
                base3.append(e)
    trace["counts"]["after_role"] = len(base3)

    if not base3:
        trace["domain_filter_applied"] = False
        trace["pattern_filter_applied"] = False
        return None, trace

    # Stage 3b: exclude already-used exercise IDs (soft constraint)
    # A290: skipped for rotation blocks (no history dependence) and moved after
    # Stage 6 when dedup_after_filters is set.
    if exclude_ids and rotation is None and not dedup_after_filters:
        base3_dedup = [e for e in base3 if norm_str(get_ex_id(e)) not in exclude_ids]
        if base3_dedup:  # only apply if alternatives exist
            base3 = base3_dedup
    trace["counts"]["after_dedup"] = len(base3)

    # Stage 3c (B227): intensity_max — HARD ceiling, zeroing.
    # Exercises above ceiling excluded. Missing intensity_level also excluded
    # (R3 strict policy: defense-in-depth for future catalog additions).
    trace["intensity_max_applied"] = False
    if intensity_max is not None:
        ceiling = _INTENSITY_ORDER.get(intensity_max)
        if ceiling is None:
            logger.warning(
                "pick_best_exercise_p0: unknown intensity_max=%r — skipping filter",
                intensity_max,
            )
        else:
            base3 = [
                e for e in base3
                if e.get("intensity_level") in _INTENSITY_ORDER
                and _INTENSITY_ORDER[e["intensity_level"]] <= ceiling
            ]
            trace["intensity_max_applied"] = True
            trace["counts"]["after_intensity_max"] = len(base3)
            if not base3:
                return None, trace

    # Stage 4: domain only if it doesn't zero
    trace["domain_filter_applied"] = False
    trace["counts"]["after_domain"] = len(base3)

    if dom_set:
        base4 = []
        for e in base3:
            if not set(ex_domains(e)).isdisjoint(dom_set):
                base4.append(e)

        if base4:
            trace["domain_filter_applied"] = True
            trace["counts"]["after_domain"] = len(base4)
            base3 = base4
        else:
            trace["domain_filter_applied"] = False
            trace["counts"]["after_domain"] = len(base3)

    # Stage 5: pattern only if it doesn't zero
    trace["pattern_filter_applied"] = False
    trace["counts"]["after_pattern"] = len(base3)

    if pat_set:
        base5 = []
        for e in base3:
            if not set(ex_patterns(e)).isdisjoint(pat_set):
                base5.append(e)

        if base5:
            trace["pattern_filter_applied"] = True
            trace["counts"]["after_pattern"] = len(base5)
            base3 = base5
        else:
            trace["pattern_filter_applied"] = False
            trace["counts"]["after_pattern"] = len(base3)

    # Stage 6: limitation filtering (after domain/pattern so we filter the right pool)
    if limitation_map:
        severe_contras = {ZONE_TO_CONTRAINDICATION[z] for z, s in limitation_map.items()
                          if s == "severe" and z in ZONE_TO_CONTRAINDICATION}
        if severe_contras:
            base3 = [e for e in base3 if not set(norm_list_str(e.get("contraindications"))) & severe_contras]
        trace["counts"]["after_limitation_severe"] = len(base3)

        active_contras = {ZONE_TO_CONTRAINDICATION[z] for z, s in limitation_map.items()
                          if s == "active" and z in ZONE_TO_CONTRAINDICATION}
        if active_contras:
            base3_no_contra = [e for e in base3 if not set(norm_list_str(e.get("contraindications"))) & active_contras]
            if base3_no_contra:
                base3 = base3_no_contra
        trace["counts"]["after_limitation_active"] = len(base3)

    if not base3:
        return None, trace

    # A290: rotation blocks (phase_anchor / ab) pick from the filtered pool
    # without any history dependence.
    if rotation is not None:
        from backend.engine.phase_anchor import select_from_pool

        selected, info = select_from_pool(
            base3, rotation,
            get_id=lambda e: norm_str(get_ex_id(e)),
            session_local_ids={norm_str(x) for x in (session_local_ids or set())},
        )
        trace["rotation"] = {**(rotation.get("trace") or {}), **info,
                             "selected": norm_str(get_ex_id(selected)) if selected else None}
        return selected, trace

    # A290: Stage 3b after the target filters (tested athletes, free blocks).
    if exclude_ids and dedup_after_filters:
        base3_dedup = [e for e in base3 if norm_str(get_ex_id(e)) not in exclude_ids]
        if base3_dedup:
            base3 = base3_dedup
        trace["counts"]["after_dedup_late"] = len(base3)

    # Deterministic pick: score_exercise for recency-aware tie-breaking,
    # then _variety_key for the final deterministic tie-break (B274)
    if recent_ex_ids or recent_recency_groups:
        prefs_empty: Dict[str, Any] = {}
        _rrg = recent_recency_groups or set()
        base3.sort(key=lambda e: (
            -score_exercise(e, prefs_empty, recent_ex_ids or [], _rrg),
            _variety_key(norm_str(get_ex_id(e)), variety_seed),
        ))
    else:
        base3.sort(key=lambda e: _variety_key(norm_str(get_ex_id(e)), variety_seed))

    selected = base3[0] if base3 else None

    # B126: conditional trace logging for production debugging
    if TRACE_RESOLVE:
        sel_id = norm_str(get_ex_id(selected)) if selected else "NONE"
        top5 = [norm_str(get_ex_id(e)) for e in base3[:5]]
        logger.warning(
            "P0_TRACE | loc=%s avail=%s | role=%s dom=%s pat=%s finger_dev=%s "
            "| counts=%s dom_applied=%s pat_applied=%s "
            "| top5=%s selected=%s",
            loc, sorted(avail), sorted(role_set), sorted(dom_set),
            sorted(pat_set), finger_device,
            trace.get("counts"), trace.get("domain_filter_applied"),
            trace.get("pattern_filter_applied"), top5, sel_id,
        )

    return selected, trace




def get_ex_tags(ex: Dict[str, Any]) -> List[str]:
    # tags are simple strings; stress_tags may be dict or list
    tags = norm_list_str(ex.get("tags"))

    st = ex.get("stress_tags")
    if isinstance(st, dict):
        # allow { "fingers": "high", "cns": "low" } etc; convert to tokens
        for k, v in st.items():
            k2 = norm_str(k)
            v2 = norm_str(v)
            if v2 and v2 != "none":
                tags.append(f"stress:{k2}:{v2}")
    elif isinstance(st, list):
        tags += norm_list_str(st)

    return list(dict.fromkeys(tags))


def get_ex_equipment(ex: Dict[str, Any]) -> List[str]:
    # equipment as list of strings (e.g., ["hangboard", "campus_board"])
    return norm_list_str(ex.get("equipment"))


# ---------------------------
# Context (location/equipment/history)
# ---------------------------
def load_user_state(repo_root: str) -> Optional[Dict[str, Any]]:
    p = os.path.join(repo_root, "backend/data/user_state.json")
    if os.path.exists(p):
        return load_json(p)
    return None


def get_location_equipment(user_state: Optional[Dict[str, Any]], session: Dict[str, Any]) -> Tuple[str, List[str]]:
    """
    Determines where the session happens and what equipment is available there.

    Priority (B206 — single source of truth: runtime state, then planner metadata):
    1) user_state["context"]["location"] — injected by API routers from ss.location
    2) session["context"]["location"] (or "place") — legacy template hint (catalog cleanup removed most)
    3) _SESSION_META[session_id]["location"] — viable locations from planner (use if unique)
    4) user_state["defaults"]["location"]
    5) fallback: "home"

    Equipment comes from user_state["equipment"]["home"] or matching gym.
    """
    location: Optional[str] = None

    user_ctx = user_state.get("context") if isinstance(user_state, dict) else None
    if isinstance(user_ctx, dict):
        location = norm_str(user_ctx.get("location")) or None

    if not location and isinstance(session.get("context"), dict):
        location = norm_str(session["context"].get("location") or session["context"].get("place")) or None

    if not location:
        session_id = norm_str(session.get("id"))
        if session_id:
            # Late import to avoid circular dep at module load
            from backend.engine.planner_v2 import _SESSION_META
            meta = _SESSION_META.get(session_id)
            if meta:
                viable = tuple(meta.get("location") or ())
                if len(viable) == 1:
                    location = viable[0]

    if not location and user_state:
        location = norm_str((user_state.get("defaults") or {}).get("location")) or None

    location = location or "home"

    equipment: List[str] = []
    if user_state:
        eq = user_state.get("equipment") or {}
        if location == "home":
            equipment = norm_list_str(eq.get("home"))
        elif location == "gym":
            # gym_id drives gym equipment (NOT location)
            gym_id = None
            if isinstance(session.get("context"), dict):
                gym_id = session["context"].get("gym_id")
            if user_state and not gym_id:
                gym_id = (user_state.get("context") or {}).get("gym_id")
            gym_id = norm_str(gym_id) if gym_id else None

            gyms = eq.get("gyms") or []
            for g in gyms:
                if gym_id and norm_str(g.get("gym_id")) == gym_id:
                    equipment = norm_list_str(g.get("equipment"))
                    break

            # Fallback: if no gym matched (no gym_id or id not found), use
            # the first gym sorted by priority — mirrors planner._select_gym_id.
            if not equipment and gyms:
                sorted_gyms = sorted(
                    gyms,
                    key=lambda g: (g.get("priority", 999), g.get("gym_id", "")),
                )
                if gym_id:
                    logger.warning(
                        "get_location_equipment: gym_id %r not found in user gyms (%d total) — falling back to %r",
                        gym_id, len(gyms), sorted_gyms[0].get("gym_id"),
                    )
                equipment = norm_list_str(sorted_gyms[0].get("equipment"))


    # B159: expand boulder surfaces + weight subtypes
    equipment = expand_equipment(equipment)

    # Always-available "virtual equipment"
    if "floor" not in equipment:
        equipment.append("floor")

    return location, equipment


def load_recent_exercise_ids(
    user_id: Optional[str] = None,
    user_state: Optional[Dict[str, Any]] = None,
    reference_date: Optional[str] = None,
    *,
    exclude_test_instances: bool = False,
    include_custom: bool = False,
    cap: Optional[int] = 100,
) -> List[str]:
    """Extract exercise_ids from completed sessions in recent week_plans.

    B159b: reads from user_state["week_plans"] (already persisted in Supabase)
    instead of the unused session_logs table.  Scans the last
    RECENCY_LOOKBACK_WEEKS weeks of plans, collecting exercise_ids from
    sessions with status="done".

    Falls back to session_logs storage if no week_plans data is available
    (backward compat).

    A221: with past weeks moved to the cold store, the recency window
    (hot ∪ archive) is reconstructed on demand. Because every archived key is
    strictly older than every hot key (boundary = hot_floor), the most-recent
    RECENCY_LOOKBACK_WEEKS keys live in hot whenever hot holds that many — so
    the archive is consulted only when hot has fewer weeks, keeping the common
    path query-free while preserving byte-identical determinism.

    B267: the recency window must look BACKWARD from the current week. The hot
    store also holds PRE-GENERATED FUTURE weeks (all status != done), and the
    old code took the N newest keys by date — so the window saturated with
    future weeks and recency came back empty, silently killing exercise variety
    (every block fell to the alphabetical tie-break). We now drop weeks strictly
    after the current week (key > current_week_monday) BEFORE selecting the
    top-N AND before deciding whether to consult the archive — so the
    "< N hot weeks → read archive" decision counts PAST weeks only.
    ``reference_date`` (ISO, default today) defines the current week.

    A290 opt-in kwargs (defaults = pre-A290 behaviour; the resolver passes them
    only for tested athletes):
    - ``exclude_test_instances``: in a test session (``tags.test`` or a
      ``test_*`` id) only warm-up / cool-down instances enter the VARIETY list
      — a max-hang test must not push the max-hang family out of the next
      training session. Generic rule on ``source.template_id``, no template
      list. (Fatigue is a separate, dated view: ``phase_anchor``.)
    - ``include_custom``: done custom / generated sessions count too (their
      logged entries, F0 ``stimulus.counted_entries`` rule).
    - ``cap``: ``None`` keeps the whole window (the 100-id cap could cut the
      oldest week of a full three-week window).

    B430 (D291-12), with ``include_custom`` only: a done catalog session with
    logged rows (``actual_exercises``) counts the rows done, not every
    prescribed instance (``_done_instances``) — a skipped warm-up or prehab
    no longer pushes that exercise out of the next free pick. Without logged
    rows (marked done without feedback) the prescription still counts. The
    default path (untested athletes, body-part picker, A221 migration check)
    reads the prescription as before, bit for bit.
    """
    recent: List[str] = []

    # B267: current week's Monday — the upper bound of the recency window.
    from datetime import date as _date, timedelta as _td
    _ref: Optional[_date] = None
    if reference_date:
        try:
            _ref = _date.fromisoformat(str(reference_date)[:10])
        except ValueError:
            _ref = None
    if _ref is None:
        _ref = _date.today()
    current_week_monday = (_ref - _td(days=_ref.weekday())).isoformat()

    # Primary source: week_plans in user_state (hot) + cold store (archive)
    if user_state:
        week_plans = user_state.get("week_plans") or {}
        # B267: drop pre-generated FUTURE weeks BEFORE windowing, so the window
        # holds the most-recent PAST/current weeks (not future placeholders).
        past_keys = sorted(
            (k for k in week_plans.keys() if k <= current_week_monday),
            reverse=True,
        )
        # most-recent-first list of (key, plan); hot past keys are all newer than
        # any archived key, so fill from hot first, then top up from archive.
        selected = [(k, week_plans[k]) for k in past_keys[:RECENCY_LOOKBACK_WEEKS]]
        # B267: the "< N → consult archive" decision now counts PAST weeks only.
        if len(selected) < RECENCY_LOOKBACK_WEEKS and user_id:
            from backend.engine import storage
            arch_keys = sorted(
                (k for k in storage.list_archived_keys(user_id) if k <= current_week_monday),
                reverse=True,
            )
            for k in arch_keys[: RECENCY_LOOKBACK_WEEKS - len(selected)]:
                plan = storage.read_archived_week(user_id, k)
                if plan is not None:
                    selected.append((k, plan))
        for wk_key, plan in reversed(selected):  # oldest first → most recent last
            for week_block in plan.get("weeks") or []:
                for day_entry in week_block.get("days") or []:
                    for sess in day_entry.get("sessions") or []:
                        if sess.get("status") != "done":
                            continue
                        resolved = sess.get("resolved") or {}
                        rs = resolved.get("resolved_session") or {}
                        instances = rs.get("exercise_instances") or []
                        _player = bool(sess.get("is_custom")) or str(
                            sess.get("session_id") or "").startswith(("custom_", "generated_"))
                        if include_custom and not instances and _player:
                            from backend.engine.stimulus import counted_entries
                            instances, _origin = counted_entries(sess)
                        elif include_custom and not _player and sess.get("actual_exercises"):
                            # B430 (D291-12): a done catalog session with logged
                            # rows counts only the rows done, not the prescription.
                            instances = _done_instances(sess, instances)
                        is_test_sess = exclude_test_instances and (
                            str(sess.get("session_id") or "").startswith("test_")
                            or bool((sess.get("tags") or {}).get("test"))
                        )
                        for inst in instances:
                            if is_test_sess and not _is_warmup_or_cooldown_instance(inst):
                                continue
                            ex_id = inst.get("exercise_id")
                            if ex_id:
                                recent.append(norm_str(ex_id))

    # Fallback: legacy session_logs (kept for backward compat)
    if not recent:
        from backend.engine import storage
        entries = storage.read_recent_session_log_lines(user_id, max_lines=200)
        for obj in entries:
            eis = (obj.get("exercise_instances")
                   or obj.get("resolved_session", {}).get("exercise_instances")
                   or [])
            for e in eis:
                ex_id = e.get("exercise_id")
                if ex_id:
                    recent.append(norm_str(ex_id))

    if cap is None:
        return recent
    return recent[-cap:]


def _done_instances(sess: Dict[str, Any], instances: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """B430 (D291-12): the prescribed instances of a done catalog session that
    were really done, in the prescription's order.

    "Done" is ``stimulus.counted_entries`` (the B414 ``row_done`` rule: a
    skipped label, a ``completed: false`` row short of the dose or an explicit
    0 sets is not done; a catalog row closed with Done without the set timer
    is). Each done row takes one prescribed instance with its id (one to one,
    so a block prescribed twice and done once counts once) — the instance
    keeps its ``source``, which the test-session warm-up filter reads. Done
    rows with no instance left (a swapped exercise) follow, in logged order.
    When the session carries no logged row the instances are returned as
    they are. Pure and deterministic."""
    from backend.engine.stimulus import counted_entries

    done, origin = counted_entries(sess)
    if origin != "actual":
        return instances
    left: Dict[str, int] = {}
    for row in done:
        eid = norm_str(row.get("exercise_id") or "")
        if eid:
            left[eid] = left.get(eid, 0) + 1
    kept: List[Dict[str, Any]] = []
    for inst in instances:
        eid = norm_str(inst.get("exercise_id") or "")
        if left.get(eid, 0) > 0:
            left[eid] -= 1
            kept.append(inst)
    for row in done:
        eid = norm_str(row.get("exercise_id") or "")
        if left.get(eid, 0) > 0:
            left[eid] -= 1
            kept.append(row)
    return kept


def _is_warmup_or_cooldown_instance(inst: Dict[str, Any]) -> bool:
    """A290: an instance picked by a warm-up / cool-down template."""
    tid = norm_str(((inst.get("source") or {}).get("template_id")) or "")
    return tid == "general_warmup" or tid.startswith("warmup_") or tid.startswith("cooldown_")


# ---------------------------
# Filtering + Scoring
# ---------------------------
def exercise_matches_filters(ex: Dict[str, Any], filters: Dict[str, Any]) -> bool:
    """
    Supported filters (MVP):
      - category: exact match
      - required_tags_any / required_tags_all / exclude_tags_any
      - required_equipment_any / required_equipment_all
    """
    ex_cat = norm_str(ex.get("category"))
    ex_tags = set(get_ex_tags(ex))
    ex_eq = set(get_ex_equipment(ex))

    # category
    if filters.get("category") is not None:
        if ex_cat != norm_str(filters.get("category")):
            return False

    # tags
    req_any = set(norm_list_str(filters.get("required_tags_any")))
    req_all = set(norm_list_str(filters.get("required_tags_all")))
    excl_any = set(norm_list_str(filters.get("exclude_tags_any")))

    if req_any and not (ex_tags & req_any):
        return False
    if req_all and not req_all.issubset(ex_tags):
        return False
    if excl_any and (ex_tags & excl_any):
        return False

    # equipment filters (optional)
    req_eq_any = set(norm_list_str(filters.get("required_equipment_any")))
    req_eq_all = set(norm_list_str(filters.get("required_equipment_all")))

    if req_eq_any and not (ex_eq & req_eq_any):
        return False
    if req_eq_all and not req_eq_all.issubset(ex_eq):
        return False

    return True


def compatible_with_location(ex: Dict[str, Any], available_equipment: List[str]) -> bool:
    """
    Hard constraint:
    - if exercise has equipment requirements, all must be present (conservative rule).
    If you want looser behavior later, switch to 'any' logic per exercise type.
    """
    req = get_ex_equipment(ex)
    if not req:
        return True
    avail = set(norm_list_str(available_equipment))
    return set(req).issubset(avail)


def score_exercise(
    ex: Dict[str, Any],
    prefs: Dict[str, Any],
    recent_ex_ids: List[str],
    recent_recency_groups: Optional[set] = None,
) -> float:
    """
    Simple scoring:
    + prefer edge_mm == preferred_edge
    + prefer grip == preferred_grip
    - penalize if used very recently (exercise_id level)
    - penalize if same recency_group was used recently (B159b)
    """
    s = 0.0
    ex_id = norm_str(get_ex_id(ex))

    # recent penalty — exercise_id level (coherence)
    # If it appears in the last K selections, penalize more
    if ex_id in recent_ex_ids[-5:]:
        s -= 30.0
    elif ex_id in recent_ex_ids[-15:]:
        s -= 15.0
    elif ex_id in recent_ex_ids:
        s -= 5.0

    # B159b: recency_group penalty — penalizes exercises from same family
    if recent_recency_groups:
        rg = norm_str(ex.get("recency_group") or "")
        if rg and rg in recent_recency_groups:
            s -= 15.0

    # preference matching (strong preference but not mandatory)
    pref_edge = prefs.get("preferred_edge_mm")
    pref_grip = norm_str(prefs.get("preferred_grip"))

    # We only score if the exercise declares these attributes
    ex_attrs = ex.get("attributes") or {}
    ex_edge = ex_attrs.get("edge_mm")
    ex_grip = norm_str(ex_attrs.get("grip"))

    if pref_edge is not None and ex_edge is not None:
        if int(ex_edge) == int(pref_edge):
            s += 10.0

    if pref_grip and ex_grip:
        if ex_grip == pref_grip:
            s += 5.0

    return s


# ---------------------------
# Inline block resolution
# ---------------------------
def _resolve_inline_block(
    *,
    mod: Dict[str, Any],
    exercises: List[Dict[str, Any]],
    location: str,
    available_equipment: List[str],
    prefs: Dict[str, Any],
    recent_ex_ids: List[str],
    recent_recency_groups: Optional[set] = None,
    user_state: Optional[Dict[str, Any]],
    target_date: Any,
    blocks_out: List[Dict[str, Any]],
    exercise_instances: List[Dict[str, Any]],
    instance_counter: int,
    limitation_map: Optional[Dict[str, str]] = None,
    user_age: Optional[int] = None,
    experience_years: Optional[float] = None,
    session_id: Optional[str] = None,
    rot_ctx: Any = None,
    session_local_ids: Optional[List[str]] = None,
    bw_ctx: Optional[Dict[str, Any]] = None,
) -> int:
    """Resolve an inline block (module with block_id + selection, no template_id).

    Uses selection.primary.filters to find a matching exercise via P0 hard filters.
    Supported filter keys: role, domain, pattern (all non-zeroing ANY-match).

    Returns the updated instance_counter.
    """
    block_id = mod["block_id"]
    block_uid = f"inline.{block_id}"
    module_role = mod.get("module_role") or "main"

    selection = mod.get("selection") or {}
    primary = selection.get("primary") or {}
    filters = primary.get("filters") or {}

    role_req = filters.get("role")
    domain_req = filters.get("domain")
    pattern_req = filters.get("pattern")
    equipment_req = filters.get("equipment")
    intensity_max_req = filters.get("intensity_max")  # B227

    _finger_dev = ((user_state or {}).get("preferences") or {}).get("finger_training_device")

    # B174: explicit exercise_id in selection.primary bypasses P0 filters entirely.
    # B414 (B381-FALLBACK): the pin is a chain (`fallback_exercise_ids`) with a
    # declared outcome when exhausted (`pin_exhausted`, `pin_strict` = fail),
    # resolved by the same helper as the template branch.
    explicit_ex_id = primary.get("exercise_id")
    selected_ex = None
    chosen_by: str = "p0_inline_block"
    trace: Dict[str, Any] = {}

    run_p0 = True
    _pin_outcome, _pin_ex, _pin_trace = _resolve_pin_chain(
        primary, exercises, available_equipment, block_id=block_id, session_id=session_id,
    )
    _pin_p0_extra: Dict[str, Any] = {}
    if _pin_outcome == "p0":
        # B261: incompatible non-test pin — P0 with the block's own filters.
        _pin_p0_extra = _pin_trace
    elif _pin_outcome is not None:
        selected_ex = _pin_ex
        chosen_by = _pin_outcome
        trace = _pin_trace
        run_p0 = False

    # A290: rotation plan from the module's TOP-LEVEL keys (never selection).
    from backend.engine.phase_anchor import plan_block as _plan_block
    rot_plan = _plan_block(rot_ctx, mod, session_id=str(session_id or ""), block_id=block_id)
    _tested = rot_ctx is not None
    if session_local_ids is None:
        session_local_ids = []
    if rot_plan and rot_plan.get("domain_req"):
        domain_req = rot_plan["domain_req"]
    if rot_plan and rot_plan.get("pattern_req"):
        pattern_req = rot_plan["pattern_req"]

    if selected_ex is None and run_p0:
        if TRACE_RESOLVE:
            logger.warning(
                "INLINE_BLOCK_TRACE | block=%s role=%s dom=%s pat=%s equip=%s imax=%s "
                "| location=%s avail_eq=%s finger_dev=%s exclude_count=%d",
                block_id, role_req, domain_req, pattern_req, equipment_req,
                intensity_max_req, location, sorted(available_equipment),
                _finger_dev, len(recent_ex_ids),
            )

        # B227: 3-tier cascade when intensity_max is declared.
        # Tier 1 = full constraints + ceiling.
        # Tier 2 = drop domain/pattern, keep ceiling.
        # Tier 3 = bump ceiling low → medium (one step), still wide pool.
        # No tier 3 for medium/high (already wide). Skip = return None.
        def _try_pick(imax: Optional[str], drop_domain: bool = False, drop_pattern: bool = False):
            return pick_best_exercise_p0(
                exercises=exercises,
                location=location,
                available_equipment=available_equipment,
                role_req=role_req,
                domain_req=None if drop_domain else domain_req,
                pattern_req=None if drop_pattern else pattern_req,
                required_equipment=equipment_req,
                intensity_max=imax,
                exclude_ids=set(recent_ex_ids),
                recent_ex_ids=recent_ex_ids,
                recent_recency_groups=recent_recency_groups,
                limitation_map=limitation_map,
                finger_device=_finger_dev,
                user_age=user_age,
                experience_years=experience_years,
                variety_seed=_variety_seed_from_date(target_date),
                rotation=rot_plan,
                session_local_ids=set(session_local_ids),
                active_only=_tested,
                strict_test_exemption=_tested,
                dedup_after_filters=_tested,
            )

        cascade_tier: Any = 1
        if intensity_max_req is None:
            selected_ex, trace = _try_pick(None)
        else:
            selected_ex, trace = _try_pick(intensity_max_req)
            if selected_ex is None:
                selected_ex, trace = _try_pick(intensity_max_req, drop_domain=True, drop_pattern=True)
                if selected_ex is not None:
                    cascade_tier = 2
                elif intensity_max_req == "low":
                    selected_ex, trace = _try_pick("medium", drop_domain=True, drop_pattern=True)
                    if selected_ex is not None:
                        cascade_tier = 3

        if intensity_max_req is not None:
            tier_label: Any = cascade_tier if selected_ex is not None else "skip"
            trace["cascade_tier"] = tier_label
            log_extra = {
                "session_id": session_id or "unknown",
                "block_id": block_id,
                "cascade_tier": tier_label,
                "intensity_max": intensity_max_req,
                "pool_size": (trace.get("counts") or {}).get("after_intensity_max", 0),
            }
            if selected_ex is None:
                logger.warning("resolver.cascade_skip", extra=log_extra)
            elif cascade_tier in (2, 3):
                logger.info("resolver.cascade", extra=log_extra)

        chosen_by = "p0_inline_block"
        if _pin_p0_extra:  # B414: the chain's rejected candidates, for the trace
            trace = {**(trace or {}), **_pin_p0_extra}

    # A298: bodyweight ladder stage (tested athletes; None → unchanged).
    _bw_plan = _bw_lvl = None
    if bw_ctx and selected_ex is not None and chosen_by == "p0_inline_block":
        selected_ex, _bw_plan, _bw_lvl = _bw_ladder_stage(
            bw_ctx, selected_ex, exercises,
            location=location, available_equipment=available_equipment,
            role_req=role_req, domain_req=domain_req, pattern_req=pattern_req,
            intensity_max=intensity_max_req, limitation_map=limitation_map,
            finger_device=_finger_dev, user_age=user_age, experience_years=experience_years,
        )

    # B413 (D4): a pinned floor-core block of a lunch that declares
    # `ladder_pin` follows the athlete's own ladder (tested athletes only; no
    # entry in any of its families → the catalog pin, bit for bit). Inline
    # blocks only, never a strict (C274) or a test (B261) pin.
    _pin_ex_id = None
    _pin_catalog_rx: Optional[Dict[str, Any]] = None
    _ladder_pin = mod.get("ladder_pin")
    if (bw_ctx and isinstance(_ladder_pin, dict) and selected_ex is not None
            and chosen_by == "explicit_exercise_id" and _pin_exhausted_mode(primary) != "fail"
            and not _is_test_exercise(selected_ex)):
        _picked = _bw_ladder_pin_stage(
            bw_ctx, _ladder_pin, selected_ex, exercises,
            location=location, available_equipment=available_equipment,
            role_req=role_req, domain_req=domain_req, pattern_req=pattern_req,
            intensity_max=intensity_max_req, limitation_map=limitation_map,
            finger_device=_finger_dev, user_age=user_age, experience_years=experience_years,
        )
        if _picked is not None:
            _pin_ex_id = norm_str(get_ex_id(selected_ex))
            selected_ex, _bw_plan, _bw_lvl = _picked
            chosen_by = "ladder_pin"

    selected_list: List[Dict[str, Any]] = []
    if selected_ex:
        instance_counter += 1
        instance_id = f"{block_id}_{instance_counter:02d}"
        ex_id = get_ex_id(selected_ex)

        prescription = mod.get("prescription") or {}
        primary_overrides = primary.get("prescription_overrides") or {}
        ex_defaults = selected_ex.get("defaults") or selected_ex.get("prescription_defaults") or {}
        merged: Dict[str, Any] = {}
        if isinstance(ex_defaults, dict):
            merged.update(ex_defaults)
        # A290: a max-hang step-down drops the block's max-intensity dose.
        _drop_block_rx = bool(rot_plan and rot_plan.get("drop_block_prescription"))
        if isinstance(prescription, dict) and not _drop_block_rx:
            merged.update(prescription)
        # B263: don't bleed device-specific prescription onto a non-device substitute
        _strip_device_prescription(merged, prescription, ex_defaults, selected_ex)
        # B174: selection.primary.prescription_overrides take highest priority
        if isinstance(primary_overrides, dict) and not _drop_block_rx:
            merged.update(primary_overrides)
        # A290: phase-specific dose of a phase anchor (e.g. PE max hangs, 3 sets)
        if rot_plan and chosen_by == "p0_inline_block" and rot_plan.get("prescription_overrides"):
            merged.update(rot_plan["prescription_overrides"])
        # A312: a deload week drops the set the catalog declares (`deload_sets`).
        # A313: a row the ladder takes over gets the ladder's own deload dose
        # (stage_prescription below), so only the key is dropped there.
        if _bw_plan is None:
            merged = _apply_deload_sets(merged, user_state=user_state, target_date=target_date)
        else:
            if _pin_ex_id is not None:
                # B413 (D4): the catalog dose of the pin (deload applied) —
                # the floor of a seeded level on the same exercise.
                _pin_catalog_rx = _apply_deload_sets(dict(merged), user_state=user_state,
                                                     target_date=target_date)
            merged.pop("deload_sets", None)

        merged = _apply_load_override(
            merged,
            user_state=user_state,
            exercise_id=ex_id,
        )
        _bw_audit = None
        if _bw_plan is not None:
            from backend.engine import bw_progression as _bwp
            _bw_audit = _bwp.stage_prescription(bw_ctx, _bw_plan, _bw_lvl, merged)
            if _pin_ex_id is not None:
                _ladder_pin_finish(merged, _bw_audit, _bw_plan, selected_ex,
                                   pin_ex_id=_pin_ex_id, catalog_rx=_pin_catalog_rx or {})

        ex_attrs = selected_ex.get("attributes") or {}
        inst = {
            "instance_id": instance_id,
            "exercise_id": ex_id,
            "name": selected_ex.get("name", ""),
            "category": selected_ex.get("category", ""),
            "video_url": selected_ex.get("video_url") or None,
            "cues": selected_ex.get("cues") or [],
            "variant": {},
            "prescription": merged,
            "attributes": ex_attrs,
            "equipment_required": list(selected_ex.get("equipment_required") or []),
            "load_model": selected_ex.get("load_model"),
            "unilateral": bool(selected_ex.get("unilateral")),
            "alt_sides": bool(selected_ex.get("alt_sides")),
            "block_uid": block_uid,
            "source": {
                "picked_by": f"resolver_v0.2/{chosen_by}",
                "template_id": None,
                "block_id": block_id,
            },
        }
        # A316: heart-rate band (% of HRmax) — passed through as data, the bpm
        # are computed at display time from body.hr_max_bpm.
        if selected_ex.get("hr_target"):
            inst["hr_target"] = dict(selected_ex["hr_target"])
        # C276: a catalog block may ask to sit right after the warm-up
        # (`"order": "after_warmup"` — the falls of route_projecting_gym /
        # lead_tryhard_gym) or, B417, at the end of the work (`"order": "last"`
        # — the handstand pair of arms_shoulders_handstand_lunch). Carried on
        # the instance only when declared, so no other session's output
        # changes; exercise_ordering applies it.
        if mod.get("order") in ("after_warmup", "last"):
            inst["source"]["order"] = mod["order"]
        if ex_attrs.get("intensity_pct") is not None:
            sug = suggest_max_hang_load(user_state, merged, exercise_attrs=ex_attrs)
            if sug:
                inst["suggested"] = sug
        _apply_limitation_to_instance(inst, selected_ex, limitation_map or {})
        _bw_apply_instance(bw_ctx, inst, _bw_audit)
        exercise_instances.append(inst)
        recent_ex_ids.append(norm_str(ex_id))
        session_local_ids.append(norm_str(ex_id))

        selected_list.append({
            "exercise_id": ex_id,
            "variant": {},
            "prescription": merged,
        })

    status = "selected" if selected_list else "skipped"
    message = None if selected_list else "No candidates after hard filters (P0 inline)."
    if chosen_by == "pin_strict_incompatible_failed":
        status = "failed"
        message = _pin_failed_message(explicit_ex_id)
    elif chosen_by == "pin_exhausted_skip":
        message = _pin_skipped_message(explicit_ex_id)

    blocks_out.append({
        "block_uid": block_uid,
        "block_id": block_id,
        "type": module_role,
        "template_id": None,
        "status": status,
        "message": message,
        "p0_trace": trace,
        "filter_trace": {"p_stage": "P0", **(trace or {"counts": {}, "domain_filter_applied": None})},
        "selected_exercises": selected_list,
    })

    return instance_counter


# ---------------------------------------------------------------------------
# A298: bodyweight ladder stage (tested athletes only)
# ---------------------------------------------------------------------------

def _bw_candidate_ok(
    cand: Dict[str, Any],
    *,
    location: str,
    available_equipment: List[str],
    role_req: Any,
    domain_req: Any,
    pattern_req: Any,
    intensity_max: Optional[str],
    limitation_map: Optional[Dict[str, str]],
    finger_device: Optional[str],
    user_age: Optional[int],
    experience_years: Optional[float],
    phase: Optional[str],
) -> bool:
    """A298: does a ladder level pass EVERY filter of the block it would
    replace the engine pick in? The single-candidate P0 call covers location,
    equipment, age, experience, role, intensity_max and severe
    contraindications; domain / pattern / active contraindications are soft in
    P0 (non-zeroing), so they are checked here as hard filters, plus
    phase_affinity. A level carrying the library-only role ``ladder`` counts as
    the block's role: the ladder stage only reaches it by a swap inside the
    family of an exercise the block already picked."""
    if cand.get("active") is False:
        return False
    roles = set(ex_roles(cand))
    patched = dict(cand)
    if "ladder" in roles:
        patched["role"] = sorted(roles | set(norm_list_str(role_req)))
    picked, _trace = pick_best_exercise_p0(
        exercises=[patched], location=location, available_equipment=available_equipment,
        role_req=role_req, domain_req=domain_req, pattern_req=pattern_req,
        intensity_max=intensity_max, limitation_map=limitation_map, finger_device=finger_device,
        user_age=user_age, experience_years=experience_years, active_only=True,
        strict_test_exemption=True,
    )
    if picked is None:
        return False
    dom = set(norm_list_str(domain_req))
    if dom and set(ex_domains(cand)).isdisjoint(dom):
        return False
    pat = set(norm_list_str(pattern_req))
    if pat and set(ex_patterns(cand)).isdisjoint(pat):
        return False
    if limitation_map:
        contras = {ZONE_TO_CONTRAINDICATION[z] for z, sev in limitation_map.items()
                   if sev in ("active", "severe") and z in ZONE_TO_CONTRAINDICATION}
        if contras & set(norm_list_str(cand.get("contraindications"))):
            return False
    aff = norm_list_str(cand.get("phase_affinity"))
    if phase and aff and norm_str(phase) not in aff:
        return False
    return True


def _bw_ladder_stage(
    bw_ctx: Optional[Dict[str, Any]],
    selected_ex: Optional[Dict[str, Any]],
    exercises: List[Dict[str, Any]],
    **filters: Any,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[int]]:
    """A298: (exercise, ladder plan, level) after the ladder stage.

    The engine pick is replaced only by a level of the SAME family that passes
    every block filter: the athlete's level first (capped by the lower-back
    rule), then downwards. The original pick, when it is one of those levels,
    always passes. No candidate → the original pick, no ladder dose. One
    family per session: a second block on the same family keeps its own pick
    (A290 A/B variety)."""
    from backend.engine import bw_progression as _bwp

    if not bw_ctx or not selected_ex:
        return selected_ex, None, None
    plan = _bwp.swap_plan(bw_ctx, norm_str(get_ex_id(selected_ex)))
    if not plan:
        return selected_ex, None, None
    by_id = {norm_str(get_ex_id(e)): e for e in exercises}
    orig = norm_str(get_ex_id(selected_ex))
    for lvl, cand_id in zip(plan["order"], plan["candidates"]):
        if cand_id == orig:
            return selected_ex, plan, lvl
        cand = by_id.get(cand_id)
        if cand is None:
            continue
        if _bw_candidate_ok(cand, phase=bw_ctx.get("phase"), **filters):
            return cand, plan, lvl
    return selected_ex, None, None


def _bw_ladder_pin_stage(
    bw_ctx: Dict[str, Any],
    ladder_pin: Dict[str, Any],
    pinned_ex: Dict[str, Any],
    exercises: List[Dict[str, Any]],
    **filters: Any,
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any], int]]:
    """B413 (D4): (exercise, ladder plan, level) of a ``ladder_pin`` block, or
    None (the catalog pin stays, no ladder dose).

    The families of ``ladder_pin.families`` are tried in order, then the
    pinned exercise's own family. In each one: the athlete's level (capped by
    R12) shifted by ``ladder_pin.level_offset`` (≤ 0, floor L0), then
    downwards; never a hanging or heavy-pull level (``bw_progression.pin_plan``).
    A level must pass every block filter (``_bw_candidate_ok``); only the level
    the pin asks for is exempt from the exercise's phase affinity, and the
    pinned exercise itself always passes. A family with no entry, or already
    used by another block of the session, is skipped (one family per
    session)."""
    from backend.engine import bw_ladders as _bl
    from backend.engine import bw_progression as _bwp

    pinned = norm_str(get_ex_id(pinned_ex))
    families = [str(f) for f in as_list(ladder_pin.get("families")) if f]
    own = _bl.family_of(pinned, bw_ctx.get("date"))
    if own and own[0] not in families:
        families.append(own[0])
    try:
        offset = int(ladder_pin.get("level_offset") or 0)
    except (TypeError, ValueError):
        offset = 0
    by_id = {norm_str(get_ex_id(e)): e for e in exercises}
    for family in families:
        plan = _bwp.pin_plan(bw_ctx, family, level_offset=offset)
        if not plan:
            continue
        for lvl, cand_id in zip(plan["order"], plan["candidates"]):
            if cand_id == pinned:
                return pinned_ex, plan, lvl
            cand = by_id.get(cand_id)
            if cand is None:
                continue
            phase = None if lvl == plan["pin_level"] else bw_ctx.get("phase")
            if _bw_candidate_ok(cand, phase=phase, **filters):
                return cand, plan, lvl
    return None


def _ladder_pin_finish(merged: Dict[str, Any], audit: Dict[str, Any], plan: Dict[str, Any],
                       selected_ex: Dict[str, Any], *, pin_ex_id: str,
                       catalog_rx: Dict[str, Any]) -> None:
    """B413 (D4): the two rules of a ``ladder_pin`` row after the ladder dose.

    1. Pin floor — a SEEDED level (history / test) on the pinned exercise
       itself never prescribes less than the catalog dose (sets and
       reps-or-seconds, deload applied). A level moved by feedback or set by
       hand (``MANUAL_SOURCES``) is the athlete's and wins.
    2. Notes — a row the ladder moved (another exercise, or another dose)
       carries the chosen exercise's own notes, never the catalog dose text
       ("3 x 30 s hollow hold…"). The catalog row keeps its notes.

    A row the pin asks one level below the athlete's (``level_offset`` < 0)
    is deliberate: no "switch" proposal on it."""
    from backend.engine import bw_progression as _bwp

    ex_id = norm_str(get_ex_id(selected_ex))
    key = "work_seconds" if merged.get("work_seconds") is not None else "reps"
    same_ex = ex_id == pin_ex_id

    def _n(v: Any) -> Optional[int]:
        try:
            return int(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    cat_sets, cat_val = _n(catalog_rx.get("sets")), _n(catalog_rx.get(key))
    if (same_ex and plan["entry"].get("source") not in _bwp.MANUAL_SOURCES
            and cat_sets is not None and cat_val is not None):
        sets = max(_n(merged.get("sets")) or 0, cat_sets)
        val = max(_n(merged.get(key)) or 0, cat_val)
        if (sets, val) != (_n(merged.get("sets")), _n(merged.get(key))):
            merged["sets"], merged[key] = sets, val
            dose = audit["dose"]
            dose["sets"], dose[key] = sets, val
            dose["summary"] = _bwp.dose_summary({
                "sets": sets, "target": val, "axis": "seconds" if key == "work_seconds" else "reps",
                "tempo_ecc_s": dose.get("tempo_ecc_s"), "added_kg": dose.get("added_kg")})
            dose["pin_floor"] = True
            audit["ladder"]["dose"] = dose["summary"]
    if not same_ex or (_n(merged.get("sets")), _n(merged.get(key))) != (cat_sets, cat_val):
        own_notes = (selected_ex.get("defaults") or selected_ex.get("prescription_defaults") or {}).get("notes")
        if isinstance(own_notes, str) and own_notes.strip():
            merged["notes"] = own_notes
        else:
            merged.pop("notes", None)
    info = audit["ladder"]
    if plan.get("level_offset") and int(info["level_idx"]) == int(plan["pin_level"]):
        info["level_offset"] = int(plan["level_offset"])
        if (info.get("proposal") or {}).get("kind") == "switch":
            info["proposal"] = None


def _bw_apply_instance(bw_ctx: Optional[Dict[str, Any]], inst: Dict[str, Any],
                       audit: Optional[Dict[str, Any]]) -> None:
    """A298: audit copy of the ladder dose in ``suggested.bw_ladder`` and the
    bodyweight / technique measure the player may ask for."""
    if not bw_ctx:
        return
    from backend.engine import bw_progression as _bwp

    if audit is not None:
        sug = inst.setdefault("suggested", {})
        sug["bw_ladder"] = {"ladder": audit["ladder"], "dose": audit["dose"]}
        if audit.get("measure"):
            sug["measure"] = audit["measure"]
        return
    kind = _bwp.technique_measure_kind(norm_str(inst.get("exercise_id")), bw_ctx.get("feet_drills"))
    if kind:
        inst.setdefault("suggested", {})["measure"] = kind


def _inject_prehab_for_limitations(
    *,
    exercise_instances: List[Dict[str, Any]],
    blocks_out: List[Dict[str, Any]],
    limitation_map: Dict[str, str],
    exercises: List[Dict[str, Any]],
    location: str,
    available_equipment: List[str],
    instance_counter: int,
) -> int:
    """Auto-inject one prehab exercise per limitation zone if not already present."""
    prehab_zones = sorted(z for z in limitation_map if z in ZONE_TO_CONTRAINDICATION)
    if not prehab_zones:
        return instance_counter

    # Which prehab domains already appear in the session?
    existing_prehab = set()
    for inst in exercise_instances:
        eid = inst.get("exercise_id", "")
        for ex in exercises:
            if get_ex_id(ex) == eid:
                for d in norm_list_str(ex.get("domain")):
                    if d.startswith("prehab_"):
                        existing_prehab.add(d)
                break

    loc = norm_str(location)
    avail = set(norm_list_str(available_equipment))

    for zone in prehab_zones:
        prehab_domain = f"prehab_{zone}"
        if prehab_domain in existing_prehab:
            continue

        # B305/C-EQUIPMENT: honor equipment_required_any (OR) like the main P0
        # filter — before this, elbow_eccentric_curl (any=[weight, band]) could
        # be injected at a location with neither.
        candidates = [
            e for e in exercises
            if prehab_domain in norm_list_str(e.get("domain"))
            and (not ex_location_allowed(e) or loc in set(ex_location_allowed(e)))
            and set(ex_equipment_required(e)).issubset(avail)
            and (not ex_equipment_required_any(e) or set(ex_equipment_required_any(e)) & avail)
        ]
        if not candidates:
            continue

        candidates.sort(key=lambda e: norm_str(get_ex_id(e)))
        prehab_ex = candidates[0]

        instance_counter += 1
        ex_id = get_ex_id(prehab_ex)
        ex_defaults = prehab_ex.get("defaults") or prehab_ex.get("prescription_defaults") or {}
        merged = dict(ex_defaults) if isinstance(ex_defaults, dict) else {}

        inst = {
            "instance_id": f"prehab_{zone}_{instance_counter:02d}",
            "exercise_id": ex_id,
            "name": prehab_ex.get("name", ""),
            "category": prehab_ex.get("category", ""),
            "video_url": prehab_ex.get("video_url") or None,
            "cues": prehab_ex.get("cues") or [],
            "variant": {},
            "prescription": merged,
            "attributes": prehab_ex.get("attributes") or {},
            "load_model": prehab_ex.get("load_model"),
            "unilateral": bool(prehab_ex.get("unilateral")),
            "alt_sides": bool(prehab_ex.get("alt_sides")),
            "block_uid": f"prehab_injection.{zone}",
            "source": {
                "picked_by": "resolver_v0.2/prehab_injection",
                "template_id": None,
                "block_id": f"prehab_{zone}",
            },
            "limitation_prehab_for": zone,
        }
        exercise_instances.append(inst)

        blocks_out.append({
            "block_uid": f"prehab_injection.{zone}",
            "block_id": f"prehab_{zone}",
            "type": "prehab",
            "template_id": None,
            "status": "selected",
            "message": f"Auto-injected prehab for {zone} limitation ({limitation_map[zone]})",
            "p0_trace": {"counts": {}},
            "filter_trace": {"p_stage": "prehab_injection"},
            "selected_exercises": [{"exercise_id": ex_id, "variant": {}, "prescription": merged}],
        })

    return instance_counter


# ---------------------------
# Resolve session (B + fallback)
# ---------------------------

# B206: hook for renaming legacy session IDs without changing caller paths.
# Key = incoming session_id (filename stem), value = target session_id.
# Empty for now — extension point for future catalog consolidation briefs.
LEGACY_SESSION_ALIASES: Dict[str, str] = {}


def resolve_session(
    repo_root: str,
    session_path: str,
    templates_dir: str,
    exercises_path: str,
    out_path: str,
    *,
    user_state_override: Optional[Dict[str, Any]] = None,
    write_output: bool = True,
    user_id: Optional[str] = None,
    phase: Optional[str] = None,
    equipment_override: Optional[List[str]] = None,
    extra_recent_ex_ids: Optional[List[str]] = None,
    week_plan: Optional[Dict[str, Any]] = None,
    archived_weeks: Any = None,
) -> Dict[str, Any]:
    """Resolve a catalog session into concrete exercise instances.

    A290: ``week_plan`` (optional) is the plan the session belongs to — the
    structural truth for the A/B occurrence index and the heavy-slot rank when
    it is not yet (or not identically) in ``user_state["week_plans"]``. Only
    read for tested athletes (``phase_anchor.build_rotation_context``).

    B413 (D1): ``archived_weeks`` (optional) are the A221 cold-store weeks of
    the ladder history window, passed to the bodyweight ladder stage only
    (``bw_progression.build_resolve_context``). None = the hot weeks only.
    """
    # --- Input validation ---
    if not session_path:
        raise ValueError("resolve_session: session_path must be a non-empty string")

    # B206: resolve legacy session aliases
    session_id = os.path.splitext(os.path.basename(session_path))[0]
    if session_id in LEGACY_SESSION_ALIASES:
        target = LEGACY_SESSION_ALIASES[session_id]
        session_path = os.path.join(os.path.dirname(session_path), f"{target}.json")

    full_session_path = os.path.join(repo_root, session_path)
    if not os.path.isfile(full_session_path):
        raise ValueError(f"resolve_session: session file not found: {full_session_path}")
    if phase is not None:
        from backend.engine.macrocycle_v1 import PHASE_ORDER
        if phase not in PHASE_ORDER:
            raise ValueError(f"resolve_session: invalid phase '{phase}', must be one of {PHASE_ORDER}")

    user_state = user_state_override if user_state_override is not None else load_user_state(repo_root)
    limitation_map = normalize_limitations(user_state) if user_state else {}

    # D80: extract user age for age gate filtering
    _body = user_state.get("body") or {} if user_state else {}
    user_age: Optional[int] = _body.get("age")
    if user_age is None and user_state:
        # Fallback: check profile.age in assessment body
        _assess_body = (user_state.get("assessment") or {}).get("body") or {}
        user_age = _assess_body.get("age")

    # D35: extract experience years for hangboard gate
    _experience = ((user_state.get("assessment") or {}).get("experience") or {}) if user_state else {}
    experience_years: Optional[float] = _experience.get("climbing_years")

    session = load_json(os.path.join(repo_root, session_path))
    session_ctx = session.get("context") if isinstance(session.get("context"), dict) else {}
    user_ctx = user_state.get("context") if isinstance(user_state.get("context"), dict) else {}
    gym_id = session_ctx.get("gym_id") or user_ctx.get("gym_id")
    target_date = parse_date(
        session_ctx.get("target_date")
        or session_ctx.get("date")
        or user_ctx.get("target_date")
        or user_ctx.get("date")
    )

    exercises_raw = load_json(os.path.join(repo_root, exercises_path))
    exercises = ensure_exercise_list(exercises_raw)

    # context: location/equipment
    location, available_equipment = get_location_equipment(user_state, session)
    # A210: caller can force an equipment override (e.g. "Boulder only" toggle
    # re-resolves the same session without gym_routes). Override replaces the
    # user's equipment list but preserves the resolved location.
    if equipment_override is not None:
        available_equipment = list(equipment_override)
    # Remove implicit/obvious equipment
    available_equipment = [e for e in available_equipment if norm_str(e) != "floor"]

    # B159: unified equipment expansion (boulder surfaces + weight subtypes)
    available_equipment = expand_equipment(available_equipment)

    # Equipment aliases (v1): loading_pin → hangboard.
    # When finger_training_device == "loading_pin", do NOT alias — use native lp_* exercises.
    finger_device = ((user_state.get("preferences") or {}).get("finger_training_device")) if user_state else None
    if finger_device != "loading_pin":
        EQUIPMENT_ALIASES = {"loading_pin": "hangboard"}
        for alias, canonical in EQUIPMENT_ALIASES.items():
            if alias in available_equipment and canonical not in available_equipment:
                available_equipment.append(canonical)

    # Equipment implications (v2): every gym has a pullup bar.
    if location == "gym" and "pullup_bar" not in available_equipment:
        available_equipment.append("pullup_bar")


    # A290: rotation context — None (pre-A290 behaviour, bit for bit) unless
    # the athlete has a tested baseline on the finger or the pulling axis.
    from backend.engine.phase_anchor import build_rotation_context, heavy_slot_session_ids, plan_block
    rot_ctx = None
    if user_state:
        try:
            rot_ctx = build_rotation_context(
                user_state, target_date, phase,
                week_plan=week_plan,
                heavy_slot_sessions=heavy_slot_session_ids(
                    os.path.dirname(os.path.abspath(full_session_path)),
                    os.path.abspath(os.path.join(repo_root, templates_dir)),
                ),
            )
        except Exception:  # never let the rotation layer break a resolution
            logger.warning("resolve_session: rotation context failed — free selection", exc_info=True)
            rot_ctx = None
    _tested = rot_ctx is not None
    session_local_ids: List[str] = []
    # A298: bodyweight ladder context — None (bit for bit) unless tested.
    bw_ctx = None
    if user_state and target_date:
        from backend.engine import bw_progression as _bwp
        try:
            bw_ctx = _bwp.build_resolve_context(user_state, target_date, phase, session=session,
                                                archived_weeks=archived_weeks)
        except Exception:  # never let the ladder layer break a resolution
            logger.warning("resolve_session: bw ladder context failed — catalog doses", exc_info=True)
            bw_ctx = None

    # recent history (B159b: reads from week_plans in user_state)
    if _tested:
        recent_ex_ids = load_recent_exercise_ids(
            user_id, user_state=user_state,
            exclude_test_instances=True, include_custom=True, cap=None,
        )
    else:
        recent_ex_ids = load_recent_exercise_ids(user_id, user_state=user_state)

    # B268: exercises from EARLIER days' sessions already planned this week count
    # toward recency (same weight as completed history, appended as most-recent),
    # so a session repeated on a LATER day varies instead of resolving
    # identically. The week/replanner auto-resolve loops accumulate these
    # per-day and pass them in; same-day siblings are intentionally excluded
    # (the caller appends a day's exercises only after that day is resolved).
    if extra_recent_ex_ids:
        recent_ex_ids = recent_ex_ids + [norm_str(x) for x in extra_recent_ex_ids if x]

    # B159b: build recency_group set from recent exercise_ids
    _ex_by_id = {norm_str(get_ex_id(e)): e for e in exercises}
    recent_recency_groups: set = set()
    for _rid in recent_ex_ids:
        _rex = _ex_by_id.get(_rid)
        if _rex:
            _rg = norm_str(_rex.get("recency_group") or "")
            if _rg:
                recent_recency_groups.add(_rg)

    # preferences (baseline 20mm strong preference, overridable)
    prefs = {
        "preferred_edge_mm": 20,
        "preferred_grip": "half_crimp",
    }
    if user_state:
        # allow override from user_state if you want later
        pass

    # identity
    session_id = session.get("session_id") or session.get("id") or os.path.splitext(os.path.basename(session_path))[0]
    session_name = session.get("name") or ""
    session_version = session.get("version") or session.get("session_version") or "v1"

    modules = session.get("modules") or session.get("templates") or session.get("components") or []
    if not isinstance(modules, list):
        raise ValueError("Session must contain a list field: modules/templates/components")

    resolved_modules: List[Dict[str, Any]] = []
    blocks_out: List[Dict[str, Any]] = []
    exercise_instances: List[Dict[str, Any]] = []

    instance_counter = 0

    # D172-21: catalog/templates/v1/*.json define requires_environment.equipment_any_of
    # but this field is never read by the resolution engine. Either implement it
    # (gate template inclusion on equipment availability) or remove from templates.
    # Deferred: evaluate after Supabase migration when equipment context is richer.
    for mod in modules:
        if isinstance(mod, str):
            template_id = mod
            template_version = "v1"
        elif isinstance(mod, dict):
            template_id = mod.get("template_id")
            template_version = mod.get("version") or mod.get("template_version") or "v1"
        else:
            continue

        # A333: a module that does not apply on this date (phase, tested axis)
        # is absent — see _module_active.
        if isinstance(mod, dict) and "active_when" in mod and not _module_active(
            mod.get("active_when"), user_state=user_state, target_date=target_date,
        ):
            continue

        # Inline block: has block_id + selection but no template_id
        if not template_id and isinstance(mod, dict) and mod.get("block_id") and mod.get("selection"):
            instance_counter = _resolve_inline_block(
                mod=mod,
                exercises=exercises,
                location=location,
                available_equipment=available_equipment,
                prefs=prefs,
                recent_ex_ids=recent_ex_ids,
                recent_recency_groups=recent_recency_groups,
                user_state=user_state,
                target_date=target_date,
                blocks_out=blocks_out,
                exercise_instances=exercise_instances,
                instance_counter=instance_counter,
                limitation_map=limitation_map,
                user_age=user_age,
                experience_years=experience_years,
                session_id=session_id,
                rot_ctx=rot_ctx,
                session_local_ids=session_local_ids,
                bw_ctx=bw_ctx,
            )
            continue

        if not template_id:
            logger.warning(
                "resolve_session: module in session has no template_id and no inline block, skipping: %r",
                mod,
            )
            continue

        template_file = os.path.join(repo_root, templates_dir, template_version, f"{template_id}.json")
        if not os.path.exists(template_file):
            alt = os.path.join(repo_root, templates_dir, f"{template_id}.json")
            if os.path.exists(alt):
                template_file = alt
            else:
                raise FileNotFoundError(f"Template not found: {template_file}")

        template = load_json(template_file)
        resolved_modules.append({"template_id": template_id, "version": template_version})

        blocks = template.get("blocks") or template.get("components") or template.get("steps") or []
        if not isinstance(blocks, list):
            continue

        for b in blocks:
            block_id = b.get("block_id") or b.get("id") or f"{template_id}_block_{len(blocks_out)+1}"
            block_uid = f"{template_id}.{block_id}"
            block_type = b.get("type") or b.get("category") or "main"
            mode = norm_str(b.get("mode") or "")



            trace = {"counts": {}, "domain_filter_applied": None}

            # If block is instruction-only, do NOT select exercises
            if mode == "instruction_only":
                instructions = {k: b[k] for k in ("duration_min_range", "options", "focus", "notes", "prescription") if k in b}
                blocks_out.append({
                    "block_uid": block_uid,
                    "block_id": block_id,
                    "type": block_type,
                    "template_id": template_id,
                    "status": "selected",
                    "message": "Instruction-only block (no exercise selection).",
                    "instructions": instructions,
                    "p0_trace": trace,
                    "filter_trace": {"p_stage": "P0", **trace, "note": "instruction_only: no selection performed"},
                    "selected_exercises": []
                })
                continue




            explicit_ex_id = b.get("exercise_id")
            selection = b.get("selection") or {}

            selected_ex = None
            selected_list: List[Dict[str, Any]] = []
            chosen_by = None
            # A290: rotation plan from the block's top-level keys
            rot_plan = plan_block(rot_ctx, b, session_id=str(session_id or ""), block_id=str(block_id))

            # B414 (B381-FALLBACK): the same pin chain as the inline branch —
            # the block itself carries `exercise_id`, `fallback_exercise_ids`,
            # `pin_exhausted` (and `pin_strict`, now honoured here too).
            _pin_outcome, _pin_ex, _pin_trace = _resolve_pin_chain(
                b, exercises, available_equipment, block_id=str(block_id), session_id=session_id,
            )
            _pin_p0_extra = _pin_trace if _pin_outcome == "p0" else {}

            if _pin_outcome not in (None, "p0"):
                selected_ex = _pin_ex
                chosen_by = _pin_outcome
                trace = _pin_trace

            else:
                # B261: no pin / pin missing in catalog / incompatible non-test pin
                # → P0 with the block's role/domain/pattern so the equipment filter
                # applies (an incompatible pin must NOT bypass the filter).
                # P0: hard-filter only selection based on v1 schema (role/domain/pattern)
                role_req = b.get("role")   # P0 requires explicit block.role; block.type is NOT a selector input
                domain_req = b.get("domain")
                pattern_req = b.get("pattern")  # D158: template blocks can filter by pattern
                # A290: a max-hang step-down selects in its own domain/pattern.
                if rot_plan and rot_plan.get("domain_req"):
                    domain_req = rot_plan["domain_req"]
                if rot_plan and rot_plan.get("pattern_req"):
                    pattern_req = rot_plan["pattern_req"]

                trace = {}
                if role_req is None:
                    logger.warning(
                        "resolve_session: block missing 'role' in template — block will be skipped (session=%s)",
                        session_id,
                    )
                    selected_ex = None
                    chosen_by = "p0_missing_role"
                    trace = {"counts": {}, "domain_filter_applied": None, "error": "Missing block.role (P0 requires role for selection)."}
                else:
                    selected_ex, trace = pick_best_exercise_p0(
                        exercises=exercises,
                        location=location,
                        available_equipment=available_equipment,
                        role_req=role_req,
                        domain_req=domain_req,
                        pattern_req=pattern_req,
                        exclude_ids=set(recent_ex_ids),
                        recent_ex_ids=recent_ex_ids,
                        recent_recency_groups=recent_recency_groups,
                        limitation_map=limitation_map,
                        finger_device=finger_device,
                        user_age=user_age,
                        experience_years=experience_years,
                        variety_seed=_variety_seed_from_date(target_date),
                        rotation=rot_plan,
                        session_local_ids=set(session_local_ids),
                        active_only=_tested,
                        strict_test_exemption=_tested,
                        dedup_after_filters=_tested,
                    )
                    chosen_by = "p0_hard_filters"
                    if _pin_p0_extra:  # B414: the chain's rejected candidates
                        trace = {**(trace or {}), **_pin_p0_extra}

            # A298: bodyweight ladder stage (tested athletes; None → unchanged).
            _bw_plan = _bw_lvl = None
            if bw_ctx and selected_ex is not None and chosen_by == "p0_hard_filters":
                selected_ex, _bw_plan, _bw_lvl = _bw_ladder_stage(
                    bw_ctx, selected_ex, exercises,
                    location=location, available_equipment=available_equipment,
                    role_req=role_req, domain_req=domain_req, pattern_req=pattern_req,
                    intensity_max=None, limitation_map=limitation_map,
                    finger_device=finger_device, user_age=user_age, experience_years=experience_years,
                )

            if selected_ex:
                instance_counter += 1
                instance_id = f"{block_id}_{instance_counter:02d}"
                ex_id = get_ex_id(selected_ex)

                variant = b.get("variant") or {}
                prescription = b.get("prescription") or b.get("params") or {}

                ex_defaults = selected_ex.get("defaults") or selected_ex.get("prescription_defaults") or {}
                merged: Dict[str, Any] = {}
                if isinstance(ex_defaults, dict):
                    merged.update(ex_defaults)
                # A290: a max-hang step-down drops the block's max-intensity dose.
                if isinstance(prescription, dict) and not (rot_plan and rot_plan.get("drop_block_prescription")):
                    merged.update(prescription)
                # B263: don't bleed device-specific prescription onto a non-device substitute
                _strip_device_prescription(merged, prescription, ex_defaults, selected_ex)
                # A290: phase-specific dose of a phase anchor (e.g. PE max hangs, 3 sets)
                if rot_plan and chosen_by == "p0_hard_filters" and rot_plan.get("prescription_overrides"):
                    merged.update(rot_plan["prescription_overrides"])

                merged = _apply_load_override(
                    merged,
                    user_state=user_state,
                    exercise_id=ex_id,
                )
                _bw_audit = None
                if _bw_plan is not None:
                    from backend.engine import bw_progression as _bwp
                    _bw_audit = _bwp.stage_prescription(bw_ctx, _bw_plan, _bw_lvl, merged)

                ex_attrs = selected_ex.get("attributes") or {}
                inst = {
                    "instance_id": instance_id,
                    "exercise_id": ex_id,
                    "name": selected_ex.get("name", ""),
                    "category": selected_ex.get("category", ""),
                    "video_url": selected_ex.get("video_url") or None,
                    "cues": selected_ex.get("cues") or [],
                    "variant": variant,
                    "prescription": merged,
                    "attributes": ex_attrs,
                    "equipment_required": list(selected_ex.get("equipment_required") or []),
                    "load_model": selected_ex.get("load_model"),
                    "unilateral": bool(selected_ex.get("unilateral")),
                    "alt_sides": bool(selected_ex.get("alt_sides")),
                    "block_uid": block_uid,
                    "source": {
                        "picked_by": f"resolver_v0.2/{chosen_by or 'unknown'}",
                        "template_id": template_id,
                        "block_id": block_id
                    }
                }
                if selected_ex.get("hr_target"):  # A316, see above
                    inst["hr_target"] = dict(selected_ex["hr_target"])
                if ex_attrs.get("intensity_pct") is not None:
                    sug = suggest_max_hang_load(user_state, merged, exercise_attrs=ex_attrs)
                    if sug:
                        inst["suggested"] = sug
                _apply_limitation_to_instance(inst, selected_ex, limitation_map)
                _bw_apply_instance(bw_ctx, inst, _bw_audit)
                exercise_instances.append(inst)
                recent_ex_ids.append(norm_str(ex_id))  # update "recent" inside this resolution too
                session_local_ids.append(norm_str(ex_id))

                selected_list.append({
                    "exercise_id": ex_id,
                    "variant": variant,
                    "prescription": merged
                })

            status = "selected" if selected_list else "skipped"
            message = None if selected_list else "No candidates after hard filters (P0)."
            if chosen_by == "pin_strict_incompatible_failed":  # B414: fail on a template block
                status = "failed"
                message = _pin_failed_message(explicit_ex_id)
            elif chosen_by == "pin_exhausted_skip":
                message = _pin_skipped_message(explicit_ex_id)

            blocks_out.append({
                "block_uid": block_uid,
                "block_id": block_id,
                "type": block_type,
                "template_id": template_id,
                "status": status,
                "message": message,
                "p0_trace": trace,
                "filter_trace": {"p_stage": "P0", **(trace or {"counts": {}, "domain_filter_applied": None})},
                "selected_exercises": selected_list
            })

    # ---------------------------
    # B38: Prehab injection for limitations (monitor/active/severe)
    # ---------------------------
    if limitation_map:
        instance_counter = _inject_prehab_for_limitations(
            exercise_instances=exercise_instances,
            blocks_out=blocks_out,
            limitation_map=limitation_map,
            exercises=exercises,
            location=location,
            available_equipment=available_equipment,
            instance_counter=instance_counter,
        )

    session_instance = {
        "session_instance_version": "1.1",
        "generated_at": now_iso(),
        "context": {
            "location": location,
            "gym_id": gym_id,
            "available_equipment": available_equipment
        },
        "session": {
            "session_id": session_id,
            "session_name": session_name,
            "session_version": session_version,
            "source_path": session_path,
            "target_duration_min": (session.get("time_budget") or {}).get("target_duration_min"),
            "boulder_fallback": session.get("boulder_fallback"),
        },
        "resolved_session": {
            "resolver_version": "0.2",
            "modules": resolved_modules,
            "blocks": blocks_out,
            "exercise_instances": exercise_instances
        }
    }

    # Inject progression targets (working loads, grade suggestions, etc.)
    if user_state is not None:
        _intent = session.get("intent") or {}
        _intent_str = _intent if isinstance(_intent, str) else (_intent.get("primary_goal") or "")
        pseudo_day = {
            "date": (
                session_ctx.get("target_date")
                or session_ctx.get("date")
                or user_ctx.get("target_date")
                or user_ctx.get("date")
                or ""
            ),
            "sessions": [{
                "session_id": session_id,
                "intent": _intent_str,
                "location": location,
                "gym_id": gym_id,
                "tags": session.get("tags") or {},
                "exercise_instances": exercise_instances,
            }],
        }
        enriched = inject_targets(pseudo_day, user_state)
        enriched_ei = enriched["sessions"][0]["exercise_instances"]
        session_instance["resolved_session"]["exercise_instances"] = enriched_ei
        exercise_instances = enriched_ei

    # ---------------------------
    # A121: Phase-aware exercise ordering
    # ---------------------------
    _effective_phase = phase
    if _effective_phase is None and user_state:
        # Derive phase from macrocycle + today's date
        macro = user_state.get("macrocycle") or {}
        phases = macro.get("phases") or []
        start_date_str = macro.get("start_date")
        if phases and start_date_str:
            from datetime import date as _date, timedelta as _td
            try:
                _today = _date.today()
                _mc_start = datetime.strptime(start_date_str, "%Y-%m-%d").date()
                _cum = 0
                for _p in phases:
                    _dur = _p.get("duration_weeks", 1)
                    _ps = _mc_start + _td(weeks=_cum)
                    _pe = _ps + _td(weeks=_dur)
                    if _today < _pe:
                        _effective_phase = _p.get("phase_id") or _p.get("id")
                        break
                    _cum += _dur
                else:
                    _effective_phase = phases[-1].get("phase_id") or phases[-1].get("id")
            except (ValueError, TypeError):
                logger.warning("Failed to compute effective phase from macrocycle dates — skipping phase-aware ordering")
    if _effective_phase:
        from backend.engine.exercise_ordering import sort_exercises_by_phase, enforce_ordering_constraints
        # Build catalog lookup: {exercise_id → {role, domain, pattern, ...}}
        _catalog_lookup = {}
        for _ex in exercises:
            _eid = _ex.get("id") or _ex.get("exercise_id") or ""
            if _eid:
                _catalog_lookup[_eid] = _ex
        exercise_instances = sort_exercises_by_phase(exercise_instances, _effective_phase, _catalog_lookup)
        exercise_instances = enforce_ordering_constraints(exercise_instances, _effective_phase, _catalog_lookup)
        session_instance["resolved_session"]["exercise_instances"] = exercise_instances

    # ---------------------------
    # P0 contract: resolution_status
    # ---------------------------
    blocks = session_instance.get("resolved_session", {}).get("blocks", [])
    session_instance["resolution_status"] = "failed" if any(
        b.get("status") == "failed" for b in blocks
    ) else "success"

    # B4: session load score from exercise fatigue_cost (D151: rescaled ×1.5, cap 85).
    # B312: formula centralised in engine/load_score.py — this is the *prescribed*
    # load; the actual one is derived at feedback time from completed flags.
    session_instance["session_load_score"] = load_score_from_ids(
        (inst.get("exercise_id") for inst in exercise_instances),
        fatigue_map_from_catalog(exercises),
    )

    # B38: force deload if 2+ zones are severe
    if limitation_map:
        severe_count = sum(1 for s in limitation_map.values() if s == "severe")
        if severe_count >= 2:
            session_instance["force_deload_reason"] = "2+ severe limitations"

    # ---------------------------
    # P0 contract: no silent blocks (central normalization)
    # ---------------------------
    for b in session_instance.get("resolved_session", {}).get("blocks", []):
        # If status not set, infer deterministically from selection
        if b.get("status") is None:
            sel = b.get("selected_exercises") or []
            b["status"] = "selected" if sel else "skipped"
            if "message" not in b:
                b["message"] = None if sel else "No candidates after hard filters (P0)."


    out_full = os.path.join(repo_root, out_path)
    if write_output:
      os.makedirs(os.path.dirname(out_full), exist_ok=True)
      with open(out_full, "w", encoding="utf-8") as f:
        json.dump(session_instance, f, ensure_ascii=False, indent=2)


    return session_instance


if __name__ == "__main__":
    REPO_ROOT = os.getcwd()

    session_instance = resolve_session(
        repo_root=REPO_ROOT,
        session_path="backend/catalog/sessions/v1/strength_long.json",
        templates_dir="backend/catalog/templates",
        exercises_path="backend/catalog/exercises/v1/exercises.json",
        out_path="output/session_instance_strength_long.json"
    )

    print("Generated: output/session_instance_strength_long.json")
    print("Location:", session_instance.get("context", {}).get("location"))
    print("Equipment:", session_instance.get("context", {}).get("available_equipment"))
    print("Modules:", len(session_instance["resolved_session"]["modules"]))
    print("Blocks:", len(session_instance["resolved_session"]["blocks"]))
    print("Exercise instances:", len(session_instance["resolved_session"]["exercise_instances"]))

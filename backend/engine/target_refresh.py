"""A291 — grade targets of pencil-edited future sessions.

DECISIONS (Grades line): "_user_edited future sessions keep their exercises;
only targets refresh."

``_auto_resolve`` (week and replanner routers) never re-resolves a session the
user edited with the pencil (B153b): re-resolving would throw away the
exercises the user chose. The side effect was that such a session kept the
grade targets computed when it was last resolved — so after A291 changed the
grade arithmetic ('+' kept, half-grade steps) one plan could show two
conventions side by side.

``refresh_edited_session_targets`` recomputes, with the same ``inject_targets``
the resolver uses, ONLY the grade-target fields of the instances the engine
placed in the session. Nothing else moves:

- exercise_ids, prescriptions, order, user-added instances: untouched;
- A334: a grade fixed by hand (``inst["overrides"]``, POST
  /api/session/edit-exercise) is never recomputed — it is written back over
  the fresh targets, with ``grade_source: "override"``;
- loads (``suggested_*_kg`` and friends): untouched — the scope is the grade
  ladder, not the load anchors;
- done / skipped sessions and sessions dated before today: never touched
  (immutability pillar).
"""
from __future__ import annotations

import json
import logging
from copy import deepcopy
from datetime import date as _date
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
SESSIONS_DIR = REPO_ROOT / "backend" / "catalog" / "sessions" / "v1"

# The grade-target fields inject_targets writes into ``inst["suggested"]``.
GRADE_TARGET_KEYS = (
    "suggested_grade",
    "grade_ref",
    "grade_offset",
    "grade_scale",
    "grade_source",
    "suggested_boulder_target",
    # A292 (R6-PE): which grade produced the derived lead PE anchor.
    "grade_anchor_from",
)


# A334: what may be fixed by hand on one instance of a pending session
# (POST /api/session/edit-exercise). Stored as
# ``inst["overrides"] = {key: {"value": ..., "was": ...}}`` — ``was`` is what
# the instance showed before, put back when the override is taken away. The
# value is written where the app reads it (``suggested.suggested_grade``,
# ``prescription.notes``) and wins over every target refresh.
OVERRIDE_GRADE = "suggested_grade"
OVERRIDE_NOTES = "notes"
OVERRIDE_KEYS = (OVERRIDE_GRADE, OVERRIDE_NOTES)
#: ``suggested.grade_source`` of an overridden grade.
GRADE_SOURCE_OVERRIDE = "override"


def _shown(inst: Dict[str, Any], key: str) -> Any:
    if key == OVERRIDE_GRADE:
        return (inst.get("suggested") or {}).get(OVERRIDE_GRADE)
    return (inst.get("prescription") or {}).get(OVERRIDE_NOTES)


def _write(inst: Dict[str, Any], key: str, value: Any) -> None:
    """Show *value* for *key* on the instance (None → the field goes away)."""
    if key == OVERRIDE_GRADE:
        sugg = dict(inst.get("suggested") or {})
        if value is None:
            sugg.pop(OVERRIDE_GRADE, None)
        else:
            sugg[OVERRIDE_GRADE] = value
        if sugg or "suggested" in inst:
            inst["suggested"] = sugg
        return
    rx = dict(inst.get("prescription") or {})
    if value is None:
        rx.pop(OVERRIDE_NOTES, None)
    else:
        rx[OVERRIDE_NOTES] = value
    inst["prescription"] = rx


def apply_overrides(inst: Dict[str, Any]) -> None:
    """Write every override of the instance where the app reads it."""
    for key, entry in (inst.get("overrides") or {}).items():
        if key not in OVERRIDE_KEYS or not isinstance(entry, dict):
            continue
        _write(inst, key, entry.get("value"))
        if key == OVERRIDE_GRADE:
            inst["suggested"]["grade_source"] = GRADE_SOURCE_OVERRIDE


def set_override(inst: Dict[str, Any], key: str, value: Any) -> None:
    """A334: fix *key* (``suggested_grade`` | ``notes``) on the instance, or
    take the override back with ``value=None`` (the previous value returns —
    for an engine grade, the next target refresh recomputes it anyway)."""
    if key not in OVERRIDE_KEYS:
        raise ValueError(f"not overridable: {key!r}")
    ov = dict(inst.get("overrides") or {})
    if value is None:
        entry = ov.pop(key, None)
        if isinstance(entry, dict):
            _write(inst, key, entry.get("was"))
            if key == OVERRIDE_GRADE and (inst.get("suggested") or {}).get("grade_source") == GRADE_SOURCE_OVERRIDE:
                inst["suggested"].pop("grade_source", None)
    else:
        prev = ov.get(key)
        was = prev.get("was") if isinstance(prev, dict) else _shown(inst, key)
        ov[key] = {"value": value, "was": was}
    if ov:
        inst["overrides"] = ov
    else:
        inst.pop("overrides", None)
    apply_overrides(inst)


def _catalog_session(session_id: str) -> Optional[Dict[str, Any]]:
    path = SESSIONS_DIR / f"{session_id}.json"
    if not session_id or not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


_EXERCISE_CATALOG = REPO_ROOT / "backend" / "catalog" / "exercises" / "v1" / "exercises.json"
_GRADE_RX_CACHE: Optional[Dict[str, Dict[str, Any]]] = None


def _catalog_grade_prescription(exercise_id: Any) -> Dict[str, Any]:
    """``{grade_ref, grade_offset}`` of an exercise in the current catalog, or {}."""
    global _GRADE_RX_CACHE
    if _GRADE_RX_CACHE is None:
        cache: Dict[str, Dict[str, Any]] = {}
        try:
            with open(_EXERCISE_CATALOG, encoding="utf-8") as f:
                data = json.load(f)
            exercises = data if isinstance(data, list) else data.get("exercises") or []
            for ex in exercises:
                rx = ex.get("prescription_defaults") or {}
                if rx.get("grade_ref") is not None:
                    cache[ex["id"]] = {
                        "grade_ref": rx["grade_ref"],
                        "grade_offset": rx.get("grade_offset", 0),
                    }
        except (OSError, ValueError, KeyError):
            cache = {}
        _GRADE_RX_CACHE = cache
    return dict(_GRADE_RX_CACHE.get(str(exercise_id or "")) or {})


def refresh_edited_session_targets(
    session_entry: Dict[str, Any],
    day_date: Optional[str],
    state: Dict[str, Any],
    today: Optional[str] = None,
) -> bool:
    """Refresh the grade targets of a future, pending, ``_user_edited`` session
    in place. Returns True when at least one instance changed."""
    if not session_entry.get("_user_edited"):
        return False
    if session_entry.get("status") in ("done", "skipped"):
        return False
    if session_entry.get("is_custom"):
        return False
    today = today or _date.today().isoformat()
    if not day_date or str(day_date) < today:
        return False
    resolved = session_entry.get("resolved") or {}
    instances = (resolved.get("resolved_session") or {}).get("exercise_instances") or []
    if not instances:
        return False
    session_id = str(session_entry.get("session_id") or "")
    catalog = _catalog_session(session_id)
    if catalog is None:
        return False

    from backend.engine.progression_v1 import inject_targets

    # The engine's own instances only: a hand-added exercise never carried
    # targets (it is re-appended after resolution), and it keeps not carrying
    # them.
    engine_idx = [i for i, inst in enumerate(instances) if inst.get("source") != "user_added"]
    if not engine_idx:
        return False

    probe = []
    for i in engine_idx:
        inst = deepcopy(instances[i])
        sugg = dict(inst.get("suggested") or {})
        # Start clean so a target that no longer applies (unknown grade) goes
        # away, exactly as on a fresh resolution.
        for key in GRADE_TARGET_KEYS:
            sugg.pop(key, None)
        inst["suggested"] = sugg
        # A292 (R6-PE): the grade ANCHOR is a target input, not part of the
        # exercise the user chose. Read it from the current catalog so an
        # edited session follows a re-anchored drill (lead_max_os →
        # lead_pe_anchor) like a fresh resolution does. Only on the probe:
        # the stored prescription is not rewritten.
        catalog_rx = _catalog_grade_prescription(inst.get("exercise_id"))
        if catalog_rx:
            inst["prescription"] = {**(inst.get("prescription") or {}), **catalog_rx}
        probe.append(inst)

    intent = catalog.get("intent") or {}
    intent_str = intent if isinstance(intent, str) else (intent.get("primary_goal") or "")
    target_state = deepcopy(state)
    target_state["context"] = {
        **(target_state.get("context") or {}),
        "location": session_entry.get("location", "home"),
        "gym_id": session_entry.get("gym_id"),
        "target_date": day_date,
        "date": day_date,
    }
    pseudo_day = {
        "date": day_date,
        "sessions": [{
            "session_id": session_id,
            "intent": intent_str,
            "location": session_entry.get("location", "home"),
            "gym_id": session_entry.get("gym_id"),
            "tags": catalog.get("tags") or {},
            "exercise_instances": probe,
        }],
    }
    try:
        enriched = inject_targets(pseudo_day, target_state)
    except Exception:
        logger.warning("A291: target refresh failed for %r", session_id, exc_info=True)
        return False
    fresh = enriched["sessions"][0]["exercise_instances"]
    if len(fresh) != len(engine_idx):
        return False

    changed = False
    for i, new_inst in zip(engine_idx, fresh):
        inst = instances[i]
        old = inst.get("suggested") or {}
        new_sugg = new_inst.get("suggested") or {}
        merged = dict(old)
        for key in GRADE_TARGET_KEYS:
            if key in new_sugg:
                merged[key] = new_sugg[key]
            else:
                merged.pop(key, None)
        # A334: a grade fixed by hand wins over the recomputed one.
        grade_ov = (inst.get("overrides") or {}).get(OVERRIDE_GRADE)
        if isinstance(grade_ov, dict) and grade_ov.get("value") is not None:
            merged[OVERRIDE_GRADE] = grade_ov["value"]
            merged["grade_source"] = GRADE_SOURCE_OVERRIDE
        if merged != old:
            if merged or "suggested" in inst:
                inst["suggested"] = merged
            changed = True
    return changed

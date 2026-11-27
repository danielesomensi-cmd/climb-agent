"""A332 — treadmill settings log: the incline and speed a cardio row was run at.

A cardio row is paced by heart rate (``hr_target``, A316): incline and speed
are the knobs the athlete turns until the band holds. Nothing recorded them,
so the next session started from memory (Daniele, 2026-11-27: «dobbiamo
segnare qui inclinazione e velocità, altrimenti come mi ricordo?»).

Three pieces, all record-only — the engine never reads them:

- **Catalog** — ``attributes.cardio_log``: the settings a row asks for, in the
  order they are shown. Known fields: ``incline_pct``, ``speed_kmh``,
  ``recovery_speed_kmh`` (the easy-jog speed of an interval session). The
  resolver copies ``attributes`` as they are; custom rows get a top-level
  ``cardio_log`` at read time (``log_fields``), like ``hr_target``.
- **Feedback item** — ``cardio: {incline_pct, speed_kmh, recovery_speed_kmh}``,
  cleaned by ``sanitize_item``. It is stored where every other actual of the
  session lives: the item in ``actual_exercises`` of the session slot.
- **"Last time"** — ``last_settings``: a READ over those stored rows (hot
  weeks + the archive the caller passes). Nothing else is persisted: there is
  no memory to keep aligned with a session that is edited or removed later.

Pure: no I/O, never ``date.today()``.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

#: Catalog key (under ``attributes``) and the top-level key of a custom row.
CATALOG_KEY = "cardio_log"
#: Key of the settings on a feedback item / ``actual_exercises`` row.
ITEM_KEY = "cardio"

#: Known settings with their sanitisation bounds (inclusive). Out of range →
#: dropped with a warning. 40 % is the steepest incline trainer on the market;
#: 30 km/h is beyond any treadmill belt.
FIELDS: Dict[str, Tuple[float, float]] = {
    "incline_pct": (0.0, 40.0),
    "speed_kmh": (0.5, 30.0),
    "recovery_speed_kmh": (0.5, 30.0),
}

ArchivedWeeks = Optional[Union[Mapping[str, Any], Sequence[Mapping[str, Any]]]]


def log_fields(exercise: Optional[Mapping[str, Any]]) -> List[str]:
    """The settings a catalog exercise asks for (known fields only, catalog
    order, no duplicates). ``[]`` for an exercise that logs none."""
    raw = ((exercise or {}).get("attributes") or {}).get(CATALOG_KEY)
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[str] = []
    for f in raw:
        if isinstance(f, str) and f in FIELDS and f not in out:
            out.append(f)
    return out


def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n and n not in (float("inf"), float("-inf")) else None


def clean_values(raw: Any) -> Dict[str, float]:
    """The valid settings of a ``cardio`` object (one decimal), in FIELDS
    order. Unknown keys and out-of-range values are left out."""
    if not isinstance(raw, Mapping):
        return {}
    out: Dict[str, float] = {}
    for key, (lo, hi) in FIELDS.items():
        v = _num(raw.get(key))
        if v is not None and lo <= v <= hi:
            out[key] = round(v, 1)
    return out


def sanitize_item(item: Dict[str, Any], warnings: List[str]) -> None:
    """Router sanitisation of ``item['cardio']`` (drop + warn, never 4xx)."""
    if ITEM_KEY not in item:
        return
    raw = item.get(ITEM_KEY)
    eid = item.get("exercise_id")
    clean = clean_values(raw)
    if isinstance(raw, Mapping):
        for key in raw:
            if key not in clean and raw.get(key) is not None:
                warnings.append(f"{eid}: cardio.{key} {raw.get(key)!r} dropped")
    elif raw is not None:
        warnings.append(f"{eid}: cardio {raw!r} dropped (not an object)")
    if clean:
        item[ITEM_KEY] = clean
    else:
        item.pop(ITEM_KEY, None)


def last_settings(
    state: Mapping[str, Any],
    exercise_ids: Iterable[str],
    archived_weeks: ArchivedWeeks = None,
) -> Dict[str, Dict[str, Any]]:
    """``{exercise_id: {"date": iso, <settings>}}`` — for each exercise, the
    settings logged in its most recent DONE session (hot weeks, plus
    ``archived_weeks`` when given). An exercise never logged is absent.

    A row sent as ``completed: false`` (skipped in the player) is not a
    record. Two sessions on the same day: the later one in plan order wins.
    """
    from backend.engine.stimulus import iter_plan_sessions

    wanted = {str(e) for e in exercise_ids if e}
    out: Dict[str, Dict[str, Any]] = {}
    if not wanted:
        return out
    for d, session, _source in iter_plan_sessions(state, archived_weeks):
        if session.get("status") != "done":
            continue
        for item in session.get("actual_exercises") or []:
            if not isinstance(item, Mapping):
                continue
            eid = str(item.get("exercise_id") or "")
            if eid not in wanted or item.get("completed") is False:
                continue
            values = clean_values(item.get(ITEM_KEY))
            if not values:
                continue
            prev = out.get(eid)
            if prev is None or d >= prev["date"]:
                out[eid] = {"date": d, **values}
    return out


__all__ = ["CATALOG_KEY", "ITEM_KEY", "FIELDS", "log_fields", "clean_values", "sanitize_item", "last_settings"]

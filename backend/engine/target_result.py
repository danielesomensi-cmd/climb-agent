"""A337 (D289-4 phase 2, option A) — the result of a row's session target.

A336 shows a row's own target (``session_note``: the coach's measurable target
of a technique / try-hard block, A293; a note pinned by hand, A334) above the
fold in the player. The result had nowhere to go but the free-text note, which
nobody reads as a number. The athlete now records it as «X of N»:

- **Feedback item** — ``target_result: {done: int, of: int}`` on an item of
  ``actual.exercise_feedback_v1`` (the same item that carries
  ``last_set_reps`` / ``sample_readjust`` / ``cardio`` / ``problems``), e.g.
  4 of 6 blocks sent. Optional: sent only when the athlete set ``done`` on a
  row that showed a target and was played (Done, or at least one set counted:
  a row stopped part way keeps it, ``completed: false``).
- **Sanitisation** — :func:`sanitize_item`, called by
  ``measured_feedback.sanitize_log_entry``: integers only (a boolean, a float
  or a string is not one), ``1 <= of <= TARGET_RESULT_OF_MAX``,
  ``0 <= done <= of``; extra keys inside the object dropped. Anything invalid
  drops the whole key with a warning and the request still succeeds (never a
  4xx, as A295 / A298 / A332: an outbox retry must not stick).
- **Storage** — the item is stored as it is where every actual of the session
  lives: ``actual_exercises`` of the session slot (``POST /api/feedback``).
  The only way to change a stored result is the explicit pencil edit of that
  session's feedback (the same endpoint).

RECORD-ONLY: progression, closed loop, key sessions, planner, replanner,
macrocycle and resolver never read it. The one reader is
``athlete_context._target_results`` (A293 / A303 window), for the coach.

Pure: no I/O, never ``date.today()``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

#: Key of the result on a feedback item / ``actual_exercises`` row.
ITEM_KEY = "target_result"
#: ENGINEERING CONSTANT: the largest «of» a row's target may count (a
#: Three-Attempt Comp is 6 blocks; 30 covers any count-based target with room).
TARGET_RESULT_OF_MAX = 30
#: The smallest «of»: a target counts at least one try.
TARGET_RESULT_OF_MIN = 1
#: The two keys kept, in this order.
FIELDS = ("done", "of")


def _strict_int(value: Any) -> Optional[int]:
    """*value* when it is a Python int (a bool is not one), else None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def clean_value(raw: Any) -> Optional[Dict[str, int]]:
    """``{"done": int, "of": int}`` when *raw* is a valid result, else None.
    Extra keys are left out."""
    if not isinstance(raw, Mapping):
        return None
    done = _strict_int(raw.get("done"))
    of = _strict_int(raw.get("of"))
    if done is None or of is None:
        return None
    if not (TARGET_RESULT_OF_MIN <= of <= TARGET_RESULT_OF_MAX):
        return None
    if not (0 <= done <= of):
        return None
    return {"done": done, "of": of}


def sanitize_item(item: Dict[str, Any], warnings: List[str]) -> None:
    """Router sanitisation of ``item['target_result']`` in place (drop + warn,
    never 4xx). ``None`` is dropped silently (nothing recorded)."""
    if ITEM_KEY not in item:
        return
    raw = item.get(ITEM_KEY)
    if raw is None:
        item.pop(ITEM_KEY, None)
        return
    eid = item.get("exercise_id")
    clean = clean_value(raw)
    if clean is None:
        warnings.append(f"{eid}: target_result {raw!r} dropped "
                        f"(needs integers 1 <= of <= {TARGET_RESULT_OF_MAX}, 0 <= done <= of)")
        item.pop(ITEM_KEY, None)
        return
    extra = [k for k in raw if k not in FIELDS]
    if extra:
        warnings.append(f"{eid}: target_result keys {sorted(map(str, extra))!r} dropped")
    item[ITEM_KEY] = clean


__all__ = [
    "ITEM_KEY", "TARGET_RESULT_OF_MAX", "TARGET_RESULT_OF_MIN", "FIELDS",
    "clean_value", "sanitize_item",
]

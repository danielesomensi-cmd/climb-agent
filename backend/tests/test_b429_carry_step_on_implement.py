"""B429 — D291-06: a carried implement steps on the implement, not on body + implement.

``suitcase_carry`` is ``total_load`` (body + implement) with ``load_unit:
implement``. The label step was a percentage of the TOTAL: one «easy» moved a
34 kg implement to 42.5 kg (+25 %). Now the percentage applies to the
implement (the same B344 rule as every external load) and the total follows.
Hangs and the other total-load exercises (``load_unit`` total) are unchanged.

Synthetic numbers only.
"""

from __future__ import annotations

import pytest

from backend.engine.progression_v1 import apply_feedback

BW = 70.0


def _state():
    return {"bodyweight_kg": BW, "working_loads": {"entries": [], "rules": {}}, "progression_counters": {}}


def _entry(state, key):
    return next(e for e in state["working_loads"]["entries"] if e.get("key") == key)


def _log(eid, label, *, external=None, total=None):
    item = {"exercise_id": eid, "completed": True, "feedback_label": label}
    if external is not None:
        item["used_external_load_kg"] = external
    if total is not None:
        item["used_total_load_kg"] = total
    return {"date": "2026-12-17", "session_id": "core_standard", "feedback_contract": 2,
            "actual": {"exercise_feedback_v1": [item]}}


@pytest.mark.parametrize("label,expected", [
    ("easy", 36.5),        # 34 × 1.075 = 36.55
    ("very_easy", 39.0),   # 34 × 1.15 = 39.1
    ("ok", 34.0),
    ("hard", 33.0),        # 34 × 0.975 = 33.15
    ("very_hard", 30.5),   # 34 × 0.90 = 30.6
])
def test_suitcase_steps_on_the_implement(label, expected):
    e = _entry(apply_feedback(_log("suitcase_carry", label, external=34.0, total=BW + 34.0), _state()),
               "suitcase_carry")
    assert e["next_external_load_kg"] == expected
    assert e["next_total_load_kg"] == BW + expected
    assert (e["last_external_load_kg"], e["last_total_load_kg"]) == (34.0, BW + 34.0)


def test_total_only_log_reads_the_implement_too():
    e = _entry(apply_feedback(_log("suitcase_carry", "easy", total=BW + 34.0), _state()), "suitcase_carry")
    assert e["next_external_load_kg"] == 36.5


def test_small_implement_still_moves_on_easy():
    """B344 floor: +7.5 % of 4 kg rounds back to 4 → one 0.5 kg step."""
    e = _entry(apply_feedback(_log("suitcase_carry", "easy", external=4.0, total=BW + 4.0), _state()),
               "suitcase_carry")
    assert e["next_external_load_kg"] == 4.5


def test_hang_total_load_keeps_the_percentage_of_the_total():
    e = _entry(apply_feedback(_log("repeater_hang_7_3", "easy", external=10.0, total=80.0), _state()),
               "repeater_hang_7_3")
    assert e["next_total_load_kg"] == 86.0  # 80 × 1.075

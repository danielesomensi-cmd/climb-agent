"""B427 — D291-01 (repeated «hard») and D291-02 (rep-scheme rescale).

D291-01: a barbell load the athlete cannot put on the bar (78 kg) was
prescribed after a «hard» at 80; he loaded 80 again, said «hard» again, and
the next prescription was 78 again — four sessions. Daniele (2026-12-17):
two «hard» in a row on the same USED load → one more hard step down, no set
removed; no loadable grid for barbell / cable / machine (he logs the real
total lifted, the progression starts from it).

D291-02: a load stays tied to the rep target it was earned at
(``dp_target_reps``). A prescription with another target rescales it with the
anchored ``rep_factor`` table, sets left out — at every read of a working load
for a prescription (plan, custom rows, body-part picker, transfer) and in the
B413 (D3) "never below the memory" check.

Synthetic numbers only.
"""

from __future__ import annotations

from copy import deepcopy

import pytest

from backend.engine.anchored_load import custom_working_load, resolve_custom_exercises
from backend.engine.body_part_picker import apply_resolver_light
from backend.engine.progression_v1 import (
    _load_catalog_cache,
    _transfer_load,
    apply_feedback,
    dp_load_rescale,
    inject_targets,
    working_external_at_reps,
)

BW = 70.0


def _state(*entries):
    return {"bodyweight_kg": BW, "working_loads": {"entries": [deepcopy(e) for e in entries], "rules": {}},
            "progression_counters": {}}


def _log(day, items, *, session_id="custom_cs_x"):
    return {"date": day, "session_id": session_id, "feedback_contract": 2,
            "actual": {"exercise_feedback_v1": items}}


def _entry(state, key):
    return next(e for e in state["working_loads"]["entries"] if e.get("key") == key)


def _item(eid, used, *, label=None, reps=6, sets=5, done=None, last=None, completed=True):
    it = {"exercise_id": eid, "completed": completed, "used_external_load_kg": used,
          "prescribed_reps": reps, "prescribed_sets": sets, "completed_sets": sets if done is None else done}
    if label:
        it["feedback_label"] = label
    if last is not None:
        it["last_set_reps"] = last
        it["target_reps"] = reps
    return it


def _run(st, *sessions):
    """sessions: (day, item) pairs, one session each, in order."""
    for i, (day, item) in enumerate(sessions):
        st = apply_feedback(_log(day, [item], session_id=f"s{i}"), st)
    return st


# ---------------------------------------------------------------------------
# D291-01 — two «hard» in a row on the same used load
# ---------------------------------------------------------------------------

def test_bench_loop_is_broken():
    """80 hard → 78; he loads 80 again, hard again → 76 (never back to 78)."""
    st = _run(_state(), ("2026-11-18", _item("bench_press", 80.0, label="hard")))
    e = _entry(st, "bench_press")
    assert (e["next_external_load_kg"], e["dp_last_outcome"]) == (78.0, "label_down")
    assert e["hard_streak"] == {"n": 1, "load": 80.0}
    st = _run(st, ("2026-11-26", _item("bench_press", 80.0, label="hard")))
    e = _entry(st, "bench_press")
    assert (e["next_external_load_kg"], e["dp_last_outcome"]) == (76.0, "hard_repeat_down")
    assert e["hard_streak"] == {"n": 2, "load": 80.0}


def test_third_hard_at_the_same_load_keeps_one_extra_step():
    st = _state()
    for day in ("2026-11-18", "2026-11-26", "2026-12-03"):
        st = apply_feedback(_log(day, [_item("bench_press", 80.0, label="hard")], session_id=day), st)
    e = _entry(st, "bench_press")
    assert (e["next_external_load_kg"], e["hard_streak"]["n"]) == (76.0, 3)


def test_hard_on_another_load_starts_a_new_streak():
    st = _run(_state(), ("2026-11-18", _item("bench_press", 80.0, label="hard")),
              ("2026-11-26", _item("bench_press", 77.5, label="hard")))
    e = _entry(st, "bench_press")
    assert (e["next_external_load_kg"], e["dp_last_outcome"]) == (75.5, "label_down")
    assert e["hard_streak"] == {"n": 1, "load": 77.5}


def test_any_other_completed_outcome_clears_the_streak():
    st = _run(_state(), ("2026-11-18", _item("bench_press", 80.0, label="hard")),
              ("2026-11-22", _item("bench_press", 80.0, label="ok")))
    assert "hard_streak" not in _entry(st, "bench_press")  # cleared, never stored null
    st = _run(st, ("2026-11-26", _item("bench_press", 80.0, label="hard")))
    e = _entry(st, "bench_press")
    assert (e["next_external_load_kg"], e["dp_last_outcome"]) == (78.0, "label_down")


def test_an_exposure_not_completed_leaves_the_streak():
    st = _run(_state(), ("2026-11-18", _item("bench_press", 80.0, label="hard")),
              ("2026-11-22", _item("bench_press", 80.0, completed=False)))
    assert _entry(st, "bench_press")["hard_streak"] == {"n": 1, "load": 80.0}
    st = _run(st, ("2026-11-26", _item("bench_press", 80.0, label="hard")))
    assert _entry(st, "bench_press")["next_external_load_kg"] == 76.0


def test_measured_hard_counts_too():
    st = _run(_state(), ("2026-11-18", _item("bench_press", 80.0, label="hard", last=5)),
              ("2026-11-26", _item("bench_press", 80.0, label="hard", last=4)))
    assert _entry(st, "bench_press")["dp_last_outcome"] == "hard_repeat_down"


def test_dumbbells_step_on_the_grid():
    st = _run(_state(), ("2026-11-18", _item("dumbbell_bench_press", 34.0, label="hard", reps=8, sets=3)),
              ("2026-11-26", _item("dumbbell_bench_press", 34.0, label="hard", reps=8, sets=3)))
    assert _entry(st, "dumbbell_bench_press")["next_external_load_kg"] == 30.0


def test_replay_of_the_second_hard_is_idempotent():
    first = _run(_state(), ("2026-11-18", _item("bench_press", 80.0, label="hard")))
    log = _log("2026-11-26", [_item("bench_press", 80.0, label="hard")], session_id="s2")
    once = apply_feedback(log, first)
    twice = apply_feedback(log, once)
    assert _entry(twice, "bench_press") == _entry(once, "bench_press")
    assert _entry(twice, "bench_press")["hard_streak"]["n"] == 2
    # A pencil correction of that session to «ok» recomputes from the snapshot.
    fixed = apply_feedback(_log("2026-11-26", [_item("bench_press", 80.0, label="ok")], session_id="s2"), once)
    e = _entry(fixed, "bench_press")
    assert (e["next_external_load_kg"], "hard_streak" in e) == (80.0, False)


# ---------------------------------------------------------------------------
# D291-02 — rescale when the rep target changes
# ---------------------------------------------------------------------------

def _dp_entry(eid, kg, target, rng, day="2026-12-14", **extra):
    e = {"exercise_id": eid, "key": eid, "setup": {}, "next_external_load_kg": kg, "last_external_load_kg": kg,
         "dp_target_reps": target, "dp_range": list(rng), "updated_at": day}
    e.update(extra)
    return e


def _suggested(state, eid, sets, reps, day="2026-12-22"):
    d = {"date": day, "sessions": [{"session_id": "upper_push_arms_lunch", "exercise_instances": [
        {"exercise_id": eid, "prescription": {"sets": sets, "reps": reps}}]}]}
    return inject_targets(d, state)["sessions"][0]["exercise_instances"][0].get("suggested") or {}


def test_plan_rescales_to_the_new_target():
    st = _state(_dp_entry("bench_press", 80.0, 5, (5, 7)))
    s = _suggested(st, "bench_press", 5, 6)
    assert s["suggested_external_load_kg"] == 77.5  # 80 × f(5)/f(6) = 77.6
    assert s["load_rescale"] == {"from_kg": 80.0, "from_reps": 5, "to_reps": 6}
    assert s["target_reps"] == 6


def test_same_scheme_is_unchanged():
    st = _state(_dp_entry("bench_press", 80.0, 5, (5, 7)))
    s = _suggested(st, "bench_press", 3, 5)
    assert s["suggested_external_load_kg"] == 80.0 and "load_rescale" not in s


def test_a_target_inside_the_same_range_is_not_a_new_scheme():
    """Range [6, 8] with the target at 7 (a reps_up): the load already belongs to 7."""
    st = _state(_dp_entry("bench_press", 80.0, 7, (6, 8)))
    s = _suggested(st, "bench_press", 5, 6)
    assert (s["suggested_external_load_kg"], s["target_reps"]) == (80.0, 7) and "load_rescale" not in s


def test_entry_without_a_reference_is_unchanged():
    st = _state({"exercise_id": "bench_press", "key": "bench_press", "setup": {}, "next_external_load_kg": 80.0,
                 "updated_at": "2026-12-14"})
    assert _suggested(st, "bench_press", 5, 10)["suggested_external_load_kg"] == 80.0


def test_fewer_reps_rescale_up_and_sets_do_not_count():
    st = _state(_dp_entry("bench_press", 75.0, 6, (6, 8)))
    for sets in (3, 6):
        assert _suggested(st, "bench_press", sets, 4)["suggested_external_load_kg"] == 79.5  # 79.6


def test_dumbbell_rescale_lands_on_a_dumbbell():
    st = _state(_dp_entry("dumbbell_fly", 16.0, 12, (12, 15)))
    s = _suggested(st, "dumbbell_fly", 4, 8)
    assert s["suggested_external_load_kg"] == 18.0  # 18.1 → the 18 kg dumbbell


def test_weighted_dip_rescales_the_total():
    entry = _dp_entry("weighted_dip", 20.0, 4, (4, 6), next_total_load_kg=BW + 20.0)
    s = _suggested(_state(entry), "weighted_dip", 3, 8)
    # total 90 × f(4)/f(8) = 79.8 → added 9.8 → 10.0
    assert (s["suggested_external_load_kg"], s["suggested_total_load_kg"]) == (10.0, BW + 10.0)


def test_not_a_double_progression_exercise_is_never_rescaled():
    entry = _dp_entry("farmers_carry", 24.0, 5, (5, 7))
    assert dp_load_rescale(entry, "farmers_carry", 10) is None
    assert dp_load_rescale(_dp_entry("weighted_pullup", 20.0, 5, (5, 7)), "weighted_pullup", 3) is None
    assert working_external_at_reps(entry, "farmers_carry", 10, 24.0) == (24.0, None)


def test_custom_row_rescales_like_the_plan():
    st = _state(_dp_entry("bench_press", 75.0, 6, (6, 8)))
    row = {"exercise_id": "bench_press", "sets": 3, "reps": 4, "load_kg": 75.0}
    assert custom_working_load(st, row, "2026-12-22")["external"] == 79.5
    out = resolve_custom_exercises(st, [row], "2026-12-22")[0]
    assert (out["load_kg"], out["stored_load_kg"], out["load_source"]) == (79.5, 75.0, "working_load")
    assert out["load_rescale"] == {"from_kg": 75.0, "from_reps": 6, "to_reps": 4}
    same = resolve_custom_exercises(st, [{**row, "reps": 6}], "2026-12-22")[0]
    assert same["load_kg"] == 75.0 and "load_rescale" not in same


def test_body_part_picker_rescales_to_the_catalog_reps():
    ex = dict(_load_catalog_cache()["bench_press"])
    ex["id"] = "bench_press"
    reps = (ex.get("prescription_defaults") or {}).get("reps")
    st = _state(_dp_entry("bench_press", 75.0, 6, (6, 8)))
    inst = apply_resolver_light(ex, st, today="2026-12-22")
    expected, _ = working_external_at_reps(_entry(st, "bench_press"), "bench_press", reps, 75.0)
    assert inst["suggested_external_load_kg"] == expected
    assert (expected != 75.0) == (reps != 6)


def test_transfer_rescales_the_donor():
    st = _state(_dp_entry("bench_press", 80.0, 5, (5, 7)))
    same = _transfer_load(st, "dumbbell_bench_press", "2026-12-22", freshness_days=60, reps=5)
    other = _transfer_load(st, "dumbbell_bench_press", "2026-12-22", freshness_days=60, reps=8)
    legacy = _transfer_load(st, "dumbbell_bench_press", "2026-12-22", freshness_days=60)
    assert same == legacy and other < same


def test_unrated_done_at_the_rescaled_load_is_not_below_the_memory():
    """B413 (D3) compares with what the memory proposed for THIS session's reps:
    80 kg at 4 reps → 75.5 at 6. Done unrated at 75.5 → the entry follows it."""
    st = _state(_dp_entry("bench_press", 80.0, 4, (4, 6)))
    out = apply_feedback(_log("2026-12-22", [_item("bench_press", 75.5)]), st)
    e = _entry(out, "bench_press")
    assert (e["next_external_load_kg"], e["dp_range"], e["dp_target_reps"]) == (75.5, [6, 8], 6)
    # Below the rescaled proposal: the memory stays (date only).
    kept = apply_feedback(_log("2026-12-22", [_item("bench_press", 70.0)]), st)
    assert _entry(kept, "bench_press")["next_external_load_kg"] == 80.0


@pytest.mark.parametrize("reps", [4, 6, 8, 12])
def test_rescale_is_deterministic(reps):
    st = _state(_dp_entry("bench_press", 80.0, 5, (5, 7)))
    assert _suggested(st, "bench_press", 4, reps) == _suggested(deepcopy(st), "bench_press", 4, reps)

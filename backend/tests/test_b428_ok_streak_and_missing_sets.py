"""B428 — D291-03 (accessories stuck on «ok») and D291-04 (missing sets).

D291-03: from October, 74 of 106 loaded logs were «ok» or unrated and their
load never moved (B344: ok = same load). Daniele (2026-12-17): after 2
consecutive COMPLETE sessions rated «ok» or done without a rating, same load,
one step up — a rep inside ``dp_range`` first, then the load. Not on finger /
anchored work, not at 0 kg. This revises B344 for the double-progression
accessories (a single «ok» still holds).

D291-04: «easy» with a missing set went up without a measure (+5 %) and held
with one — whoever gave more data progressed less. Daniele: with missing sets
«easy» → up on BOTH branches; no label → no change; «ok» → hold and it does
not count for the «ok» streak; «hard» → down as always.

Synthetic numbers only.
"""

from __future__ import annotations

from copy import deepcopy

import pytest

from backend.engine import measured_feedback as mf
from backend.engine.progression_v1 import apply_feedback

BW = 70.0


def _state(*entries):
    return {"bodyweight_kg": BW, "working_loads": {"entries": [deepcopy(e) for e in entries], "rules": {}},
            "progression_counters": {}}


def _log(day, items, *, session_id=None, pain=None):
    log = {"date": day, "session_id": session_id or f"custom_{day}", "feedback_contract": 2,
           "actual": {"exercise_feedback_v1": items}}
    if pain is not None:
        log["pain"] = pain
    return log


def _entry(state, key):
    return next(e for e in state["working_loads"]["entries"] if e.get("key") == key)


def _item(eid, used, *, label=None, reps=8, sets=3, done=None, last=None, completed=True, total=False):
    it = {"exercise_id": eid, "completed": completed, "prescribed_reps": reps, "prescribed_sets": sets,
          "completed_sets": sets if done is None else done}
    if total:
        it["used_total_load_kg"] = BW + used
        it["used_external_load_kg"] = used
    else:
        it["used_external_load_kg"] = used
    if label:
        it["feedback_label"] = label
    if last is not None:
        it["last_set_reps"] = last
        it["target_reps"] = reps
    return it


def _run(st, *items, start=1):
    for i, item in enumerate(items):
        st = apply_feedback(_log(f"2026-12-{start + 2 * i:02d}", [item]), st)
    return st


def _dp(eid, kg, target, rng):
    return {"exercise_id": eid, "key": eid, "setup": {}, "next_external_load_kg": kg,
            "last_external_load_kg": kg, "dp_target_reps": target, "dp_range": list(rng),
            "updated_at": "2026-11-30"}


# ---------------------------------------------------------------------------
# D291-03 — two complete «ok» → one step up
# ---------------------------------------------------------------------------

def test_first_ok_holds_and_starts_the_streak():
    st = _run(_state(), _item("hammer_curl", 20.0, label="ok"))
    e = _entry(st, "hammer_curl")
    assert (e["next_external_load_kg"], e["dp_target_reps"], e["dp_last_outcome"]) == (20.0, 8, "hold")
    assert e["ok_streak"] == {"n": 1, "load": 20.0, "reps": 8}


def test_second_ok_adds_a_rep_first():
    st = _run(_state(), _item("hammer_curl", 20.0, label="ok"), _item("hammer_curl", 20.0, label="ok"))
    e = _entry(st, "hammer_curl")
    assert (e["next_external_load_kg"], e["dp_target_reps"], e["dp_last_outcome"]) == (20.0, 9, "ok_streak_reps_up")
    assert "ok_streak" not in e  # the streak starts again after a step


def test_done_without_a_rating_counts_like_ok():
    st = _run(_state(), _item("hammer_curl", 20.0, label="ok"), _item("hammer_curl", 20.0))
    assert _entry(st, "hammer_curl")["dp_last_outcome"] == "ok_streak_reps_up"
    st = _run(_state(), _item("hammer_curl", 20.0), _item("hammer_curl", 20.0))
    assert _entry(st, "hammer_curl")["dp_target_reps"] == 9


def test_at_the_top_of_the_range_the_load_goes_up():
    st = _state(_dp("bench_press", 80.0, 8, (6, 8)))
    st = _run(st, _item("bench_press", 80.0, label="ok", reps=6, sets=5),
              _item("bench_press", 80.0, label="ok", reps=6, sets=5))
    e = _entry(st, "bench_press")
    assert (e["next_external_load_kg"], e["dp_target_reps"], e["dp_last_outcome"]) == (82.0, 6, "ok_streak_load_up")


def test_dumbbell_load_step_is_the_next_dumbbell():
    st = _state(_dp("dumbbell_fly", 16.0, 15, (12, 15)))
    st = _run(st, _item("dumbbell_fly", 16.0, label="ok", reps=12, sets=4),
              _item("dumbbell_fly", 16.0, label="ok", reps=12, sets=4))
    assert _entry(st, "dumbbell_fly")["next_external_load_kg"] == 18.0


def test_the_whole_ladder_reps_then_load():
    """8 → 9 → 10 reps, then the next dumbbell: two sessions per step."""
    st, seen = _state(), []
    for i in range(6):
        load = _entry(st, "hammer_curl")["next_external_load_kg"] if i else 20.0
        st = apply_feedback(_log(f"2026-12-{1 + 2 * i:02d}", [_item("hammer_curl", load, label="ok")]), st)
        e = _entry(st, "hammer_curl")
        seen.append((e["next_external_load_kg"], e["dp_target_reps"]))
    assert seen == [(20.0, 8), (20.0, 9), (20.0, 9), (20.0, 10), (20.0, 10), (22.0, 8)]


def test_ok_with_a_missing_set_holds_and_breaks_the_streak():
    st = _run(_state(), _item("hammer_curl", 20.0, label="ok"),
              _item("hammer_curl", 20.0, label="ok", done=2))
    e = _entry(st, "hammer_curl")
    assert (e["dp_target_reps"], e["dp_last_outcome"], "ok_streak" in e) == (8, "hold", False)
    st = _run(st, _item("hammer_curl", 20.0, label="ok"), start=9)
    assert _entry(st, "hammer_curl")["ok_streak"]["n"] == 1


def test_without_set_counts_the_b414_done_rule_decides():
    """No counted sets: a player session (custom / generated) never counts —
    its Done always carries them; a catalog session marked done (the dialog
    sends no counts) is complete: Done is done (``stimulus.row_done``)."""
    a = {k: v for k, v in _item("hammer_curl", 20.0, label="ok").items() if k != "completed_sets"}
    st = _run(_state(), a, a)
    assert _entry(st, "hammer_curl")["dp_target_reps"] == 8
    st = _state()
    for day in ("2026-12-01", "2026-12-03"):
        st = apply_feedback(_log(day, [dict(a)], session_id="upper_push_arms_lunch"), st)
    assert _entry(st, "hammer_curl")["dp_target_reps"] == 9


@pytest.mark.parametrize("second", [
    _item("hammer_curl", 22.0, label="ok"),            # another load
    _item("hammer_curl", 20.0, label="ok", reps=10),   # another rep scheme
])
def test_a_new_load_or_scheme_starts_again(second):
    st = _run(_state(), _item("hammer_curl", 20.0, label="ok"), second)
    e = _entry(st, "hammer_curl")
    assert e["dp_last_outcome"] == "hold" and e["ok_streak"]["n"] == 1


@pytest.mark.parametrize("middle", [
    _item("hammer_curl", 20.0, label="hard"),
    _item("hammer_curl", 20.0, label="easy"),
    _item("hammer_curl", 20.0, last=8),                 # a measure is its own path
    _item("hammer_curl", 20.0, label="ok", completed=False),
])
def test_anything_else_clears_the_streak(middle):
    st = _run(_state(), _item("hammer_curl", 20.0, label="ok"), middle)
    assert "ok_streak" not in _entry(st, "hammer_curl")


def test_zero_kg_is_excluded():
    st = _run(_state(), _item("edge_calf_raise_bigtoe", 0.0, label="ok"),
              _item("edge_calf_raise_bigtoe", 0.0, label="ok"))
    e = _entry(st, "edge_calf_raise_bigtoe")
    assert (e["next_external_load_kg"], e["dp_target_reps"], "ok_streak" in e) == (0.0, 8, False)


def test_total_load_reads_the_added_load():
    zero = _run(_state(), _item("weighted_dip", 0.0, label="ok", reps=4, total=True),
                _item("weighted_dip", 0.0, label="ok", reps=4, total=True))
    assert _entry(zero, "weighted_dip")["dp_target_reps"] == 4
    loaded = _run(_state(), _item("weighted_dip", 10.0, label="ok", reps=4, total=True),
                  _item("weighted_dip", 10.0, label="ok", reps=4, total=True))
    assert _entry(loaded, "weighted_dip")["dp_target_reps"] == 5


def test_finger_loading_is_excluded(monkeypatch):
    monkeypatch.setattr(mf, "is_finger_loading", lambda eid: eid == "hammer_curl")
    st = _run(_state(), _item("hammer_curl", 20.0, label="ok"), _item("hammer_curl", 20.0, label="ok"))
    assert _entry(st, "hammer_curl")["dp_target_reps"] == 8


def test_pain_block_does_not_count():
    st = _state()
    for day in ("2026-12-01", "2026-12-03"):
        st = apply_feedback(_log(day, [_item("hammer_curl", 20.0, label="ok")], pain={"score": 2, "site": "elbow"}), st)
    assert _entry(st, "hammer_curl")["dp_target_reps"] == 8


def test_prehab_steps_too():
    st = _run(_state(), _item("face_pull", 15.0, label="ok", reps=15),
              _item("face_pull", 15.0, label="ok", reps=15))
    assert _entry(st, "face_pull")["dp_target_reps"] == 16


def test_replay_of_the_second_ok_is_idempotent():
    st = _run(_state(), _item("hammer_curl", 20.0, label="ok"))
    log = _log("2026-12-05", [_item("hammer_curl", 20.0, label="ok")], session_id="s2")
    once = apply_feedback(log, st)
    twice = apply_feedback(log, once)
    assert _entry(twice, "hammer_curl") == _entry(once, "hammer_curl")
    assert _entry(twice, "hammer_curl")["dp_target_reps"] == 9


def test_unrated_below_the_memory_keeps_it_and_moves_nothing():
    """B413 (D3) still wins: done unrated below what the memory proposed."""
    st = _state(_dp("hammer_curl", 22.0, 8, (8, 10)))
    before = deepcopy(_entry(st, "hammer_curl"))
    out = _run(st, _item("hammer_curl", 20.0), _item("hammer_curl", 20.0))
    assert {k: v for k, v in _entry(out, "hammer_curl").items() if k != "updated_at"} == \
        {k: v for k, v in before.items() if k != "updated_at"}


# ---------------------------------------------------------------------------
# D291-04 — missing sets, one rule on both branches
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("last", [None, 8])
def test_easy_with_a_missing_set_goes_up_on_both_branches(last):
    e = _entry(_run(_state(), _item("bench_press", 80.0, label="easy", reps=6, sets=4, done=3, last=last)),
               "bench_press")
    assert e["next_external_load_kg"] == 84.0  # +5 %
    assert e["dp_last_outcome"] == ("label_up" if last is None else "label_load_up")


@pytest.mark.parametrize("last", [None, 8])
def test_very_easy_with_a_missing_set_goes_up_on_both_branches(last):
    e = _entry(_run(_state(), _item("bench_press", 80.0, label="very_easy", reps=6, sets=4, done=3, last=last)),
               "bench_press")
    assert e["next_external_load_kg"] == 88.0  # +10 %


@pytest.mark.parametrize("label,last", [(None, None), (None, 8), ("ok", None), ("ok", 8)])
def test_no_label_or_ok_with_a_missing_set_holds(label, last):
    e = _entry(_run(_state(), _item("bench_press", 80.0, label=label, reps=6, sets=4, done=3, last=last)),
               "bench_press")
    assert (e["next_external_load_kg"], e["dp_last_outcome"]) == (80.0, "hold")


@pytest.mark.parametrize("last", [None, 4])
def test_hard_with_a_missing_set_goes_down(last):
    e = _entry(_run(_state(), _item("bench_press", 80.0, label="hard", reps=6, sets=4, done=3, last=last)),
               "bench_press")
    assert (e["next_external_load_kg"], e["dp_last_outcome"]) == (78.0, "label_down")


def test_easy_measured_below_the_target_still_holds():
    """The reps measure is still data: a missing set does not block easy, a
    last set under the target does."""
    e = _entry(_run(_state(), _item("bench_press", 80.0, label="easy", reps=6, sets=4, done=3, last=5)),
               "bench_press")
    assert (e["next_external_load_kg"], e["dp_last_outcome"]) == (80.0, "hold")

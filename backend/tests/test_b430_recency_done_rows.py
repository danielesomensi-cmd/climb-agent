"""B430 (D291-12) — the tested resolver's variety recency reads what was DONE.

``load_recent_exercise_ids`` collected, for a done catalog session, every
prescribed instance — warm-up, prehab and cool-down rows the athlete skipped
included (prod, last 3 weeks: 156 prescribed, 73 done). On the tested path
(``include_custom=True``, the only caller that passes it is the resolver for a
tested athlete) a done catalog session with logged rows now counts only the
rows ``stimulus.counted_entries`` calls done (the B414 ``row_done`` rule, the
one the ladders, exposures and custom sessions already read):

- kept rows stay in the prescription's order and carry the prescribed
  instance (its ``source`` keeps the test-session warm-up filter working);
- a done row the prescription does not have (a swap) is appended after them;
- a session marked done without logged rows keeps the prescription.

The untested path (default kwargs: resolver for untested athletes,
``body_part_picker``, ``scripts/migrate_archive_weekplans.py``) is unchanged
bit for bit. Synthetic data only.
"""

from __future__ import annotations

from copy import deepcopy

from backend.engine.resolve_session import load_recent_exercise_ids

REF = "2026-06-26"          # Friday; current week Monday 2026-06-22
MON = "2026-06-15"          # previous week


def _inst(eid: str, template: str = "core_standard") -> dict:
    return {"exercise_id": eid, "source": {"template_id": template, "block_id": "b"}}


def _state(sessions: list) -> dict:
    return {"week_plans": {MON: {"start_date": MON, "weeks": [{"phase": "base", "days": [
        {"date": MON, "weekday": "mon", "sessions": sessions},
    ]}]}}}


def _sess(instances: list, actual: list | None = None, *, sid: str = "strength_long",
          status: str = "done", **extra) -> dict:
    s = {"session_id": sid, "slot": "evening", "status": status,
         "resolved": {"resolved_session": {"exercise_instances": instances}}, **extra}
    if actual is not None:
        s["actual_exercises"] = actual
    return s


def _tested(state: dict) -> list:
    return load_recent_exercise_ids(None, user_state=state, reference_date=REF,
                                    exclude_test_instances=True, include_custom=True, cap=None)


def _untested(state: dict) -> list:
    return load_recent_exercise_ids(None, user_state=state, reference_date=REF)


PRESCRIBED = [_inst("general_pulse_raise", "warmup_climbing"), _inst("pushup"),
              _inst("front_lever_tuck"), _inst("shoulder_car", "antagonist_prehab"),
              _inst("cooldown_hip_pigeon", "cooldown_stretch")]
LOGGED = [
    {"exercise_id": "general_pulse_raise", "completed": True},                       # Done, no set timer
    {"exercise_id": "pushup", "completed": True, "completed_sets": 3},
    {"exercise_id": "front_lever_tuck", "feedback_label": "skipped"},                # skipped
    {"exercise_id": "shoulder_car", "completed": False, "completed_sets": 1,
     "prescribed_sets": 3},                                                           # short of the dose
    {"exercise_id": "cooldown_hip_pigeon", "completed": True, "completed_sets": 0},  # explicit 0 sets
]


def test_tested_path_counts_only_done_rows_in_prescription_order():
    st = _state([_sess(PRESCRIBED, LOGGED)])
    assert _tested(st) == ["general_pulse_raise", "pushup"]


def test_untested_path_keeps_the_prescription_bit_for_bit():
    st = _state([_sess(PRESCRIBED, LOGGED)])
    pre = [i["exercise_id"] for i in PRESCRIBED]
    assert _untested(st) == pre
    # Same answer as the session without any logged row (what it read before B430).
    assert _untested(_state([_sess(PRESCRIBED)])) == pre


def test_done_without_logged_rows_keeps_the_prescription():
    st = _state([_sess(PRESCRIBED)])
    assert _tested(st) == [i["exercise_id"] for i in PRESCRIBED]
    st = _state([_sess(PRESCRIBED, [])])          # empty list = no log
    assert _tested(st) == [i["exercise_id"] for i in PRESCRIBED]


def test_a_completed_false_row_that_reached_the_dose_counts():
    logged = [{"exercise_id": "shoulder_car", "completed": False, "completed_sets": 3}]
    st = _state([_sess([_inst("pushup"), _inst("shoulder_car", "antagonist_prehab")], logged)])
    # Dose = the planned twin's sets when the row carries none: the instance has none → not done.
    assert _tested(st) == []
    insts = [_inst("pushup"), dict(_inst("shoulder_car", "antagonist_prehab"), prescription={"sets": 3})]
    assert _tested(_state([_sess(insts, logged)])) == ["shoulder_car"]


def test_a_swapped_exercise_is_appended_after_the_prescribed_ones():
    logged = [{"exercise_id": "ring_pushup", "completed": True, "completed_sets": 3},
              {"exercise_id": "front_lever_tuck", "completed": True, "completed_sets": 3}]
    st = _state([_sess([_inst("pushup"), _inst("front_lever_tuck")], logged)])
    assert _tested(st) == ["front_lever_tuck", "ring_pushup"]


def test_duplicate_ids_are_matched_one_to_one():
    insts = [_inst("route_redpoint_attempt"), _inst("route_redpoint_attempt"), _inst("pushup")]
    one = [{"exercise_id": "route_redpoint_attempt", "completed": True},
           {"exercise_id": "route_redpoint_attempt", "feedback_label": "skipped"},
           {"exercise_id": "pushup", "feedback_label": "skipped"}]
    assert _tested(_state([_sess(insts, one)])) == ["route_redpoint_attempt"]
    two = [{"exercise_id": "route_redpoint_attempt", "completed": True},
           {"exercise_id": "route_redpoint_attempt", "completed": True}]
    assert _tested(_state([_sess(insts, two)])) == ["route_redpoint_attempt", "route_redpoint_attempt"]


def test_test_session_keeps_only_done_warmup_rows():
    insts = [_inst("general_pulse_raise", "warmup_climbing"), _inst("dynamic_mobility_flow", "warmup_climbing"),
             _inst("max_hang_7s", "test_max_hang"), _inst("cooldown_hip_pigeon", "cooldown_stretch")]
    logged = [{"exercise_id": "general_pulse_raise", "completed": True},
              {"exercise_id": "dynamic_mobility_flow", "feedback_label": "skipped"},
              {"exercise_id": "max_hang_7s", "completed": True, "completed_sets": 3},
              {"exercise_id": "cooldown_hip_pigeon", "completed": True},
              {"exercise_id": "pushup", "completed": True, "completed_sets": 2}]   # unplanned, no source
    st = _state([_sess(insts, logged, sid="test_max_hang_5s")])
    # The test main and the unplanned row (no warm-up template to read) stay out, like before.
    assert _tested(st) == ["general_pulse_raise", "cooldown_hip_pigeon"]


def test_custom_sessions_and_other_statuses_are_unchanged():
    custom = {"session_id": "custom_abc", "slot": "lunch", "status": "done", "is_custom": True,
              "exercises": [{"exercise_id": "weighted_pullup"}, {"exercise_id": "core_hollow_hold"}],
              "actual_exercises": [{"exercise_id": "weighted_pullup", "completed_sets": 3},
                                   {"exercise_id": "core_hollow_hold", "completed": True}]}   # player: no set
    planned = _sess(PRESCRIBED, LOGGED, status="planned")
    skipped = _sess(PRESCRIBED, LOGGED, status="skipped")
    assert _tested(_state([custom, planned, skipped])) == ["weighted_pullup"]


def test_deterministic_and_the_state_is_not_touched():
    st = _state([_sess(PRESCRIBED, LOGGED)])
    snap = deepcopy(st)
    assert _tested(st) == _tested(st)
    assert st == snap

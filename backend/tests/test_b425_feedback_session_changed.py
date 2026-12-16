"""B425 — INBOX-2026-11-09: the player kept the copy of the session it was
started with. At 12:48 the coach swapped ``dumbbell_bench_press`` for
``bench_press`` in the lunch (remove-exercise + add-exercise, rev 9→11); the
player, open since 12:43, saved ``dumbbell_bench_press`` at 70 kg (barbell,
total) and ``working_loads.dumbbell_bench_press`` went from 34 to 70 per
dumbbell.

Server side: an exercise logged on a session whose plan no longer has it is
kept in the history (feedback_log, actual_exercises) but never moves a working
load. The plan "as it is now" is the union of every copy the server holds (the
resolution GET served before this request's done, the stored ``resolved``, the
flat ``exercises`` of a custom, the custom definition as a last resort) —
never what was logged. Nothing known about the session = nothing checked.
"""

from __future__ import annotations

import shutil
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import deps
from backend.api.main import app
from backend.api.routers import feedback as feedback_router

client = TestClient(app)

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_STATE_PATH = REPO_ROOT / "backend" / "tests" / "fixtures" / "test_user_state.json"
MON = "2026-03-16"
TUE = "2026-03-17"
WED = "2026-03-18"

# The lunch after the coach's swap: an engine session edited by hand keeps its
# resolution (session.py marks it _user_edited).
EDITED_LUNCH = {
    "session_id": "upper_push_arms_lunch", "slot": "lunch", "location": "gym",
    "_user_edited": True,
    "resolved": {"resolution_status": "success", "resolved_session": {"exercise_instances": [
        {"exercise_id": "general_pulse_raise"},
        {"exercise_id": "bench_press", "prescription": {"sets": 4, "reps": 6}},
    ]}},
}
CUSTOM_LUNCH = {
    "session_id": "custom_cs_9f27d87a", "slot": "lunch", "is_custom": True, "name": "Gambe",
    "exercises": [{"exercise_id": "goblet_squat", "sets": 3, "reps": 8}],
}
PENDING_EVENING = {"session_id": "strength_long", "slot": "evening", "location": "gym"}


def _plan() -> dict:
    return {
        "start_date": MON,
        "plan_revision": 9,
        "weeks": [{"phase": "base", "days": [
            {"date": MON, "weekday": "mon", "sessions": []},
            {"date": TUE, "weekday": "tue", "sessions": [deepcopy(EDITED_LUNCH), deepcopy(PENDING_EVENING)]},
            {"date": WED, "weekday": "wed", "sessions": [deepcopy(CUSTOM_LUNCH)]},
        ]}],
    }


def _wl(exercise_id: str, kg: float) -> dict:
    return {"exercise_id": exercise_id, "last_external_load_kg": kg, "next_external_load_kg": kg,
            "updated_at": "2026-03-10"}


@pytest.fixture(autouse=True)
def isolate_state(tmp_path, monkeypatch):
    tmp_state = tmp_path / "user_state.json"
    shutil.copy2(REAL_STATE_PATH, tmp_state)
    from backend.engine import storage
    monkeypatch.setattr(storage, "STATE_PATH", tmp_state)
    monkeypatch.setattr(deps, "STATE_PATH", tmp_state)
    state = deps.load_state(None)
    wp = _plan()
    state["current_week_plan"] = deepcopy(wp)
    state["week_plans"] = {MON: deepcopy(wp)}
    state["custom_sessions"] = [{"id": "cs_9f27d87a", "name": "Gambe",
                                 "exercises": [{"exercise_id": "goblet_squat", "sets": 3, "reps": 8}]}]
    state.setdefault("working_loads", {})["entries"] = [
        _wl("dumbbell_bench_press", 34.0), _wl("bench_press", 75.0),
        _wl("goblet_squat", 24.0), _wl("back_squat", 80.0),
        _wl("barbell_row", 60.0), _wl("dumbbell_row", 30.0),
    ]
    deps.save_state(state, None)
    yield tmp_state


def _loads() -> dict:
    return {e["exercise_id"]: e for e in deps.load_state(None)["working_loads"]["entries"]}


def _item(eid: str, kg: float, label: str = "easy") -> dict:
    return {"exercise_id": eid, "completed": True, "feedback_label": label,
            "completed_sets": 4, "prescribed_sets": 4, "completed_reps": 6, "prescribed_reps": 6,
            "used_external_load_kg": kg}


def _post(sid: str, items: list, day: str = TUE):
    return client.post("/api/feedback", json={
        "log_entry": {"date": day, "session_id": sid, "session_duration_seconds": 2400,
                      "actual": {"exercise_feedback_v1": items}},
        "status": "done",
    })


def _session(sid: str, day: str = TUE) -> dict:
    for d in deps.load_state(None)["current_week_plan"]["weeks"][0]["days"]:
        if d["date"] == day:
            return next(s for s in d["sessions"] if s["session_id"] == sid)
    raise AssertionError("day not found")


# ---------------------------------------------------------------------------
# The 09/11 case
# ---------------------------------------------------------------------------

def test_the_0911_dumbbell_bench_never_moves_its_load(isolate_state):
    before = _loads()["dumbbell_bench_press"]
    r = _post("upper_push_arms_lunch", [_item("dumbbell_bench_press", 70)])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stale_exercises"] == [{"exercise_id": "dumbbell_bench_press", "name": "Dumbbell Bench Press"}]
    assert body["warning"] == "Exercise IDs not found in current session plan: ['dumbbell_bench_press']"
    # The load did not move: no 70 per dumbbell.
    assert _loads()["dumbbell_bench_press"] == before
    # The history keeps what was done: session done, the row in actual and in the log.
    sess = _session("upper_push_arms_lunch")
    assert sess["status"] == "done"
    assert [a["exercise_id"] for a in sess["actual_exercises"]] == ["dumbbell_bench_press"]
    last = deps.load_state(None)["feedback_log"][-1]
    assert "dumbbell_bench_press" in str(last)


def test_the_exercises_still_in_the_session_move_as_before(isolate_state):
    r = _post("upper_push_arms_lunch", [_item("dumbbell_bench_press", 70), _item("bench_press", 75)])
    assert r.status_code == 200, r.text
    assert [s["exercise_id"] for s in r.json()["stale_exercises"]] == ["dumbbell_bench_press"]
    loads = _loads()
    assert loads["dumbbell_bench_press"]["next_external_load_kg"] == 34.0
    # bench_press: all sets, "easy" → B409 steps it up from the 75 used.
    assert loads["bench_press"]["next_external_load_kg"] > 75.0


def test_a_session_unchanged_answers_as_before(isolate_state):
    r = _post("upper_push_arms_lunch", [_item("bench_press", 75)])
    assert r.status_code == 200, r.text
    assert "stale_exercises" not in r.json()
    assert "warning" not in r.json()


def test_a_resent_log_does_not_whitelist_itself(isolate_state):
    """The /today flow (or the replay) sends the log of a session already done:
    its actual_exercises hold the stale row, which still is not the plan."""
    assert _post("upper_push_arms_lunch", [_item("dumbbell_bench_press", 70)]).status_code == 200
    r = _post("upper_push_arms_lunch", [_item("dumbbell_bench_press", 70)])
    assert r.status_code == 200, r.text
    assert [s["exercise_id"] for s in r.json()["stale_exercises"]] == ["dumbbell_bench_press"]
    assert _loads()["dumbbell_bench_press"]["next_external_load_kg"] == 34.0


# ---------------------------------------------------------------------------
# Custom sessions and pending engine sessions
# ---------------------------------------------------------------------------

def test_a_custom_session_is_checked_against_its_slot(isolate_state):
    r = _post("custom_cs_9f27d87a", [_item("goblet_squat", 24), _item("back_squat", 100)], day=WED)
    assert r.status_code == 200, r.text
    assert [s["exercise_id"] for s in r.json()["stale_exercises"]] == ["back_squat"]
    assert _loads()["back_squat"]["next_external_load_kg"] == 80.0


def test_a_pending_engine_session_is_checked_against_the_resolution_gets_served(isolate_state, monkeypatch):
    """A pending engine session is stored without ``resolved``: what counts is
    the resolution GET served before this request's done (B413 D2 freeze)."""
    monkeypatch.setattr(feedback_router, "compute_played_resolved", lambda *a, **k: {
        (TUE, "evening", "strength_long"): {"resolved_session": {"exercise_instances": [
            {"exercise_id": "barbell_row"}]}},
    })
    r = _post("strength_long", [_item("barbell_row", 60), _item("dumbbell_row", 60)])
    assert r.status_code == 200, r.text
    assert [s["exercise_id"] for s in r.json()["stale_exercises"]] == ["dumbbell_row"]
    assert _loads()["dumbbell_row"]["next_external_load_kg"] == 30.0


def test_nothing_known_about_the_session_checks_nothing(isolate_state, monkeypatch):
    """The freeze failed (fail-soft, ``{}``) and the stored session has no
    exercises: no check — the save goes through as before B425."""
    monkeypatch.setattr(feedback_router, "compute_played_resolved", lambda *a, **k: {})
    r = _post("strength_long", [_item("dumbbell_row", 34)])
    assert r.status_code == 200, r.text
    assert "stale_exercises" not in r.json()
    assert _loads()["dumbbell_row"]["next_external_load_kg"] != 30.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def test_session_exercise_ids_is_the_union_of_every_copy():
    state = {"current_week_plan": _plan(), "week_plans": {MON: _plan()}, "custom_sessions": []}
    frozen = {(TUE, "evening", "strength_long"): {"resolved_session": {"exercise_instances": [
        {"exercise_id": "barbell_row"}]}}}
    assert feedback_router.session_exercise_ids(state, TUE, "upper_push_arms_lunch") == {
        "general_pulse_raise", "bench_press"}
    assert feedback_router.session_exercise_ids(state, TUE, "strength_long", frozen) == {"barbell_row"}
    assert feedback_router.session_exercise_ids(state, TUE, "strength_long") == set()
    assert feedback_router.session_exercise_ids(state, WED, "custom_cs_9f27d87a") == {"goblet_squat"}


def test_the_custom_definition_counts_only_when_the_slot_has_nothing():
    plan = _plan()
    plan["weeks"][0]["days"][2]["sessions"][0]["exercises"] = []
    state = {"current_week_plan": plan, "week_plans": {},
             "custom_sessions": [{"id": "cs_9f27d87a", "exercises": [{"exercise_id": "back_squat"}]}]}
    assert feedback_router.session_exercise_ids(state, WED, "custom_cs_9f27d87a") == {"back_squat"}


def test_stale_ids_keep_order_without_duplicates_and_nothing_for_an_unknown_session():
    entry = {"actual": {"exercise_feedback_v1": [
        {"exercise_id": "b"}, {"exercise_id": "a"}, {"exercise_id": "b"}, {"exercise_id": "ok"}, {}]}}
    assert feedback_router.stale_feedback_ids(entry, {"ok"}) == ["b", "a"]
    assert feedback_router.stale_feedback_ids(entry, set()) == []


def test_without_exercises_copies_and_keeps_the_same_items():
    keep = {"exercise_id": "ok"}
    entry = {"date": TUE, "actual": {"exercise_feedback_v1": [{"exercise_id": "x"}, keep], "other": 1}}
    snapshot = deepcopy(entry)
    out = feedback_router.without_exercises(entry, ["x"])
    assert out["actual"]["exercise_feedback_v1"] == [keep]
    assert out["actual"]["exercise_feedback_v1"][0] is keep
    assert out["actual"]["other"] == 1 and out["date"] == TUE
    assert entry == snapshot

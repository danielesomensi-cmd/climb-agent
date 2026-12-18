"""A340 — what the read tools say, on fixed endpoint answers (golden), and the
6 000-character budget (R7)."""
from __future__ import annotations

import json

import pytest

from backend.connector import projections as V
from backend.connector.context import _account

ACCOUNT = _account({
    "equipment": {"home": ["hangboard"], "gyms": [{"gym_id": "g1", "name": "Wall", "equipment": ["spraywall"]}]},
    "custom_sessions": [{"id": "cs_1", "name": "My legs"}],
    "feedback_log": [{"date": "2026-03-02", "session_id": "core_training", "difficulty": "ok",
                      "exercise_feedback": {"a": "ok", "b": "hard", "c": "ok"}},
                     {"date": "2026-03-03", "session_id": "x", "difficulty": "easy"}],
})

EXERCISES = [
    {"exercise_id": "warm", "name": "Warm-up", "prescription": {"sets": 1, "work_seconds": 300, "notes": "Easy."}},
    {"exercise_id": "hang", "name": "Max hang",
     "suggested": {"suggested_external_load_kg": 32.0, "suggested_total_load_kg": 110.0},
     "prescription": {"sets": 3, "work_seconds": 7, "rest_between_sets_seconds": 180}},
    {"exercise_id": "routes", "name": "Routes", "suggested": {"suggested_grade": "6C+"},
     "overrides": {"notes": {"value": "no hesitation"}}, "prescription": {"sets": 4, "reps": 1, "notes": "catalog"}},
    {"exercise_id": "limit", "name": "Limit", "suggested": {"suggested_boulder_target": {"target_grade": "7B"}},
     "prescription": {"sets": 5}},
]
DONE = {"slot": "evening", "session_id": "core_training", "name": "Core", "status": "done", "location": "gym",
        "gym_id": "g1", "tags": {"hard": True}, "session_duration_seconds": 2700, "feedback_summary": "ok",
        "resolved": {"resolved_session": {"exercise_instances": EXERCISES}},
        "actual_exercises": [{"exercise_id": "hang", "completed": True, "completed_sets": 3,
                              "used_external_load_kg": 30, "feedback_label": "hard", "notes": "left skin"},
                             {"exercise_id": "limit", "completed": False}]}
STUB = {"slot": "lunch", "session_id": "regeneration_easy", "status": "skipped", "location": "home",
        "skipped_session_id": "custom_cs_1", "skipped_tags": {"finger": True},
        "skipped_original": {"slot": "lunch", "session_id": "custom_cs_1", "is_custom": True, "name": "My legs",
                             "location": "home", "target_duration_min": 50}}
PLAN = {"start_date": "2026-03-02", "plan_revision": 7, "weeks": [{"days": [
    {"date": "2026-03-02", "weekday": "mon", "sessions": [DONE, STUB]},
    {"date": "2026-03-03", "weekday": "tue", "sessions": [], "outdoor_spot_name": "Crag", "outdoor_discipline": "lead",
     "outdoor_slot": "morning"},
    {"date": "2026-03-04", "weekday": "wed", "sessions": [],
     "other_activities": [{"name": "Yoga", "slot": "evening", "load": 10}]},
]}]}


def test_week():
    answer = {"week_plan": PLAN, "week_num": 3, "phase_id": "base",
              "guard_warnings": [{"code": "x", "message": "Two hard days."}, {"code": "y", "message": "Two hard days."}]}
    assert json.loads(V.week(answer, ACCOUNT, "2026-03-03")) == {
        "today": "2026-03-03", "start_date": "2026-03-02", "cycle_week": 3, "phase": "base",
        "days": [
            {"date": "2026-03-02", "day": "mon", "sessions": [
                {"slot": "evening", "session_ref": "core_training", "name": "Core", "status": "done", "minutes": 45,
                 "hard": True, "place": "Wall"},
                {"slot": "lunch", "session_ref": "custom_cs_1", "name": "My legs", "status": "skipped",
                 "custom": True, "minutes": 50, "finger": True, "place": "home"}]},
            {"date": "2026-03-03", "day": "tue",
             "outdoor": {"spot": "Crag", "discipline": "lead", "slot": "morning", "status": "planned"}},
            {"date": "2026-03-04", "day": "wed", "other_activities": [{"name": "Yoga", "slot": "evening"}]},
        ],
        "warnings": ["Two hard days."],
        "app_url": "https://climbagent.app/week",
    }


def test_session():
    assert json.loads(V.session("2026-03-02", DONE, ACCOUNT, "2026-03-04")) == {
        "date": "2026-03-02", "slot": "evening", "session_ref": "core_training", "name": "Core", "status": "done",
        "minutes": 45, "hard": True, "place": "Wall", "feedback": "ok",
        "exercises": [
            {"position": 1, "exercise_id": "warm", "name": "Warm-up", "dose": "1 x 5 min", "note": "Easy."},
            {"position": 2, "exercise_id": "hang", "name": "Max hang", "dose": "3 x 7 s", "load": "+32 kg (110 kg with bodyweight)",
             "rest_s": 180, "done": {"sets": 3, "kg": 30, "felt": "hard", "athlete_note": "left skin"}},
            {"position": 3, "exercise_id": "routes", "name": "Routes", "dose": "4 x 1", "grade": "6C+",
             "note": "no hesitation"},
            {"position": 4, "exercise_id": "limit", "name": "Limit", "dose": "5 sets", "grade": "7B",
             "done": {"completed": "no"}},
        ],
        "app_url": "https://climbagent.app/today",
    }


def test_history():
    report = {"days": [
        {"date": "2026-03-01", "sessions": [{"session_id": "old", "name": "Old", "status": "done"}]},
        {"date": "2026-03-02", "sessions": [
            {"session_id": "core_training", "name": "Core", "status": "done", "slot": "evening",
             "estimated_load_score": 40},
            {"session_id": "y", "name": "Yes", "status": "skipped"}]},
        {"date": "2026-03-03", "sessions": [{"session_id": "z", "name": "Missed", "status": "planned"}]},
        {"date": "2026-03-04", "sessions": [{"session_id": "z", "name": "Tonight", "status": "planned"}]},
    ]}
    routes = [{"grade": "6a", "attempts": [{"result": "sent", "style": "lead"}]}]
    out = json.loads(V.history([report], [{"date": "2026-03-03", "spot_name": "Crag", "discipline": "lead",
                                           "routes": routes, "load_score": 55}], ACCOUNT,
                               since="2026-03-02", today="2026-03-04"))
    assert out["days"] == [
        {"date": "2026-03-03", "not_logged": ["Missed"]},
        {"date": "2026-03-02", "done": [{"name": "Core", "slot": "evening", "load_score": 40, "felt": "2 ok, 1 hard"}],
         "skipped": ["Yes"]},
    ]
    assert out["outdoor"][0]["crag"] == "Crag" and out["outdoor"][0]["routes"] == 1


def test_before_and_after_are_compared_in_slot_order():
    moved = json.loads(json.dumps(PLAN))
    moved["weeks"][0]["days"][0]["sessions"].reverse()
    assert V.changed_days(PLAN, moved, ACCOUNT) == []


def test_a_changed_day_shows_everything_that_is_on_it():
    crag, yoga = PLAN["weeks"][0]["days"][1:]
    assert V.day_lines(crag, ACCOUNT) == ["morning: outdoor climbing, Crag [planned]"]
    assert V.day_lines(yoga, ACCOUNT) == ["evening: Yoga"]


@pytest.mark.parametrize("size", [0, 3, 60, 400])
def test_budget(size):
    rows = [{"date": f"d{i}", "text": "x" * 90} for i in range(size)]
    text = V.render({"a": 1, "days": rows, "warnings": ["w" * 200] * 5}, cut=("warnings", "days"))
    out = json.loads(text)
    assert len(text) <= V.MAX_CHARS
    assert out.get("truncated", False) is (size > 50)
    assert out["days"] == rows[:len(out["days"])]


def test_a_long_session_keeps_its_exercises_and_shortens_the_notes():
    rows = [{**EXERCISES[0], "prescription": {"sets": 1, "work_seconds": 60, "notes": "n" * 400}}] * 25
    text = V.session("2026-03-02", {**DONE, "actual_exercises": [],
                                    "resolved": {"resolved_session": {"exercise_instances": rows}}}, ACCOUNT, "2026-03-02")
    assert len(text) <= V.MAX_CHARS and len(json.loads(text)["exercises"]) == 25

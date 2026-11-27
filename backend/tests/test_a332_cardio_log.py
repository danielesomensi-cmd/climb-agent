"""A332 — treadmill settings log (incline / speed), record-only.

The catalog says which settings a cardio row asks for (`attributes.cardio_log`),
the feedback item carries them (`cardio`), they are stored with the session's
own actuals and "last time" is a read over those rows (hot weeks + archive).
The engine never reads them: working loads, ladders and the plan do not move.
"""

from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import deps
from backend.api.main import app
from backend.api.routers.custom_session import enrich_custom_sessions_for_play
from backend.engine import cardio_log
from backend.engine import measured_feedback as mf
from backend.engine.resolve_session import resolve_session

client = TestClient(app)

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_STATE_PATH = REPO_ROOT / "backend" / "tests" / "fixtures" / "test_user_state.json"
HIIT = "treadmill_hiit_4x4"
WALK = "treadmill_incline_walk"
LOGGED = {
    HIIT: ["incline_pct", "speed_kmh", "recovery_speed_kmh"],
    WALK: ["incline_pct", "speed_kmh"],
}


def _catalog():
    with open(REPO_ROOT / "backend/catalog/exercises/v1/exercises.json", encoding="utf-8") as f:
        return {e["id"]: e for e in json.load(f)["exercises"]}


@pytest.fixture
def isolated_state(tmp_path, monkeypatch):
    tmp_state = tmp_path / "user_state.json"
    if REAL_STATE_PATH.exists():
        shutil.copy2(REAL_STATE_PATH, tmp_state)
    else:
        tmp_state.write_text(json.dumps(deps.EMPTY_TEMPLATE, indent=2))
    from backend.engine import storage
    monkeypatch.setattr(storage, "STATE_PATH", tmp_state)
    monkeypatch.setattr(deps, "STATE_PATH", tmp_state)
    yield tmp_state


def _week(monday, days):
    """`days`: [(date, [session, …])]."""
    return {"start_date": monday, "weeks": [{"phase": "base", "days": [
        {"date": d, "sessions": sessions} for d, sessions in days
    ]}]}


def _done(sid, items, **extra):
    return {"session_id": sid, "slot": "lunch", "status": "done", "actual_exercises": items, **extra}


# --- catalog -----------------------------------------------------------------

def test_catalog_declares_known_fields_only_on_the_treadmill_rows():
    cat = _catalog()
    declared = {i: cardio_log.log_fields(e) for i, e in cat.items() if cardio_log.log_fields(e)}
    assert declared == LOGGED
    for ex_id in LOGGED:
        # No unknown name hides in the raw catalog list either.
        assert cat[ex_id]["attributes"]["cardio_log"] == LOGGED[ex_id]
        # The settings are the knobs of a heart-rate paced row.
        assert cat[ex_id].get("hr_target")


def test_log_fields_ignores_unknown_and_malformed():
    assert cardio_log.log_fields({"attributes": {"cardio_log": ["speed_kmh", "watts", "speed_kmh", 3]}}) == ["speed_kmh"]
    assert cardio_log.log_fields({"attributes": {"cardio_log": "speed_kmh"}}) == []
    assert cardio_log.log_fields({}) == []
    assert cardio_log.log_fields(None) == []


# --- pass-through to the players ---------------------------------------------

def test_resolved_engine_session_carries_the_fields_in_attributes():
    with open(REAL_STATE_PATH) as f:
        us = deepcopy(json.load(f))
    us.setdefault("context", {}).update({"location": "gym", "gym_id": None})
    us.setdefault("equipment", {}).setdefault("gyms", [])
    for g in us["equipment"]["gyms"]:
        g.setdefault("equipment", []).append("treadmill")
    us["equipment"].setdefault("home", []).append("treadmill")
    out = resolve_session(
        repo_root=str(REPO_ROOT),
        session_path="backend/catalog/sessions/v1/treadmill_hiit_4x4.json",
        templates_dir="backend/catalog/templates",
        exercises_path="backend/catalog/exercises/v1/exercises.json",
        out_path="",
        user_state_override=us,
        write_output=False,
    )
    insts = out["resolved_session"]["exercise_instances"]
    hiit = [i for i in insts if i["exercise_id"] == HIIT]
    assert hiit, [i["exercise_id"] for i in insts]
    assert hiit[0]["attributes"]["cardio_log"] == LOGGED[HIIT]
    assert all("cardio_log" not in (i.get("attributes") or {}) for i in insts if i["exercise_id"] != HIIT)


def test_custom_read_backfills_the_fields_and_drops_a_stale_copy():
    stored = [{"id": "cs_hiit", "exercises": [
        {"exercise_id": HIIT, "sets": 4, "work_seconds": 240, "cues": ["stored"]},
        {"exercise_id": "single_leg_calf_raise", "sets": 3, "reps": 10, "cues": ["c"], "cardio_log": ["speed_kmh"]},
    ]}]
    out = enrich_custom_sessions_for_play(stored)[0]["exercises"]
    assert out[0]["cardio_log"] == LOGGED[HIIT]
    assert "cardio_log" not in out[1]


def test_week_read_backfills_unplayed_custom_slot_only():
    from backend.api.routers.week import _with_custom_anchored_loads

    row = {"exercise_id": WALK, "sets": 1, "work_seconds": 1800}
    plan = {"weeks": [{"days": [{"date": "2026-11-23", "sessions": [
        {"session_id": "custom_cs_a", "is_custom": True, "status": "planned", "exercises": [dict(row)]},
        {"session_id": "custom_cs_b", "is_custom": True, "status": "done", "exercises": [dict(row)]},
    ]}]}]}
    sessions = _with_custom_anchored_loads(plan, {})["weeks"][0]["days"][0]["sessions"]
    assert sessions[0]["exercises"][0]["cardio_log"] == LOGGED[WALK]
    # Done sessions are returned exactly as stored; the stored plan is untouched.
    assert "cardio_log" not in sessions[1]["exercises"][0]
    assert "cardio_log" not in plan["weeks"][0]["days"][0]["sessions"][0]["exercises"][0]


# --- sanitisation ------------------------------------------------------------

def test_clean_values_keeps_valid_settings_rounded():
    assert cardio_log.clean_values({"incline_pct": "6", "speed_kmh": 10.54, "recovery_speed_kmh": 7}) == {
        "incline_pct": 6.0, "speed_kmh": 10.5, "recovery_speed_kmh": 7.0,
    }
    # Flat running is a real setting; a belt that does not move is not.
    assert cardio_log.clean_values({"incline_pct": 0, "speed_kmh": 0}) == {"incline_pct": 0.0}
    assert cardio_log.clean_values({"incline_pct": 41, "speed_kmh": 31, "watts": 200}) == {}
    assert cardio_log.clean_values({"incline_pct": True, "speed_kmh": None, "recovery_speed_kmh": "x"}) == {}
    assert cardio_log.clean_values({"speed_kmh": float("nan")}) == {}
    assert cardio_log.clean_values([6, 10]) == {}


def test_sanitize_log_entry_cleans_the_cardio_object():
    entry = {"date": "2026-11-27", "session_id": HIIT, "feedback_contract": 2, "actual": {"exercise_feedback_v1": [
        {"exercise_id": HIIT, "completed": True, "cardio": {"incline_pct": 6, "speed_kmh": 99, "watts": 3}},
        {"exercise_id": WALK, "completed": True, "cardio": {"incline_pct": -2}},
        {"exercise_id": "ab_wheel_rollout", "completed": True, "cardio": "6% 10.5"},
        {"exercise_id": "plank", "completed": True, "cardio": None},
    ]}}
    warnings = mf.sanitize_log_entry(entry)
    a, b, c, d = entry["actual"]["exercise_feedback_v1"]
    assert a["cardio"] == {"incline_pct": 6.0}
    assert "cardio" not in b and "cardio" not in c and "cardio" not in d
    assert len(warnings) == 4  # speed 99, watts, incline -2, the string


# --- last settings (pure) ----------------------------------------------------

def test_last_settings_takes_the_most_recent_done_session():
    state = {"week_plans": {
        "2026-11-09": _week("2026-11-09", [("2026-11-13", [_done(HIIT, [
            {"exercise_id": HIIT, "completed": True, "cardio": {"incline_pct": 5, "speed_kmh": 10}},
        ])])]),
        "2026-11-16": _week("2026-11-16", [
            ("2026-11-18", [_done("treadmill_zone2_cardio", [
                {"exercise_id": WALK, "completed": True, "cardio": {"incline_pct": 10, "speed_kmh": 5.2}},
            ])]),
            ("2026-11-20", [_done(HIIT, [
                {"exercise_id": HIIT, "completed": True,
                 "cardio": {"incline_pct": 6, "speed_kmh": 10.5, "recovery_speed_kmh": 7}},
            ])]),
        ]),
    }}
    assert cardio_log.last_settings(state, [HIIT, WALK, "plank"]) == {
        HIIT: {"date": "2026-11-20", "incline_pct": 6.0, "speed_kmh": 10.5, "recovery_speed_kmh": 7.0},
        WALK: {"date": "2026-11-18", "incline_pct": 10.0, "speed_kmh": 5.2},
    }
    assert cardio_log.last_settings(state, []) == {}


def test_last_settings_skips_what_is_not_a_record():
    state = {"week_plans": {"2026-11-16": _week("2026-11-16", [
        ("2026-11-17", [_done(HIIT, [
            {"exercise_id": HIIT, "completed": True, "cardio": {"incline_pct": 4, "speed_kmh": 9}},
        ])]),
        # Skipped row, a planned session, a done row with nothing logged, garbage.
        ("2026-11-18", [_done(HIIT, [{"exercise_id": HIIT, "completed": False, "cardio": {"speed_kmh": 12}}])]),
        ("2026-11-19", [{"session_id": HIIT, "status": "planned",
                         "actual_exercises": [{"exercise_id": HIIT, "cardio": {"speed_kmh": 13}}]}]),
        ("2026-11-20", [_done(HIIT, [{"exercise_id": HIIT, "completed": True, "feedback_label": "hard"}])]),
        ("2026-11-21", [_done(HIIT, [{"exercise_id": HIIT, "completed": True, "cardio": {"speed_kmh": 99}}, "x"])]),
    ])}}
    assert cardio_log.last_settings(state, [HIIT]) == {
        HIIT: {"date": "2026-11-17", "incline_pct": 4.0, "speed_kmh": 9.0},
    }


def test_last_settings_reads_the_archive_when_given():
    archived = {"2026-09-07": _week("2026-09-07", [("2026-09-11", [_done(HIIT, [
        {"exercise_id": HIIT, "completed": True, "cardio": {"incline_pct": 4, "speed_kmh": 9.5}},
    ])])])}
    assert cardio_log.last_settings({}, [HIIT]) == {}
    assert cardio_log.last_settings({}, [HIIT], archived) == {
        HIIT: {"date": "2026-09-11", "incline_pct": 4.0, "speed_kmh": 9.5},
    }


# --- API ---------------------------------------------------------------------

def _seed_plan(date, sid, exercises):
    wp = {"start_date": date, "weeks": [{"phase": "base", "days": [{"date": date, "weekday": "mon", "sessions": [{
        "session_id": sid, "slot": "lunch",
        "resolved": {"resolved_session": {"exercise_instances": exercises}},
    }]}]}]}
    state = deps.load_state(None)
    state["current_week_plan"] = deepcopy(wp)
    state["week_plans"] = {date: deepcopy(wp)}
    state["session_completion_log"] = []
    state["feedback_log"] = []
    deps.save_state(state, None)


def test_feedback_stores_the_settings_and_the_endpoint_reads_them_back(isolated_state):
    date, sid = "2026-03-16", HIIT
    _seed_plan(date, sid, [
        {"exercise_id": HIIT, "load_model": "bodyweight_only", "prescription": {"sets": 4, "work_seconds": 240}},
        {"exercise_id": "ab_wheel_rollout", "load_model": "bodyweight_only", "prescription": {"sets": 3, "reps": 8}},
    ])
    before = deepcopy(deps.load_state(None).get("working_loads"))

    assert client.get("/api/cardio-log/last", params={"exercise_id": [HIIT]}).json() == {"last": {}}

    r = client.post("/api/feedback", json={"log_entry": {
        "date": date, "session_id": sid, "feedback_contract": 2,
        "actual": {"exercise_feedback_v1": [
            {"exercise_id": HIIT, "completed": True, "completed_sets": 4, "feedback_label": "hard",
             "cardio": {"incline_pct": 6, "speed_kmh": 10.5, "recovery_speed_kmh": 7, "speed_mph": 6.5}},
            {"exercise_id": "ab_wheel_rollout", "completed": True},
        ]},
    }, "status": "done"})
    assert r.status_code == 200, r.text

    state = deps.load_state(None)
    slot = state["week_plans"][date]["weeks"][0]["days"][0]["sessions"][0]
    stored = next(a for a in slot["actual_exercises"] if a["exercise_id"] == HIIT)
    assert stored["cardio"] == {"incline_pct": 6.0, "speed_kmh": 10.5, "recovery_speed_kmh": 7.0}
    # Record-only: the load memory is exactly what it was.
    assert state.get("working_loads") == before

    expected = {"date": date, "incline_pct": 6.0, "speed_kmh": 10.5, "recovery_speed_kmh": 7.0}
    assert client.get("/api/cardio-log/last", params={"exercise_id": [HIIT, "ab_wheel_rollout", "nope"]}).json() == {
        "last": {HIIT: expected},
    }
    # No id asked for → every exercise that logs settings.
    assert client.get("/api/cardio-log/last").json() == {"last": {HIIT: expected}}


def test_endpoint_falls_back_to_the_archive_only_for_what_is_missing(isolated_state, monkeypatch):
    from backend.api import ladder_archive
    from backend.api.routers import cardio_log as router_mod

    state = deps.load_state(None)
    state["current_week_plan"] = None
    state["week_plans"] = {"2026-11-16": _week("2026-11-16", [("2026-11-20", [_done(HIIT, [
        {"exercise_id": HIIT, "completed": True, "cardio": {"incline_pct": 6, "speed_kmh": 10.5}},
    ])])])}
    deps.save_state(state, None)
    calls = []

    def fake_read(user_id, start, end):
        calls.append((start, end))
        return {"2026-06-01": _week("2026-06-01", [("2026-06-03", [_done("treadmill_zone2_cardio", [
            {"exercise_id": WALK, "completed": True, "cardio": {"incline_pct": 9, "speed_kmh": 5}},
            # Older than the hot record: must not win.
            {"exercise_id": HIIT, "completed": True, "cardio": {"incline_pct": 1, "speed_kmh": 8}},
        ])])])}

    monkeypatch.setattr(ladder_archive, "read_range", fake_read)

    # Found in the hot weeks → the archive is not read at all.
    assert client.get("/api/cardio-log/last", params={"exercise_id": [HIIT]}).json()["last"][HIIT]["date"] == "2026-11-20"
    assert calls == []

    out = client.get("/api/cardio-log/last", params={"exercise_id": [HIIT, WALK]}).json()["last"]
    assert out[HIIT] == {"date": "2026-11-20", "incline_pct": 6.0, "speed_kmh": 10.5}
    assert out[WALK] == {"date": "2026-06-03", "incline_pct": 9.0, "speed_kmh": 5.0}
    assert len(calls) == 1 and calls[0][1] == ladder_archive.OPEN_END
    assert router_mod.LOOKBACK_DAYS == 365


def test_endpoint_survives_an_unreadable_archive(isolated_state, monkeypatch):
    from backend.api import ladder_archive

    def boom(*_a, **_k):
        raise RuntimeError("archive down")

    monkeypatch.setattr(ladder_archive, "read_range", boom)
    r = client.get("/api/cardio-log/last", params={"exercise_id": [WALK]})
    assert r.status_code == 200 and r.json() == {"last": {}}


def test_past_done_session_is_not_touched_by_a_later_log(isolated_state):
    """Past sessions are immutable: logging today's settings leaves last week's record as it was."""
    old = _week("2026-03-09", [("2026-03-13", [_done(HIIT, [
        {"exercise_id": HIIT, "completed": True, "cardio": {"incline_pct": 5, "speed_kmh": 10}},
    ])])])
    date, sid = "2026-03-16", HIIT
    _seed_plan(date, sid, [{"exercise_id": HIIT, "load_model": "bodyweight_only",
                            "prescription": {"sets": 4, "work_seconds": 240}}])
    state = deps.load_state(None)
    state["week_plans"]["2026-03-09"] = deepcopy(old)
    deps.save_state(state, None)

    r = client.post("/api/feedback", json={"log_entry": {
        "date": date, "session_id": sid, "feedback_contract": 2,
        "actual": {"exercise_feedback_v1": [
            {"exercise_id": HIIT, "completed": True, "completed_sets": 4, "cardio": {"incline_pct": 6, "speed_kmh": 11}},
        ]},
    }, "status": "done"})
    assert r.status_code == 200, r.text
    state = deps.load_state(None)
    assert state["week_plans"]["2026-03-09"] == old
    assert client.get("/api/cardio-log/last", params={"exercise_id": [HIIT]}).json()["last"][HIIT] == {
        "date": date, "incline_pct": 6.0, "speed_kmh": 11.0,
    }

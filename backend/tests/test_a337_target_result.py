"""A337 (D289-4 phase 2, option A) — the result of a row's target, record-only.

A row with a target (A336 ``session_note``: a coach target on a custom row, a
note pinned by hand on a planned row, A334) lets the athlete record «X of N»:
``target_result: {done, of}`` on the feedback item. The router cleans it
(invalid → key dropped with a warning, never a 4xx), it is stored with the
session's own actuals, and the athlete context reads it back for the coach
(same window as the A303 notes). Nothing in the engine reads it: progression,
closed loop and key sessions give the same output with or without it.

Synthetic data only.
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
from backend.engine import athlete_context as ac
from backend.engine import measured_feedback as mf
from backend.engine import target_result as tr
from backend.tests.test_a293_athlete_context import TODAY, _ctx, _sess, _set_day, _state

client = TestClient(app)

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_STATE_PATH = REPO_ROOT / "backend" / "tests" / "fixtures" / "test_user_state.json"
TAC = "three_attempt_comp"
TARGET = "6 blocchi un grado sopra il flash, max 3 tentativi"


# ---------------------------------------------------------------------------
# Sanitisation
# ---------------------------------------------------------------------------

def _entry(*items):
    return {"date": "2026-12-10", "session_id": "custom_cs_th", "feedback_contract": 2,
            "actual": {"exercise_feedback_v1": [dict(i) for i in items]}}


def _clean(raw):
    """(item after sanitize_log_entry, warnings)."""
    entry = _entry({"exercise_id": TAC, "completed": True, "target_result": raw})
    warnings = mf.sanitize_log_entry(entry)
    return entry["actual"]["exercise_feedback_v1"][0], warnings


class TestSanitize:
    def test_constants(self):
        assert tr.TARGET_RESULT_OF_MAX == 30 and tr.TARGET_RESULT_OF_MIN == 1
        assert tr.ITEM_KEY == "target_result"

    @pytest.mark.parametrize("raw", [
        {"done": 4, "of": 6},
        {"done": 0, "of": 6},      # nothing sent is a result
        {"done": 6, "of": 6},      # all of them
        {"done": 1, "of": 1},
        {"done": 30, "of": 30},
    ])
    def test_valid_is_kept_as_is(self, raw):
        item, warnings = _clean(raw)
        assert item["target_result"] == raw and warnings == []

    @pytest.mark.parametrize("raw", [
        {"done": 7, "of": 6},                 # done > of
        {"done": 0, "of": 0},                 # of = 0
        {"done": 3, "of": 31},                # of > 30
        {"done": -1, "of": 6},                # negative
        {"done": True, "of": 6},              # bool is not an integer
        {"done": 4, "of": True},
        {"done": 4.0, "of": 6},               # float
        {"done": 4, "of": 6.5},
        {"done": "4", "of": 6},               # string
        {"done": 4, "of": "6"},
        {"done": 4},                          # missing keys
        {"of": 6},
        {},
        {"done": None, "of": 6},
        [4, 6],                               # not an object
        "4/6",
        6,
        True,
    ])
    def test_invalid_drops_the_key_with_a_warning(self, raw):
        item, warnings = _clean(raw)
        assert "target_result" not in item
        assert len(warnings) == 1 and "target_result" in warnings[0]
        # The rest of the item is untouched.
        assert item["exercise_id"] == TAC and item["completed"] is True

    def test_extra_keys_are_dropped_and_the_result_kept(self):
        item, warnings = _clean({"done": 4, "of": 6, "grade": "7B", "metric": "sends"})
        assert item["target_result"] == {"done": 4, "of": 6}
        assert len(warnings) == 1 and "grade" in warnings[0] and "metric" in warnings[0]

    def test_null_is_dropped_silently(self):
        item, warnings = _clean(None)
        assert "target_result" not in item and warnings == []

    def test_absent_stays_absent(self):
        entry = _entry({"exercise_id": TAC, "completed": True, "feedback_label": "hard"})
        assert mf.sanitize_log_entry(entry) == []
        assert entry["actual"]["exercise_feedback_v1"][0] == {
            "exercise_id": TAC, "completed": True, "feedback_label": "hard"}

    def test_one_bad_item_does_not_touch_the_others(self):
        entry = _entry(
            {"exercise_id": TAC, "completed": True, "target_result": {"done": 4, "of": 6}},
            {"exercise_id": "fall_practice", "completed": True, "target_result": {"done": 9, "of": 6}},
        )
        warnings = mf.sanitize_log_entry(entry)
        a, b = entry["actual"]["exercise_feedback_v1"]
        assert a["target_result"] == {"done": 4, "of": 6}
        assert "target_result" not in b
        assert len(warnings) == 1 and warnings[0].startswith("fall_practice:")

    def test_clean_value_never_mutates_its_input(self):
        raw = {"done": 4, "of": 6, "x": 1}
        snap = deepcopy(raw)
        assert tr.clean_value(raw) == {"done": 4, "of": 6}
        assert raw == snap


def test_schema_documents_the_field_with_the_router_bounds():
    import jsonschema

    with open(REPO_ROOT / "backend/data/schemas/resolved_day_log_entry.v1.json", encoding="utf-8") as f:
        schema = json.load(f)
    item = schema["$defs"]["exerciseFeedback"]
    # additionalProperties of the item is unchanged (other fields still pass).
    assert item["additionalProperties"] is True
    field = item["properties"]["target_result"]
    assert field["required"] == ["done", "of"] and field["additionalProperties"] is False
    assert field["properties"]["of"]["minimum"] == tr.TARGET_RESULT_OF_MIN
    assert field["properties"]["of"]["maximum"] == tr.TARGET_RESULT_OF_MAX
    assert field["properties"]["done"]["minimum"] == 0
    assert field["properties"]["done"]["maximum"] == tr.TARGET_RESULT_OF_MAX
    validator = jsonschema.Draft202012Validator(field)
    assert validator.is_valid({"done": 4, "of": 6})
    for bad in ({"done": 4}, {"done": 4, "of": 31}, {"done": 4, "of": 6, "x": 1}, {"done": "4", "of": 6}):
        assert not validator.is_valid(bad), bad


# ---------------------------------------------------------------------------
# Router round trip: stored with the session's actuals
# ---------------------------------------------------------------------------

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


def _seed(date, slot, custom_sessions=None):
    wp = {"start_date": date, "weeks": [{"phase": "base", "days": [
        {"date": date, "weekday": "mon", "sessions": [slot]},
    ]}]}
    state = deps.load_state(None)
    state["current_week_plan"] = deepcopy(wp)
    state["week_plans"] = {date: deepcopy(wp)}
    state["session_completion_log"] = []
    state["feedback_log"] = []
    if custom_sessions is not None:
        state["custom_sessions"] = deepcopy(custom_sessions)
    deps.save_state(state, None)


def _stored_slot(date):
    state = deps.load_state(None)
    return state, state["week_plans"][date]["weeks"][0]["days"][0]["sessions"][0]


def test_engine_session_stores_the_result_in_actual_exercises(isolated_state):
    date, sid = "2026-03-16", "technique_focus_gym"
    _seed(date, {"session_id": sid, "slot": "evening", "resolved": {"resolved_session": {"exercise_instances": [
        {"exercise_id": TAC, "load_model": "bodyweight_only", "prescription": {"sets": 1, "reps": 6},
         "overrides": {"notes": {"value": TARGET, "was": None}}},
        {"exercise_id": "silent_feet_drill", "load_model": "bodyweight_only", "prescription": {"sets": 3, "reps": 4}},
    ]}}})
    before = deepcopy(deps.load_state(None).get("working_loads"))

    r = client.post("/api/feedback", json={"log_entry": {
        "date": date, "session_id": sid, "feedback_contract": 2,
        "actual": {"exercise_feedback_v1": [
            {"exercise_id": TAC, "completed": True, "completed_sets": 1, "feedback_label": "hard",
             "target_result": {"done": 4, "of": 6, "grade": "7B"}},
            {"exercise_id": "silent_feet_drill", "completed": True, "target_result": {"done": 5, "of": 4}},
        ]},
    }, "status": "done"})
    assert r.status_code == 200, r.text

    state, slot = _stored_slot(date)
    assert slot["status"] == "done"
    by_id = {a["exercise_id"]: a for a in slot["actual_exercises"]}
    # Exact stored shape: the two integers, nothing else.
    assert by_id[TAC]["target_result"] == {"done": 4, "of": 6}
    # Invalid (done > of): dropped, the request still succeeded.
    assert "target_result" not in by_id["silent_feet_drill"]
    # Record-only: the load memory is exactly what it was.
    assert state.get("working_loads") == before
    # No state key of its own.
    assert "target_result" not in json.dumps({k: v for k, v in state.items()
                                              if k not in ("week_plans", "current_week_plan")})


def test_custom_session_round_trip_reaches_the_athlete_context(isolated_state):
    """End to end on a custom with a coach target: the result is stored on the
    played slot, the slot keeps the target it showed (frozen at the done), and
    the athlete context reports both."""
    date, cs_id = "2026-03-16", "cs_th"
    row = {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TARGET}
    _seed(date, {"session_id": f"custom_{cs_id}", "custom_session_id": cs_id, "is_custom": True,
                 "name": "Try-hard", "slot": "evening", "status": "planned", "exercises": [dict(row)]},
          custom_sessions=[{"id": cs_id, "name": "Try-hard", "exercises": [dict(row)]}])

    r = client.post("/api/feedback", json={"log_entry": {
        "date": date, "session_id": f"custom_{cs_id}", "feedback_contract": 2,
        "actual": {"exercise_feedback_v1": [
            {"exercise_id": TAC, "completed": True, "completed_sets": 1, "target_result": {"done": 4, "of": 6}},
        ]},
    }, "status": "done"})
    assert r.status_code == 200, r.text

    state, slot = _stored_slot(date)
    assert slot["status"] == "done"
    assert slot["actual_exercises"][0]["target_result"] == {"done": 4, "of": 6}
    assert slot["exercises"][0].get("session_note") == TARGET

    ctx = ac.build_athlete_context(state, "2026-03-20", with_proposals=False, include_next_week=False)
    assert ctx["target_results"] == [{"date": date, "session": "Try-hard", "exercise_id": TAC,
                                      "done": 4, "of": 6, "row_completed": True, "target": TARGET}]


def test_row_stopped_early_is_stored_and_reaches_the_coach(isolated_state):
    """Review A337: the custom player sends the result of a row stopped before
    its last set (``completed: false``); the app shows it on the done session,
    so the coach must read it too — flagged ``row_completed: false``."""
    date, cs_id = "2026-03-16", "cs_tech"
    row = {"exercise_id": "silent_feet_drill", "sets": 3, "reps": 4, "notes": "12 piazzamenti silenziosi"}
    _seed(date, {"session_id": f"custom_{cs_id}", "custom_session_id": cs_id, "is_custom": True,
                 "name": "Tecnica", "slot": "evening", "status": "planned", "exercises": [dict(row)]},
          custom_sessions=[{"id": cs_id, "name": "Tecnica", "exercises": [dict(row)]}])

    r = client.post("/api/feedback", json={"log_entry": {
        "date": date, "session_id": f"custom_{cs_id}", "feedback_contract": 2,
        "actual": {"exercise_feedback_v1": [
            {"exercise_id": "silent_feet_drill", "completed": False, "completed_sets": 2,
             "target_result": {"done": 7, "of": 12}},
        ]},
    }, "status": "done"})
    assert r.status_code == 200, r.text

    state, slot = _stored_slot(date)
    assert slot["actual_exercises"][0]["target_result"] == {"done": 7, "of": 12}
    ctx = ac.build_athlete_context(state, "2026-03-18", with_proposals=False, include_next_week=False)
    assert ctx["target_results"] == [{"date": date, "session": "Tecnica", "exercise_id": "silent_feet_drill",
                                      "done": 7, "of": 12, "row_completed": False,
                                      "target": "12 piazzamenti silenziosi"}]
    assert "silent_feet_drill (Tecnica): 7/12 (interrotto) — target «12 piazzamenti silenziosi»" in \
        ac.render_text(ctx)


def test_pencil_resubmit_replaces_the_stored_result(isolated_state):
    """The explicit pencil edit of a done session's feedback is the one way a
    stored result changes (the same endpoint, the same slot)."""
    date, sid = "2026-03-16", "technique_focus_gym"
    _seed(date, {"session_id": sid, "slot": "evening", "resolved": {"resolved_session": {"exercise_instances": [
        {"exercise_id": TAC, "load_model": "bodyweight_only", "prescription": {"sets": 1, "reps": 6}},
    ]}}})
    for done in (3, 5):
        r = client.post("/api/feedback", json={"log_entry": {
            "date": date, "session_id": sid, "feedback_contract": 2,
            "actual": {"exercise_feedback_v1": [
                {"exercise_id": TAC, "completed": True, "target_result": {"done": done, "of": 6}},
            ]},
        }, "status": "done"})
        assert r.status_code == 200, r.text
    _, slot = _stored_slot(date)
    assert slot["actual_exercises"][0]["target_result"] == {"done": 5, "of": 6}


def test_a_later_log_never_touches_a_past_result(isolated_state):
    """Past sessions are immutable: logging today leaves last week's stored result as it was."""
    old_week = {"start_date": "2026-03-09", "weeks": [{"phase": "base", "days": [{"date": "2026-03-13", "sessions": [
        {"session_id": "custom_cs_old", "is_custom": True, "status": "done", "slot": "evening",
         "exercises": [{"exercise_id": TAC, "sets": 1, "reps": 6, "session_note": TARGET}],
         "actual_exercises": [{"exercise_id": TAC, "completed": True, "target_result": {"done": 2, "of": 6}}]},
    ]}]}]}
    date, sid = "2026-03-16", "technique_focus_gym"
    _seed(date, {"session_id": sid, "slot": "evening", "resolved": {"resolved_session": {"exercise_instances": [
        {"exercise_id": TAC, "load_model": "bodyweight_only", "prescription": {"sets": 1, "reps": 6}},
    ]}}})
    state = deps.load_state(None)
    state["week_plans"]["2026-03-09"] = deepcopy(old_week)
    deps.save_state(state, None)

    r = client.post("/api/feedback", json={"log_entry": {
        "date": date, "session_id": sid, "feedback_contract": 2,
        "actual": {"exercise_feedback_v1": [
            {"exercise_id": TAC, "completed": True, "target_result": {"done": 5, "of": 6}},
        ]},
    }, "status": "done"})
    assert r.status_code == 200, r.text
    assert deps.load_state(None)["week_plans"]["2026-03-09"] == old_week


# ---------------------------------------------------------------------------
# Athlete context (pure)
# ---------------------------------------------------------------------------

def _with_results():
    st = _state()
    # 2026-10-04 (TODAY): a custom with a coach target, a row stopped before
    # its last set (still a result), a row with garbage, a row with no result.
    _set_day(st, "2026-09-28", "2026-10-04", [
        _sess("evening", "custom_cs_th", "done", is_custom=True, name="Try-hard",
              exercises=[{"exercise_id": TAC, "sets": 1, "reps": 6, "notes": "x",
                          "session_note": "  6 blocchi un grado sopra\n il flash  "},
                         {"exercise_id": "fall_practice", "sets": 1, "reps": 8}],
              actual_exercises=[
                  {"exercise_id": TAC, "completed": True, "target_result": {"done": 4, "of": 6}},
                  {"exercise_id": "fall_practice", "completed": False, "target_result": {"done": 3, "of": 8}},
                  {"exercise_id": "silent_feet_drill", "completed": True, "target_result": {"done": 9, "of": 4}},
                  {"exercise_id": "dead_bug", "completed": True},
                  "garbage",
              ]),
        # A skipped session never reports a result.
        _sess("morning", "custom_cs_skip", "skipped", is_custom=True, name="Saltata",
              exercises=[{"exercise_id": TAC, "session_note": TARGET}],
              actual_exercises=[{"exercise_id": TAC, "completed": True, "target_result": {"done": 1, "of": 6}}]),
    ])
    # 2026-09-28: a planned engine session with a note pinned by hand (A334).
    _set_day(st, "2026-09-28", "2026-09-28", [
        _sess("evening", "technique_focus_gym", "done", tags={"hard": False, "finger": False},
              resolved={"resolved_session": {"exercise_instances": [
                  {"exercise_id": "silent_feet_drill", "prescription": {"sets": 3, "reps": 4, "notes": "catalog"},
                   "overrides": {"notes": {"value": "4 giri senza riaggiustare", "was": "catalog"}}},
              ]}},
              actual_exercises=[{"exercise_id": "silent_feet_drill", "completed": True,
                                 "target_result": {"done": 3, "of": 4}}]),
    ])
    # 2026-09-30: a planned session (not played) carries nothing.
    _set_day(st, "2026-09-28", "2026-09-30", [
        _sess("evening", "regeneration_easy", "planned",
              actual_exercises=[{"exercise_id": TAC, "target_result": {"done": 2, "of": 6}}]),
    ])
    # 2026-09-21: 13 days before TODAY — in the window, no target text stored.
    _set_day(st, "2026-09-21", "2026-09-21", [
        _sess("evening", "limit_boulder_gym", "done",
              actual_exercises=[{"exercise_id": TAC, "completed": True, "target_result": {"done": 1, "of": 6}}]),
    ])
    return st


class TestAthleteContext:
    def test_results_of_played_sessions_newest_first(self):
        assert _ctx(_with_results())["target_results"] == [
            {"date": "2026-10-04", "session": "Try-hard", "exercise_id": TAC, "done": 4, "of": 6,
             "row_completed": True, "target": "6 blocchi un grado sopra il flash"},
            # Stopped before its last set: the athlete recorded it, the app
            # shows it on the done session — the coach reads it too, flagged.
            {"date": "2026-10-04", "session": "Try-hard", "exercise_id": "fall_practice", "done": 3, "of": 8,
             "row_completed": False, "target": None},
            {"date": "2026-09-28", "session": "technique_focus_gym", "exercise_id": "silent_feet_drill",
             "done": 3, "of": 4, "row_completed": True, "target": "4 giri senza riaggiustare"},
            {"date": "2026-09-21", "session": "limit_boulder_gym", "exercise_id": TAC, "done": 1, "of": 6,
             "row_completed": True, "target": None},
        ]

    def test_window_is_the_notes_window(self):
        # 2026-09-21 is 15 days before 10-06: out of the 14-day window.
        later = ac.build_athlete_context(_with_results(), "2026-10-06", with_proposals=False,
                                         include_next_week=False)
        assert [r["date"] for r in later["target_results"]] == ["2026-10-04", "2026-10-04", "2026-09-28"]
        # A result dated after the context day is not read.
        earlier = ac.build_athlete_context(_with_results(), "2026-10-03", with_proposals=False,
                                           include_next_week=False)
        assert [r["date"] for r in earlier["target_results"]] == ["2026-09-28", "2026-09-21"]

    def test_capped_and_target_truncated(self):
        st = _state()
        items = [{"exercise_id": TAC, "completed": True, "target_result": {"done": i % 7, "of": 6}}
                 for i in range(20)]
        _set_day(st, "2026-09-28", "2026-10-04", [_sess(
            "evening", "custom_cs_x", "done", is_custom=True,
            exercises=[{"exercise_id": TAC, "session_note": "t " + "x" * 400}], actual_exercises=items)])
        out = _ctx(st)["target_results"]
        assert len(out) == ac.TARGET_RESULTS_MAX
        assert all(len(r["target"]) <= ac.NOTE_MAX_CHARS for r in out)

    def test_no_results_empty_list_and_no_section(self):
        ctx = _ctx()
        assert ctx["target_results"] == []
        assert "Risultati target" not in ac.render_text(ctx)

    def test_cli_renders_the_section(self):
        text = ac.render_text(_ctx(_with_results()))
        assert "## Risultati target (ultimi 14 giorni" in text
        assert f"2026-10-04 {TAC} (Try-hard): 4/6 — target «6 blocchi un grado sopra il flash»" in text
        assert f"2026-09-21 {TAC} (limit_boulder_gym): 1/6" in text
        assert "2026-10-04 fall_practice (Try-hard): 3/8 (interrotto)" in text
        assert f"{TAC} (Try-hard): 4/6 (interrotto)" not in text

    def test_pure_deterministic_and_json_serialisable(self):
        st = _with_results()
        snap = deepcopy(st)
        a, b = _ctx(st), _ctx(st)
        assert a == b and st == snap
        assert json.loads(json.dumps(a["target_results"])) == a["target_results"]
        assert a["version"] == ac.VERSION == "a337.1"

    def test_reads_archived_weeks(self):
        st = _state()
        arch = {"2026-09-21": deepcopy(st["week_plans"].pop("2026-09-21"))}
        for day in arch["2026-09-21"]["weeks"][0]["days"]:
            if day["date"] == "2026-09-25":
                day["sessions"] = [_sess("evening", "custom_cs_a", "done", is_custom=True, name="Archiviata",
                                         actual_exercises=[{"exercise_id": TAC, "completed": True,
                                                            "target_result": {"done": 2, "of": 6}}])]
        assert _ctx(st)["target_results"] == []
        ctx = _ctx(st, archived_weeks=arch)
        assert [(r["date"], r["session"], r["done"]) for r in ctx["target_results"]] == [
            ("2026-09-25", "Archiviata", 2)]

    def test_same_exercise_twice_each_result_against_its_own_target(self):
        """Two rows of the same drill, each with its own target: the k-th entry
        of that exercise reads the k-th row (a per-hand split counts once)."""
        st = _state()
        _set_day(st, "2026-09-28", "2026-10-04", [_sess(
            "evening", "custom_cs_dup", "done", is_custom=True, name="Doppia",
            exercises=[{"exercise_id": TAC, "session_note": "A: 6 blocchi al flash"},
                       {"exercise_id": "dead_bug"},
                       {"exercise_id": TAC, "session_note": "B: 4 blocchi un grado sopra"}],
            actual_exercises=[
                {"exercise_id": TAC, "completed": True, "target_result": {"done": 5, "of": 6}},
                {"exercise_id": "dead_bug", "completed": True},
                {"exercise_id": TAC, "completed": True, "hand": "right", "target_result": {"done": 1, "of": 4}},
                {"exercise_id": TAC, "completed": True, "hand": "left"},
            ])])
        out = [(r["done"], r["of"], r["target"]) for r in _ctx(st)["target_results"]]
        assert out == [(5, 6, "A: 6 blocchi al flash"), (1, 4, "B: 4 blocchi un grado sopra")]

    def test_same_exercise_counts_differ_falls_back_to_the_first_target(self):
        st = _state()
        _set_day(st, "2026-09-28", "2026-10-04", [_sess(
            "evening", "custom_cs_dup2", "done", is_custom=True, name="Doppia",
            exercises=[{"exercise_id": TAC},
                       {"exercise_id": TAC, "session_note": "B: 4 blocchi"}],
            actual_exercises=[{"exercise_id": TAC, "completed": True, "target_result": {"done": 2, "of": 4}}])])
        assert [r["target"] for r in _ctx(st)["target_results"]] == ["B: 4 blocchi"]


def test_script_prints_the_results_in_text_and_json(tmp_path, monkeypatch, capsys):
    """``scripts/athlete_context.py`` (``--state-file``, every write / network
    path patched to explode): the section in the text, the key in ``--json``."""
    import importlib.util
    import subprocess
    import sys

    from backend.engine import storage_file

    spec = importlib.util.spec_from_file_location("a337_athlete_context_cli",
                                                  REPO_ROOT / "scripts" / "athlete_context.py")
    cli = importlib.util.module_from_spec(spec)
    sys.modules["a337_athlete_context_cli"] = cli
    spec.loader.exec_module(cli)  # type: ignore[union-attr]

    def _boom(*a, **k):
        raise AssertionError("write/network path called by a read-only script")

    monkeypatch.setattr(deps, "save_state", _boom)
    monkeypatch.setattr(storage_file, "write_state", _boom)
    monkeypatch.setattr(subprocess, "run", _boom)
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps([{"state": _with_results()}]), encoding="utf-8")

    assert cli.main(["--state-file", str(state_file), "--date", TODAY]) == cli.EXIT_OK
    text = capsys.readouterr().out
    assert "## Risultati target (ultimi 14 giorni" in text
    assert f"{TAC} (Try-hard): 4/6 — target «6 blocchi un grado sopra il flash»" in text

    assert cli.main(["--state-file", str(state_file), "--date", TODAY, "--json"]) == cli.EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["context"]["target_results"][0] == {
        "date": TODAY, "session": "Try-hard", "exercise_id": TAC, "done": 4, "of": 6,
        "row_completed": True, "target": "6 blocchi un grado sopra il flash"}


# ---------------------------------------------------------------------------
# Record-only guard: the engine never reads it
# ---------------------------------------------------------------------------

RECORD_ONLY_MODULES = (
    "progression_v1.py", "closed_loop_v1.py", "key_sessions_v1.py", "planner_v2.py",
    "replanner_v1.py", "macrocycle_v1.py", "resolve_session.py",
)


@pytest.mark.parametrize("module", RECORD_ONLY_MODULES)
def test_plan_modules_never_mention_the_field(module):
    src = (REPO_ROOT / "backend" / "engine" / module).read_text(encoding="utf-8")
    assert "target_result" not in src


def _strip_results(obj):
    if isinstance(obj, dict):
        return {k: _strip_results(v) for k, v in obj.items() if k != "target_result"}
    if isinstance(obj, list):
        return [_strip_results(v) for v in obj]
    return obj


def test_progression_output_identical_with_and_without_the_result():
    from backend.engine.progression_v1 import apply_feedback

    with open(REAL_STATE_PATH, encoding="utf-8") as f:
        base = json.load(f)
    entry = {"date": "2026-03-16", "session_id": "custom_cs_th", "feedback_contract": 2,
             "actual": {"exercise_feedback_v1": [
                 {"exercise_id": TAC, "completed": True, "completed_sets": 1, "feedback_label": "hard",
                  "target_result": {"done": 4, "of": 6}},
                 {"exercise_id": "weighted_pullup", "completed": True, "completed_sets": 4,
                  "used_external_load_kg": 20.0, "feedback_label": "ok",
                  "target_result": {"done": 3, "of": 4}},
             ]}}
    with_result = apply_feedback(deepcopy(entry), deepcopy(base))
    without = apply_feedback(_strip_results(deepcopy(entry)), deepcopy(base))
    assert with_result == without


def test_key_sessions_output_identical_with_and_without_the_result():
    from backend.engine.key_sessions_v1 import compute_key_status

    st = _with_results()
    with_result = compute_key_status(deepcopy(st), TODAY, with_proposals=False)
    without = compute_key_status(_strip_results(deepcopy(st)), TODAY, with_proposals=False)
    assert with_result == without
    assert with_result["requirements"]


def test_closed_loop_output_identical_with_and_without_the_result():
    from backend.engine.closed_loop_v1 import apply_day_result_to_user_state

    with open(REAL_STATE_PATH, encoding="utf-8") as f:
        base = json.load(f)
    day = {"date": "2026-03-16", "sessions": [{"session_id": "technique_focus_gym", "exercise_instances": [
        {"exercise_id": TAC, "prescription": {"sets": 1, "reps": 6}},
    ]}], "actual_feedback_v1": [{"exercise_id": TAC, "completed": True, "target_result": {"done": 4, "of": 6}}]}
    a = apply_day_result_to_user_state(deepcopy(base), resolved_day=deepcopy(day), status="done")
    b = apply_day_result_to_user_state(deepcopy(base), resolved_day=_strip_results(deepcopy(day)), status="done")
    assert _strip_results(a) == _strip_results(b)

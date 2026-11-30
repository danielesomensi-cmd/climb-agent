"""A334 — fix the grade (or the note) of one exercise of a future catalog
session, and put a hand-added exercise in an exact place.

The 2026-11-17 case (climb-coach/bug-inbox): ``route_endurance_gym`` of 19/11,
``threshold_climbing`` 6×2' at ``suggested_grade`` 7A (lead PE anchor −1).
Daniele could not link more than one and a half routes at 7a; the coach wrote
6C+ and a note with PUT /api/state, and the next GET /api/week re-resolved the
session (not ``_user_edited``): 7A and the catalog note again. Removing and
re-adding the exercise put it at the end (after the cool-down).

Now:

- ``POST /api/session/edit-exercise`` stores the fix as ``inst["overrides"]``
  and marks the session ``_user_edited``; the A291 target refresh (the only
  thing that touches an edited session's grades) writes the fixed grade back
  over the recomputed one (``grade_source: "override"``); ``clear`` takes a
  fix back;
- ``add-exercise`` takes ``position: <index>`` (with ``before_exercise_id`` to
  pin what is there now).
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
from backend.api.routers import replanner as replanner_router
from backend.api.routers import week as week_router
from backend.engine.target_refresh import (
    GRADE_SOURCE_OVERRIDE,
    apply_overrides,
    refresh_edited_session_targets,
    set_override,
)

client = TestClient(app)
REAL_STATE_PATH = Path(__file__).resolve().parent / "fixtures" / "test_user_state.json"
MON, THU = "2099-01-05", "2099-01-08"  # far future: the refresh always applies
TODAY = "2099-01-05"

CATALOG_NOTE = "Steady pace: stay one grade under the pump."


@pytest.fixture(autouse=True)
def isolate_state(tmp_path, monkeypatch):
    tmp_state = tmp_path / "user_state.json"
    shutil.copy2(REAL_STATE_PATH, tmp_state)
    from backend.engine import storage
    monkeypatch.setattr(storage, "STATE_PATH", tmp_state)
    monkeypatch.setattr(deps, "STATE_PATH", tmp_state)
    # Normalised once (a first load migrates the fixture), so "writes
    # nothing" can compare the file byte for byte.
    deps.save_state(deps.load_state(None), None)
    yield tmp_state


def _instances(status="planned", **session_extra):
    return [
        {"exercise_id": "easy_climbing_warmup", "category": "warmup_specific", "source": "resolver"},
        {"exercise_id": "threshold_climbing", "category": "endurance", "source": "resolver",
         "prescription": {"grade_ref": "lead_pe_anchor", "grade_offset": -1, "sets": 6,
                          "work_seconds": 120, "notes": CATALOG_NOTE},
         "suggested": {"suggested_grade": "7A", "grade_ref": "lead_max_os", "grade_offset": -1,
                       "grade_scale": "french"}},
        {"exercise_id": "cooldown_forearm_wrist_stretch", "category": "cooldown", "source": "resolver"},
    ]


def _session(status="planned", **extra):
    return {"session_id": "route_endurance_gym", "slot": "evening", "location": "gym", "gym_id": "g1",
            "status": status, "tags": {"hard": False, "finger": False},
            "resolved": {"resolved_session": {"exercise_instances": _instances()}}, **extra}


def _plan(session=None) -> dict:
    return {"start_date": MON, "weeks": [{"days": [
        {"date": MON, "sessions": []},
        {"date": THU, "sessions": [session or _session()]},
    ]}]}


def _state(grades=None) -> dict:
    return {"schema_version": "1.5", "assessment": {"grades": grades or {"lead_max_os": "7b"}},
            "equipment": {"gyms": [{"gym_id": "g1", "equipment": ["gym_boulder", "gym_routes"]}]},
            "working_loads": {"entries": []}, "bodyweight_kg": 75}


def _insts(plan) -> list:
    day = next(d for d in plan["weeks"][0]["days"] if d["date"] == THU)
    return day["sessions"][0]["resolved"]["resolved_session"]["exercise_instances"]


def _sess(plan) -> dict:
    return next(d for d in plan["weeks"][0]["days"] if d["date"] == THU)["sessions"][0]


def _edit(plan=None, **body):
    payload = {"date": THU, "session_index": 0, "exercise_index": 1, "exercise_id": "threshold_climbing",
               "today": TODAY, "week_plan": plan if plan is not None else _plan(), **body}
    return client.post("/api/session/edit-exercise", json=payload)


# ---------------------------------------------------------------------------
# set_override / apply_overrides (unit)
# ---------------------------------------------------------------------------

class TestOverrideHelpers:
    def test_set_records_the_previous_value_and_writes_where_the_app_reads(self):
        inst = deepcopy(_instances()[1])
        set_override(inst, "suggested_grade", "6C+")
        set_override(inst, "notes", "Max one route and a half at 7a: stay on 6c+.")
        assert inst["suggested"]["suggested_grade"] == "6C+"
        assert inst["suggested"]["grade_source"] == GRADE_SOURCE_OVERRIDE
        assert inst["prescription"]["notes"].startswith("Max one route")
        assert inst["overrides"] == {
            "suggested_grade": {"value": "6C+", "was": "7A"},
            "notes": {"value": "Max one route and a half at 7a: stay on 6c+.", "was": CATALOG_NOTE},
        }

    def test_a_second_fix_keeps_the_first_was(self):
        inst = deepcopy(_instances()[1])
        set_override(inst, "suggested_grade", "6C+")
        set_override(inst, "suggested_grade", "6C")
        assert inst["overrides"]["suggested_grade"] == {"value": "6C", "was": "7A"}

    def test_clear_puts_the_previous_value_back(self):
        inst = deepcopy(_instances()[1])
        before = deepcopy(inst)
        set_override(inst, "suggested_grade", "6C+")
        set_override(inst, "notes", "x")
        set_override(inst, "suggested_grade", None)
        set_override(inst, "notes", None)
        assert inst == before

    def test_a_field_that_was_absent_goes_away_again(self):
        inst = {"exercise_id": "arc_training", "source": "user_added", "prescription": {"sets": 2}}
        set_override(inst, "notes", "x")
        set_override(inst, "notes", None)
        assert inst == {"exercise_id": "arc_training", "source": "user_added", "prescription": {"sets": 2}}

    def test_unknown_key_is_refused(self):
        with pytest.raises(ValueError):
            set_override({}, "suggested_total_load_kg", 100)

    def test_apply_is_idempotent(self):
        inst = deepcopy(_instances()[1])
        set_override(inst, "suggested_grade", "6C+")
        once = deepcopy(inst)
        apply_overrides(inst)
        assert inst == once


# ---------------------------------------------------------------------------
# The A291 refresh never undoes a fix
# ---------------------------------------------------------------------------

class TestRefresh:
    def _edited(self):
        s = _session(_user_edited=True)
        set_override(s["resolved"]["resolved_session"]["exercise_instances"][1], "suggested_grade", "6C+")
        return s

    def test_refresh_keeps_the_fixed_grade(self):
        s = self._edited()
        refresh_edited_session_targets(s, THU, _state({"lead_max_os": "7b+"}), today=TODAY)
        sugg = s["resolved"]["resolved_session"]["exercise_instances"][1]["suggested"]
        assert sugg["suggested_grade"] == "6C+" and sugg["grade_source"] == GRADE_SOURCE_OVERRIDE

    def test_without_a_fix_the_refresh_recomputes_as_before(self):
        s = _session(_user_edited=True)
        refresh_edited_session_targets(s, THU, _state({"lead_max_os": "7b+"}), today=TODAY)
        sugg = s["resolved"]["resolved_session"]["exercise_instances"][1]["suggested"]
        assert sugg["suggested_grade"] != "6C+" and sugg.get("grade_source") != GRADE_SOURCE_OVERRIDE

    def test_auto_resolve_of_week_and_replanner_keeps_it_without_reresolving(self, monkeypatch):
        def _boom(*a, **k):
            raise AssertionError("an edited session must not be re-resolved")

        for module in (week_router, replanner_router):
            monkeypatch.setattr(module, "resolve_session", _boom)
            plan = _plan(self._edited())
            module._auto_resolve(plan, _state({"lead_max_os": "7b+"}))
            assert _insts(plan)[1]["suggested"]["suggested_grade"] == "6C+"
            assert _insts(plan)[1]["prescription"]["notes"] == CATALOG_NOTE

    def test_clear_then_refresh_gives_the_engine_grade_back(self):
        s = self._edited()
        inst = s["resolved"]["resolved_session"]["exercise_instances"][1]
        set_override(inst, "suggested_grade", None)
        refresh_edited_session_targets(s, THU, _state({"lead_max_os": "7b+"}), today=TODAY)
        assert inst["suggested"]["suggested_grade"] != "6C+"
        assert "overrides" not in inst


# ---------------------------------------------------------------------------
# POST /api/session/edit-exercise
# ---------------------------------------------------------------------------

class TestEditEndpoint:
    def test_the_17_11_case(self, isolate_state):
        r = _edit(suggested_grade="6c+", notes="  Max one route and a half at 7a: stay on 6c+.  ")
        assert r.status_code == 200, r.text
        plan = r.json()["week_plan"]
        inst = _insts(plan)[1]
        assert inst["suggested"]["suggested_grade"] == "6C+"  # canonical uppercase, french scale
        assert inst["suggested"]["grade_scale"] == "french"
        assert inst["suggested"]["grade_source"] == GRADE_SOURCE_OVERRIDE
        assert inst["prescription"]["notes"] == "Max one route and a half at 7a: stay on 6c+."
        assert _sess(plan)["_user_edited"] is True
        assert "key_status" in r.json()
        # Persisted: the stored week carries the fix.
        stored = deps.load_state(None)["week_plans"][MON]
        assert _insts(stored)[1]["overrides"]["suggested_grade"]["value"] == "6C+"
        # Order and the other exercises untouched.
        assert [i["exercise_id"] for i in _insts(plan)] == [
            "easy_climbing_warmup", "threshold_climbing", "cooldown_forearm_wrist_stretch"]

    def test_the_fix_survives_the_next_read(self, monkeypatch):
        plan = _edit(suggested_grade="6C+").json()["week_plan"]
        monkeypatch.setattr(week_router, "resolve_session",
                            lambda *a, **k: (_ for _ in ()).throw(AssertionError("re-resolved")))
        week_router._auto_resolve(plan, _state({"lead_max_os": "7b+"}))
        assert _insts(plan)[1]["suggested"]["suggested_grade"] == "6C+"

    def test_clear_takes_the_fix_back(self):
        plan = _edit(suggested_grade="6C+", notes="x").json()["week_plan"]
        r = _edit(plan, clear=["suggested_grade", "notes"])
        assert r.status_code == 200, r.text
        inst = _insts(r.json()["week_plan"])[1]
        assert "overrides" not in inst
        assert inst["prescription"]["notes"] == CATALOG_NOTE
        assert inst["suggested"].get("grade_source") != GRADE_SOURCE_OVERRIDE

    def test_wrong_exercise_at_the_index_is_409_and_writes_nothing(self, isolate_state):
        raw = isolate_state.read_bytes()
        r = _edit(exercise_id="route_intervals", suggested_grade="6C+")
        assert r.status_code == 409 and "threshold_climbing" in r.json()["detail"]
        assert isolate_state.read_bytes() == raw

    @pytest.mark.parametrize("status", ["done", "skipped"])
    def test_a_done_or_skipped_session_is_immutable(self, status):
        r = _edit(_plan(_session(status=status)), suggested_grade="6C+")
        assert r.status_code == 409

    @pytest.mark.parametrize("body, detail", [
        ({}, "nothing to change"),
        ({"suggested_grade": "V5"}, "not a french grade"),
        ({"notes": "   "}, "notes is empty"),
        ({"suggested_grade": "6C+", "clear": ["suggested_grade"]}, "set and cleared"),
        ({"exercise_index": 9}, "out of range"),
    ])
    def test_refusals(self, body, detail, isolate_state):
        raw = isolate_state.read_bytes()
        r = _edit(**({"suggested_grade": "6C+"} if "exercise_index" in body else {}), **body)
        assert r.status_code == 422 and detail in r.json()["detail"], r.text
        assert isolate_state.read_bytes() == raw

    def test_a_hand_added_exercise_needs_the_scale_once(self):
        plan = _plan()
        _insts(plan).insert(2, {"exercise_id": "arc_training", "source": "user_added",
                                "prescription": {"sets": 2}})
        body = {"exercise_index": 2, "exercise_id": "arc_training", "suggested_grade": "6a"}
        r = _edit(plan, **body)
        assert r.status_code == 422 and "grade_scale is required" in r.json()["detail"]
        r = _edit(plan, **body, grade_scale="french")
        assert r.status_code == 200, r.text
        sugg = _insts(r.json()["week_plan"])[2]["suggested"]
        assert sugg == {"grade_scale": "french", "suggested_grade": "6A", "grade_source": GRADE_SOURCE_OVERRIDE}

    def test_a_limit_boulder_target_is_not_a_grade_fix(self):
        plan = _plan()
        _insts(plan)[1]["suggested"]["suggested_boulder_target"] = {"target_grade": "7A"}
        assert _edit(plan, suggested_grade="6C+").status_code == 422

    def test_a_custom_session_is_edited_in_the_custom(self):
        assert _edit(_plan(_session(is_custom=True)), suggested_grade="6C+").status_code == 422


# ---------------------------------------------------------------------------
# add-exercise: position by index
# ---------------------------------------------------------------------------

class TestAddPosition:
    def _add(self, **body):
        return client.post("/api/session/add-exercise", json={
            "date": THU, "session_index": 0, "exercise_id": "tech_hard_target", "week_plan": _plan(), **body})

    def test_before_the_cooldown(self):
        r = self._add(position=2, before_exercise_id="cooldown_forearm_wrist_stretch")
        assert r.status_code == 200, r.text
        assert [i["exercise_id"] for i in _insts(r.json()["week_plan"])] == [
            "easy_climbing_warmup", "threshold_climbing", "tech_hard_target", "cooldown_forearm_wrist_stretch"]

    def test_first_and_last_by_index(self):
        assert [i["exercise_id"] for i in _insts(self._add(position=0).json()["week_plan"])][0] == "tech_hard_target"
        assert [i["exercise_id"] for i in _insts(self._add(position=3).json()["week_plan"])][-1] == "tech_hard_target"

    def test_a_stale_place_is_409_and_writes_nothing(self, isolate_state):
        raw = isolate_state.read_bytes()
        r = self._add(position=1, before_exercise_id="cooldown_forearm_wrist_stretch")
        assert r.status_code == 409
        assert isolate_state.read_bytes() == raw

    def test_the_end_pinned_by_none(self):
        r = self._add(position=3, before_exercise_id="threshold_climbing")
        assert r.status_code == 409

    @pytest.mark.parametrize("pos", [-1, 4, True, "2"])
    def test_out_of_range_or_not_an_int(self, pos):
        assert self._add(position=pos).status_code == 422

    def test_named_positions_unchanged(self):
        r = self._add(position="after_warmup")
        assert [i["exercise_id"] for i in _insts(r.json()["week_plan"])][1] == "tech_hard_target"
        r = self._add()
        assert [i["exercise_id"] for i in _insts(r.json()["week_plan"])][-1] == "tech_hard_target"

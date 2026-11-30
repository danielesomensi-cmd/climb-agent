"""B418 — D287-REPLANNER R3: an ``add_custom_session`` with an id that does not
exist answered 200.

``apply_events`` skipped the event with a log line only (also a missing id or
date, a date outside the plan, the same for ``add_generated_session``, and an
unknown event type): ``/api/replanner/events`` answered 200, the other events
of the call were applied and the plan revision went up — the coach believed
the session was on the plan.

Now every one of those cases raises a ``ValueError`` → 422 (dry run included)
and nothing is written: ``apply_events`` works on a copy, so a call either
applies all its events or none. A custom that does not exist raises
:class:`CustomSessionNotFound`, whose detail starts with
``custom_session_not_found``.
"""

from __future__ import annotations

import shutil
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import deps
from backend.api.main import app
from backend.engine.replanner_v1 import CustomSessionNotFound, apply_events

client = TestClient(app)

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_STATE_PATH = REPO_ROOT / "backend" / "tests" / "fixtures" / "test_user_state.json"
MON = "2026-03-16"
TUE = "2026-03-17"
WED = "2026-03-18"

CUSTOM = {
    "id": "cs_b418",
    "name": "B418 custom",
    "exercises": [{"exercise_id": "goblet_squat", "sets": 3, "reps": 8}],
    "estimated_duration_minutes": 30,
}


def _plan() -> dict:
    return {
        "start_date": MON,
        "plan_revision": 4,
        "weeks": [{"phase": "base", "days": [
            {"date": MON, "weekday": "mon", "sessions": []},
            {"date": TUE, "weekday": "tue", "sessions": [
                {"session_id": "technique_focus_gym", "slot": "evening", "status": "planned"},
            ]},
            {"date": WED, "weekday": "wed", "sessions": []},
        ]}],
    }


def _add(cs_id="cs_b418", date=WED, slot="evening") -> dict:
    return {"event_type": "add_custom_session", "custom_session_id": cs_id,
            "target_date": date, "slot": slot, "location": "home"}


MOVE = {"event_type": "move_session", "from_date": TUE, "from_slot": "evening",
        "session_ref": "technique_focus_gym", "to_date": MON, "to_slot": "evening"}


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
    state["custom_sessions"] = [deepcopy(CUSTOM)]
    deps.save_state(state, None)
    yield tmp_state


# ---------------------------------------------------------------------------
# apply_events (unit)
# ---------------------------------------------------------------------------

class TestApplyEvents:
    def test_a_custom_that_does_not_exist_raises(self):
        plan = _plan()
        before = deepcopy(plan)
        with pytest.raises(CustomSessionNotFound) as exc:
            apply_events(plan, [_add("cs_gone")], custom_sessions=[CUSTOM])
        assert str(exc.value).startswith("custom_session_not_found")
        assert exc.value.custom_session_id == "cs_gone"
        assert isinstance(exc.value, ValueError)
        assert plan == before

    def test_the_good_event_alone_is_applied(self):
        # Guard for the next test: MOVE does change the plan on its own.
        updated = apply_events(_plan(), [MOVE], custom_sessions=[CUSTOM])
        mon = updated["weeks"][0]["days"][0]
        assert [s["session_id"] for s in mon["sessions"]] == ["technique_focus_gym"]

    def test_the_whole_call_is_refused_not_only_the_bad_event(self):
        # A good event before the bad one is not applied either.
        plan = _plan()
        with pytest.raises(CustomSessionNotFound):
            apply_events(plan, [MOVE, _add("cs_gone")], custom_sessions=[CUSTOM])
        assert plan == _plan()

    @pytest.mark.parametrize("event", [
        {"event_type": "add_custom_session", "target_date": WED},
        {"event_type": "add_custom_session", "custom_session_id": "cs_b418"},
    ])
    def test_a_missing_id_or_date_raises(self, event):
        with pytest.raises(ValueError, match="requires 'custom_session_id' and 'target_date'"):
            apply_events(_plan(), [event], custom_sessions=[CUSTOM])

    def test_a_date_outside_the_plan_raises(self):
        with pytest.raises(ValueError, match="Date not present in plan"):
            apply_events(_plan(), [_add(date="2099-01-01")], custom_sessions=[CUSTOM])

    def test_add_generated_session_without_a_payload_raises(self):
        with pytest.raises(ValueError, match="requires 'session_payload'"):
            apply_events(_plan(), [{"event_type": "add_generated_session", "target_date": WED}])

    @pytest.mark.parametrize("event_type", ["add_customsession", None])
    def test_an_unknown_event_type_raises(self, event_type):
        with pytest.raises(ValueError, match="unknown event_type"):
            apply_events(_plan(), [{"event_type": event_type, "date": WED}])

    def test_a_custom_that_exists_is_still_added(self):
        updated = apply_events(_plan(), [_add()], custom_sessions=[CUSTOM])
        wed = updated["weeks"][0]["days"][2]
        assert [s["session_id"] for s in wed["sessions"]] == ["custom_cs_b418"]
        assert updated["plan_revision"] == 5


# ---------------------------------------------------------------------------
# /api/replanner/events
# ---------------------------------------------------------------------------

class TestRouter:
    def test_events_answers_422_with_the_code_and_writes_nothing(self, isolate_state):
        raw_before = isolate_state.read_bytes()
        state = deps.load_state(None)
        r = client.post("/api/replanner/events", json={
            "week_plan": state["week_plans"][MON], "events": [MOVE, _add("cs_gone")],
            "base_revision": state["week_plans"][MON]["plan_revision"]})
        assert r.status_code == 422, r.text
        assert r.json()["detail"].startswith("custom_session_not_found")
        # No plan save, no revision bump, the move not applied either.
        assert isolate_state.read_bytes() == raw_before

    def test_dry_run_answers_422_too(self, isolate_state):
        raw_before = isolate_state.read_bytes()
        state = deps.load_state(None)
        r = client.post("/api/replanner/events", json={
            "week_plan": state["week_plans"][MON], "events": [_add("cs_gone")], "dry_run": True})
        assert r.status_code == 422, r.text
        assert r.json()["detail"].startswith("custom_session_not_found")
        assert isolate_state.read_bytes() == raw_before

    def test_dry_run_with_a_preview_payload_still_works(self, isolate_state):
        # A294: the builder / coach preview sends a custom that is not saved
        # yet; the router injects it under id "preview".
        state = deps.load_state(None)
        payload = {k: v for k, v in CUSTOM.items() if k != "id"}
        r = client.post("/api/replanner/events", json={
            "week_plan": state["week_plans"][MON], "events": [_add("preview")],
            "dry_run": True, "custom_session_payload": payload})
        assert r.status_code == 200, r.text
        wed = next(d for d in r.json()["week_plan"]["weeks"][0]["days"] if d["date"] == WED)
        assert [s["session_id"] for s in wed["sessions"]] == ["custom_preview"]

    def test_a_custom_that_exists_is_added_through_the_router(self, isolate_state):
        state = deps.load_state(None)
        r = client.post("/api/replanner/events", json={
            "week_plan": state["week_plans"][MON], "events": [_add()],
            "base_revision": state["week_plans"][MON]["plan_revision"]})
        assert r.status_code == 200, r.text
        wed = next(d for d in r.json()["week_plan"]["weeks"][0]["days"] if d["date"] == WED)
        assert [s["session_id"] for s in wed["sessions"]] == ["custom_cs_b418"]

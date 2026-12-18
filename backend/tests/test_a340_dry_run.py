"""A340 — ``dry_run`` on quick-add and edit-exercise: the answer of the real
call, and nothing saved. ``/events`` has had one since A294; these two had none,
and an imitation through ``/events`` gave a wrong key status."""
from __future__ import annotations

import json
from copy import deepcopy
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend.api import deps
from backend.api.main import app
from backend.tests import connector_harness as H

client = TestClient(app, headers={"X-User-ID": H.UID})
T = H.iso(H.TODAY)


@pytest.fixture
def plan(monkeypatch):
    # The resolver stamps the second: two calls can fall on either side of one.
    monkeypatch.setattr("backend.engine.resolve_session.now_iso", lambda: "2026-01-01T00:00:00")
    deps.save_state(H.athlete_state(), H.UID)
    week = 4  # next week: always in the future, whatever day the suite runs
    return client.get(f"/api/week/{week}", params={"today": T}).json()["week_plan"]


def _bytes():
    return json.dumps(deps.load_state(H.UID), sort_keys=True)


def _bodies(plan):
    day = next(d for d in H.days(plan) if len(d["sessions"]) < 3)
    slot = next(s for s in ("morning", "lunch", "evening") if s not in [x["slot"] for x in day["sessions"]])
    edited = next(d for d in H.days(plan) if d["sessions"])
    row = edited["sessions"][0]["resolved"]["resolved_session"]["exercise_instances"][0]
    return {
        "/api/replanner/quick-add": {"session_id": "core_training", "target_date": day["date"], "slot": slot,
                                     "location": "home", "today": T},
        "/api/session/edit-exercise": {"date": edited["date"], "session_index": 0, "exercise_index": 0,
                                       "exercise_id": row["exercise_id"], "notes": "quiet feet", "today": T},
    }


@pytest.mark.parametrize("path", ["/api/replanner/quick-add", "/api/session/edit-exercise"])
def test_same_answer_nothing_saved(plan, path):
    body = {**_bodies(plan)[path], "week_plan": plan, "base_revision": plan["plan_revision"]}
    before = _bytes()
    preview = client.post(path, json={**deepcopy(body), "dry_run": True})
    assert preview.status_code == 200, preview.text
    assert _bytes() == before
    real = client.post(path, json=body)
    assert real.status_code == 200, real.text
    assert _bytes() != before
    assert preview.json() == real.json()


@pytest.mark.parametrize("path", ["/api/replanner/quick-add", "/api/session/edit-exercise"])
def test_a_stale_copy_is_refused_only_when_it_would_be_saved(plan, path):
    body = {**_bodies(plan)[path], "week_plan": plan, "base_revision": plan["plan_revision"] + 5}
    assert client.post(path, json={**deepcopy(body), "dry_run": True}).status_code == 200
    assert client.post(path, json=body).status_code == 409


def test_a_dry_run_is_validated_like_a_real_call(plan):
    body = {**_bodies(plan)["/api/session/edit-exercise"], "week_plan": plan, "dry_run": True}
    assert client.post("/api/session/edit-exercise", json={**body, "exercise_index": 99}).status_code == 422
    add = {**_bodies(plan)["/api/replanner/quick-add"], "week_plan": plan, "dry_run": True}
    day = next(d for d in H.days(plan) if d["sessions"])
    taken = {**add, "target_date": day["date"], "slot": day["sessions"][0]["slot"]}
    assert client.post("/api/replanner/quick-add", json=taken).status_code == 422


def test_week_four_is_next_week(plan):
    assert plan["start_date"] == H.iso(H.MONDAY + timedelta(days=7))


def test_the_dry_run_of_a_skip_shows_the_week_as_the_real_call_leaves_it(plan):
    """The copy of a key session comes after the events: its place, its
    exercises and its alerts were only visible once saved."""
    seen = 0
    for d in H.days(plan):
        for s in d["sessions"]:
            body = {"events": [{"event_type": "mark_skipped", "date": d["date"], "slot": s["slot"],
                                "session_ref": s["session_id"]}], "week_plan": plan, "today": T}
            before = _bytes()
            dry = client.post("/api/replanner/events", json={**deepcopy(body), "dry_run": True}).json()
            assert _bytes() == before
            assert ("after_auto" in dry) is bool(dry["would_auto_reschedule"])
            if "after_auto" not in dry:
                continue
            seen += 1
            real = client.post("/api/replanner/events", json={**body, "base_revision": plan["plan_revision"]}).json()
            assert real["auto_reschedules"] == dry["would_auto_reschedule"]
            for key in ("guard_warnings", "week_guard_warnings", "key_status"):
                assert dry["after_auto"][key] == real[key], (s["session_id"], key)
            rows = lambda p: [(x["date"], y["slot"], y["session_id"], y.get("gym_id"),  # noqa: E731
                               [e["exercise_id"] for e in (y["resolved"] or {}).get("resolved_session", {}).get(
                                   "exercise_instances", [])] if y.get("resolved") else None)
                              for x in H.days(p) for y in x["sessions"]]
            assert rows(dry["after_auto"]["week_plan"]) == rows(real["week_plan"])
            deps.save_state(json.loads(before), H.UID)
    assert seen, "no automatic copy in the fixture week: the case is not covered"

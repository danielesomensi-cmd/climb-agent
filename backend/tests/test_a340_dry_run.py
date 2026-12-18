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
def plan():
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

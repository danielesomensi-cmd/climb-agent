"""B424 — a key session the athlete deletes does not come back where it was.

Daniele, 2026-12-16: «ho provato a eliminare l'allenamento della sera, non me
lo fa eliminare; volevo spostare quello di domani a oggi, non me lo fa
spostare». ``remove_session`` did remove the session; then A315 looked for the
first free slot from today on to put the lost key session back — and the first
free slot was the one it had just been deleted from. Same session, same slot,
at every attempt, and the slot never free for tomorrow's session.

Now a re-schedule (the A294 proposal and its A315 automatic application) never
uses the slot a session was deleted from, nor the day the same stimulus was
deleted from — the reading ``mark_skipped`` has always had.

Synthetic fixtures of A294 / A315 (SP week of 2026-10-05, tested athlete).
"""

from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

from backend.api import deps
from backend.api.main import app
from backend.engine import key_sessions_v1 as ks
from backend.engine import user_owned as uo
from backend.engine.replanner_v1 import apply_events
from backend.tests.test_a294_key_sessions import _state
from backend.tests.test_a315_auto_reschedule import _evening_only

WS = "2026-10-05"
TODAY = "2026-10-06"
FRI, SAT, SUN = "2026-10-09", "2026-10-10", "2026-10-11"
client = TestClient(app)


def _day(plan, d):
    return next(x for x in plan["weeks"][0]["days"] if x["date"] == d)


def _ids(plan, d):
    return [(s["slot"], s["session_id"]) for s in _day(plan, d)["sessions"]]


def _remove(ref, d=FRI, **kw):
    return {"event_type": "remove_session", "date": d, "session_ref": ref, **kw}


@pytest.fixture
def save(tmp_path, monkeypatch):
    from backend.engine import storage

    path = tmp_path / "user_state.json"
    monkeypatch.setattr(storage, "STATE_PATH", path)
    monkeypatch.setattr(deps, "STATE_PATH", path)
    monkeypatch.delenv("KEY_AUTO_RESCHEDULE", raising=False)

    def _save(st):
        st["current_week_plan"] = copy.deepcopy(st["week_plans"][WS])
        path.write_text(json.dumps(st))
        return st["week_plans"][WS]

    return _save


def _post(plan, *events, today=TODAY):
    r = client.post("/api/replanner/events", json={"week_plan": plan, "today": today, "events": list(events)})
    assert r.status_code == 200, r.text
    return r.json()


class TestDeleteStaysDeleted:
    @pytest.mark.parametrize("today", [TODAY, FRI])
    def test_the_slot_stays_empty(self, save, today):
        """The app sends the session id only; the day itself may be today."""
        body = _post(save(_evening_only(_state())), _remove("strength_long"), today=today)
        assert _ids(body["week_plan"], FRI) == []
        assert all(a["date"] != FRI for a in body["auto_reschedules"])
        assert _ids(deps.load_state(None)["week_plans"][WS], FRI) == []

    def test_another_slot_of_the_same_day_is_not_used(self, save):
        """Lunch is free too: the delete says that day does not work."""
        body = _post(save(_state()), _remove("strength_long"))
        assert _ids(body["week_plan"], FRI) == []

    def test_still_rescheduled_on_another_day(self, save):
        """A315 is not switched off: Sunday's non-key session makes room."""
        body = _post(save(_evening_only(_state())), _remove("strength_long"))
        assert [(a["date"], a["slot"], a["session_id"]) for a in body["auto_reschedules"]] == \
            [(SUN, "evening", "strength_long")]

    def test_the_freed_slot_takes_the_session_of_another_day(self, save):
        """The second half of the report: tomorrow's session moved there."""
        body = _post(save(_evening_only(_state())), _remove("strength_long"))
        body = _post(body["week_plan"], {"event_type": "move_session", "from_date": SAT, "from_slot": "evening",
                                         "to_date": FRI, "to_slot": "evening"})
        assert _ids(body["week_plan"], FRI) == [("evening", "technique_focus_gym")]

    def test_the_users_own_key_session(self, save):
        """A key session the user had moved there is an owned removal (B382:
        no emptied slot for a regeneration) — it must not come back either."""
        st = _evening_only(_state())
        _day(st["week_plans"][WS], FRI)["sessions"][0]["constraints_applied"] = ["user_moved"]
        body = _post(save(st), _remove("strength_long"))
        assert _ids(body["week_plan"], FRI) == []
        rec = uo.removal_records(body["week_plan"])[0]
        assert rec["owned"] and rec["slot"] is None and rec["sat_in"] == "evening"

    def test_a_custom_that_carried_the_key(self, save):
        """The id of a custom names no stimulus: its slot is what protects."""
        st = _evening_only(_state())
        s = _day(st["week_plans"][WS], FRI)["sessions"][0]
        s.update(session_id="custom_cs_x", is_custom=True, name="Max",
                 exercises=[{"exercise_id": "max_hang_7s", "sets": 5, "work_seconds": 7},
                            {"exercise_id": "weighted_pullup", "sets": 4, "reps": 3}])
        body = _post(save(st), _remove("custom_cs_x"))
        assert _ids(body["week_plan"], FRI) == []


class TestProposals:
    def _removed(self, **over):
        st = _state()
        st["week_plans"][WS] = apply_events(st["week_plans"][WS], [_remove("strength_long")], today=TODAY)
        st.update(over)
        return st

    def test_the_proposal_card_agrees(self):
        props = ks.compute_key_status(self._removed(), TODAY)["proposals"]
        assert props and all(p["date"] != FRI for p in props)

    def test_legacy_record_without_the_slot_is_read_by_id(self):
        """App removals before B382 carry no ``removed_slot``."""
        st = self._removed()
        for a in st["week_plans"][WS]["adaptations"]:
            for k in ("removed_slot", "removed_owned"):
                (a.get("event") or {}).pop(k, None)
        assert uo.vacated_slots(uo.removal_records(st["week_plans"][WS])) == set()
        assert all(p["date"] != FRI for p in ks.compute_key_status(st, TODAY)["proposals"])

    def test_the_removal_of_another_stimulus_frees_the_rest_of_the_day(self):
        """Only the slot is taken out: a lunch removal leaves that evening usable."""
        st = _evening_only(_state())
        plan = st["week_plans"][WS]
        _day(plan, FRI)["sessions"] = []
        _day(plan, FRI)["sessions"].append({"slot": "lunch", "session_id": "prehab_maintenance",
                                            "tags": {"hard": False, "finger": False}})
        st["week_plans"][WS] = apply_events(plan, [_remove("prehab_maintenance")], today=TODAY)
        props = ks.compute_key_status(st, TODAY)["proposals"]
        assert [(p["date"], p["slot"]) for p in props if "finger_max" in p["keys"]] == [(FRI, "evening")]


class TestMoves:
    """Daniele, same evening: «guarda che non mi fa spostare neanche nello slot
    libero, non vorrei che le sessioni custom non mi permetta di spostarle»."""

    MON, WED = "2026-10-05", "2026-10-07"

    def _move(self, frm, to, slot="evening", to_slot="evening", **kw):
        return {"event_type": "move_session", "from_date": frm, "from_slot": slot,
                "to_date": to, "to_slot": to_slot, **kw}

    def test_a_key_session_moved_to_a_past_day_leaves_no_copy(self, save):
        """The first slots of the dialog were days already gone: there a planned
        session pays no debt, and A315 put a copy back where it had left."""
        body = _post(save(_evening_only(_state())), self._move(FRI, self.MON, to_slot="morning"))
        assert _ids(body["week_plan"], self.MON)[0] == ("morning", "strength_long")
        assert _ids(body["week_plan"], FRI) == []
        assert all((a["date"], a["slot"]) != (FRI, "evening") for a in body["auto_reschedules"])

    @pytest.mark.parametrize("to_day,to_slot", [
        (TODAY, "evening"), (FRI, "morning"), (FRI, "lunch"), (SAT, "lunch"), (SUN, "morning")])
    def test_a_custom_moves_to_any_free_slot(self, save, to_day, to_slot):
        st = _evening_only(_state())
        s = _day(st["week_plans"][WS], FRI)["sessions"][0]
        s.update(session_id="custom_cs_x", is_custom=True, custom_session_id="cs_x", name="Max", status="planned",
                 constraints_applied=["custom_add"],
                 exercises=[{"exercise_id": "max_hang_7s", "sets": 5, "work_seconds": 7},
                            {"exercise_id": "weighted_pullup", "sets": 4, "reps": 3}])
        body = _post(save(st), self._move(FRI, to_day, to_slot=to_slot, session_ref="custom_cs_x"))
        assert (to_slot, "custom_cs_x") in _ids(body["week_plan"], to_day)
        assert ("evening", "custom_cs_x") not in _ids(body["week_plan"], FRI)
        moved = next(x for x in _day(body["week_plan"], to_day)["sessions"] if x["session_id"] == "custom_cs_x")
        assert [e["exercise_id"] for e in moved["exercises"]] == ["max_hang_7s", "weighted_pullup"]
        assert (FRI, "evening") not in {(a["date"], a["slot"]) for a in body["auto_reschedules"]}

    def test_with_the_id_the_right_one_of_two_moves(self, save):
        """Two sessions in one slot (a generated one stacks on the plan): the
        slot alone takes the first, so the app sends the id too."""
        st = _evening_only(_state())
        _day(st["week_plans"][WS], FRI)["sessions"].insert(0, {
            "slot": "evening", "session_id": "generated_core", "is_custom": True, "status": "done",
            "exercises": [], "tags": {"hard": False, "finger": False}})
        body = _post(save(st), self._move(FRI, TODAY, session_ref="strength_long"))
        assert ("evening", "strength_long") in _ids(body["week_plan"], TODAY)
        assert _ids(body["week_plan"], FRI) == [("evening", "generated_core")]

    def test_the_source_of_another_stimulus_stays_usable(self):
        """A swap: what left the slot is not the key that may land there."""
        plan = apply_events(_state()["week_plans"][WS], [self._move(FRI, SUN, to_slot="lunch")], today=TODAY)
        recs = uo.removal_records(plan)
        assert uo.vacated_slots(recs, {"technique_focus_gym"}) == set()
        assert uo.vacated_slots(recs, {"strength_long"}) == {(FRI, "evening")}
        assert (FRI, "evening") in uo.slot_emptied(recs)

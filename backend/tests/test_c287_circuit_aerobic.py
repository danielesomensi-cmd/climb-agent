"""C287 — the boulder circuit is aerobic volume, not an all-out session
(climb-coach/bug-inbox 2026-11-14: ``boulder_circuit_main`` resolved
``thirty_thirty_intervals`` — all-out, RPE 9-10, fingers / elbows high — in a
block that asks for circuits at -3/-4 from flash, "no falling").

Option (i), Daniele 2026-11-29 («5 ok»):

- ``boulder_circuit_main`` picks among the aerobic climbing drills only (ARC,
  pyramid, 1-on-1-off, long threshold): ``domain`` aerobic_capacity, patterns
  continuous / intervals. The domain filter is the cap — an ``intensity_max``
  would open the B227 cascade, which fills the block with a non-climbing
  exercise when no wall is available.
- The circuit no longer carries the power-endurance key: ``power_endurance_gym``
  alone in ``session_ids`` and ``floor_candidates``. A power-endurance week
  that cannot hold two PE sessions says so (``unmet_stimulus``) instead of
  counting a circuit.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.engine import key_sessions_v1 as ks
from backend.engine import stimulus
from backend.tests.test_a300_complementary_slots import days_of, plan

REPO = Path(__file__).resolve().parents[2]
CIRCUIT = REPO / "backend" / "catalog" / "sessions" / "v1" / "boulder_circuit_gym.json"
AEROBIC = {
    "aerobic_pyramid_intervals", "arc_easy_traverse", "arc_training", "arc_training_progressive",
    "gym_arc_easy_volume", "one_on_one_off_intervals", "threshold_long_intervals",
}
ORDER = {"low": 0, "medium": 1, "high": 2, "max": 3}


def _main_block() -> dict:
    sess = json.loads(CIRCUIT.read_text(encoding="utf-8"))
    (block,) = [m for m in sess["modules"] if m.get("block_id") == "boulder_circuit_main"]
    return block


def _as_list(v):
    return v if isinstance(v, list) else [v]


def _pool() -> dict:
    """Every catalog exercise the block's filters admit (before equipment)."""
    f = _main_block()["selection"]["primary"]["filters"]
    cat = ks._load_exercise_catalog_file()
    return {
        eid: e for eid, e in cat.items()
        if set(_as_list(e.get("role"))) & set(f["role"])
        and set(_as_list(e.get("domain"))) & set(f["domain"])
        and e.get("pattern") in f["pattern"]
    }


class TestCatalog:
    def test_the_pool_is_the_aerobic_drills(self):
        assert set(_pool()) == AEROBIC

    def test_no_candidate_is_above_medium_or_a_power_endurance_or_limit_drill(self):
        # Guard for future catalog additions: a high aerobic drill, or one in a
        # key family, must not slip into the circuit.
        for eid, e in _pool().items():
            assert ORDER[e.get("intensity_level", "low")] <= ORDER["medium"], eid
            assert stimulus.stimulus_of(eid) is None, eid
            assert eid not in stimulus.FINGER_HARD_LIBRARY_IDS, eid

    def test_no_candidate_needs_a_rope(self):
        for eid, e in _pool().items():
            assert "gym_routes" not in (e.get("equipment_required") or []), eid
            assert "gym_boulder" in (e.get("equipment_required_any") or []), eid

    def test_no_intensity_max_cascade(self):
        assert "intensity_max" not in _main_block()["selection"]["primary"]["filters"]

    def test_power_endurance_key_is_the_pe_session_only(self):
        row = {r["key"]: r for r in ks.phase_requirements("power_endurance")}["power_endurance"]
        assert row["session_ids"] == ["power_endurance_gym"]
        assert row["floor_candidates"] == ["power_endurance_gym"]
        assert row["floor_target"] == 2

    def test_a_planned_circuit_does_not_deliver_power_endurance(self):
        cat = ks._load_exercise_catalog_file()
        row = {r["key"]: r for r in ks.phase_requirements("power_endurance")}["power_endurance"]
        planned = {"session_id": "boulder_circuit_gym", "slot": "evening", "status": "planned"}
        assert not ks.session_delivers(row, planned, cat)
        assert ks.session_delivers(row, {**planned, "session_id": "power_endurance_gym"}, cat)


class TestResolution:
    @pytest.mark.parametrize("d", ["2026-10-05", "2026-10-12", "2026-10-19", "2026-11-02",
                                   "2026-12-06", "2026-12-08"])
    def test_the_gym_circuit_resolves_an_aerobic_drill(self, d):
        from backend.tests.test_a290_phase_anchor import _base_state, _resolve

        r = _resolve(_base_state(), "boulder_circuit_gym", d, loc="gym", gid="blocx")
        assert r["resolution_status"] == "success"
        inst = r["resolved_session"]["exercise_instances"]
        main = [i["exercise_id"] for i in inst if i.get("block_uid", "").endswith("boulder_circuit_main")
                or i.get("block_id") == "boulder_circuit_main"]
        assert main and set(main) <= AEROBIC, main
        fams = stimulus.session_stimuli({"session_id": "boulder_circuit_gym",
                                         "resolved": r, "exercises": inst})
        assert "power_endurance" not in fams and "limit_power" not in fams


class TestPlanner:
    @pytest.mark.parametrize("start", ("2026-10-19", "2026-10-26", "2026-11-02"))
    def test_boulder_power_endurance_week_holds_two_pe_sessions(self, start):
        wp = plan("power_endurance", start_date=start, discipline="boulder")
        sids = [s["session_id"] for d in days_of(wp) for s in d["sessions"]]
        assert sids.count("power_endurance_gym") == 2
        assert "boulder_circuit_gym" not in sids
        assert not any(u.get("stimulus") == "power_endurance" for u in wp["unmet_stimulus"])

    def test_a_week_that_cannot_hold_two_says_so(self):
        prefs = {"target_training_days_per_week": 6, "hard_day_cap_per_week": 1,
                 "complementary_rotation": ["legs", "hiit", "z2", "upper_push_arms"]}
        wp = plan("power_endurance", prefs=prefs)
        (row,) = [u for u in wp["unmet_stimulus"] if u.get("stimulus") == "power_endurance"]
        assert (row["placed"], row["target"]) == (1, 2)

"""A333 — finger maintenance inside the limit session in PE and performance.

Coach bug-inbox 2026-11-29: in the performance phase the engine planned no
max hang for 14 days (and in power endurance it never had: the two max hangs
of Nov 2026 were customs). Daniele, 29/11: «controlled hangboard work matters
to me». Decision (29/11, option C of the Phase-1 analysis): one short max-hang
dose — 3 x 7 s at the anchored phase load — inside ``limit_boulder_gym``,
after the finger ramp-up and before the limit attempts, only in
power_endurance and performance and only for an athlete with a tested finger
max.

The mechanism is a catalog key, ``active_when`` (``phases`` / ``tested``),
read by ``resolve_session._module_active``: a module whose condition does not
hold leaves nothing in the output, so every other phase is unchanged.
"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from backend.engine.resolve_session import _module_active, resolve_session

REPO = Path(__file__).resolve().parents[2]
EXERCISES = "backend/catalog/exercises/v1/exercises.json"

MC = {"start_date": "2026-09-07", "end_date": "2026-12-06", "phases": [
    {"phase_id": "base", "start_week": 1, "end_week": 2, "duration_weeks": 2},
    {"phase_id": "strength_power", "start_week": 3, "end_week": 6, "duration_weeks": 4},
    {"phase_id": "power_endurance", "start_week": 7, "end_week": 9, "duration_weeks": 3},
    {"phase_id": "performance", "start_week": 10, "end_week": 12, "duration_weeks": 3},
    {"phase_id": "deload", "start_week": 13, "end_week": 13, "duration_weeks": 1}]}

DATES = {
    "strength_power": "2026-10-07",
    "power_endurance": "2026-10-28",
    "performance": "2026-11-18",
    "deload": "2026-12-02",
}

GYM = ["gym_boulder", "hangboard", "pullup_bar", "spraywall", "board_kilter", "dumbbell"]
GYM_NO_HANGBOARD = ["gym_boulder", "pullup_bar", "spraywall", "board_kilter", "dumbbell"]

TEST_116 = {"date": "2026-09-24", "setup": {"hang_seconds": 7}, "test_id": "max_hang_7s_total_load",
            "exercise_id": "max_hang_7s", "bodyweight_kg": 76.0, "total_load_kg": 116.0,
            "external_load_kg": 40.0}


def _state(date: str, *, tested: bool = True, equipment=GYM) -> dict:
    st = {
        "bodyweight_kg": 78.0,
        "body": {"weight_kg": 78.0, "age": 40},
        "macrocycle": copy.deepcopy(MC),
        "assessment": {"experience": {"climbing_years": 16},
                       "grades": {"boulder_max_rp": "7B", "boulder_max_os": "7A",
                                  "lead_max_rp": "8a+", "lead_max_os": "7b"}},
        "equipment": {"home": [], "gyms": [{"gym_id": "g", "name": "Gym", "equipment": list(equipment)}]},
        "working_loads": {"entries": [], "rules": {}},
        "context": {"location": "gym", "gym_id": "g", "target_date": date, "date": date},
    }
    if tested:
        st["tests"] = {"max_strength": [copy.deepcopy(TEST_116)]}
        st["baselines"] = {"hangboard": [{"grip": "half_crimp", "source": "test", "edge_mm": 20,
                                          "updated_at": "2026-09-24", "hang_seconds": 7,
                                          "max_total_load_kg": 116.0}]}
        st["assessment"]["tests_source"] = {"max_hang_20mm_7s_total_kg": "measured"}
    return st


def _resolve(state: dict, sid: str = "limit_boulder_gym") -> dict:
    r = resolve_session(
        str(REPO), f"backend/catalog/sessions/v1/{sid}.json", "backend/catalog/templates", EXERCISES, "",
        user_state_override=state, write_output=False,
    )
    r.pop("generated_at", None)
    return r


def _instances(r: dict) -> list:
    return r["resolved_session"]["exercise_instances"]


def _ids(r: dict) -> list:
    return [i["exercise_id"] for i in _instances(r)]


def _block_ids(r: dict) -> list:
    return [b.get("block_id") for b in r["resolved_session"].get("blocks") or []]


# ---------------------------------------------------------------------------
# 1. _module_active — the condition itself
# ---------------------------------------------------------------------------

class TestModuleActive:
    COND = {"phases": ["power_endurance", "performance"], "tested": "finger"}

    @pytest.mark.parametrize("phase,expected", [
        ("strength_power", False), ("power_endurance", True), ("performance", True), ("deload", False)])
    def test_phase(self, phase, expected):
        d = DATES[phase]
        assert _module_active(self.COND, user_state=_state(d), target_date=d) is expected

    def test_untested_athlete(self):
        d = DATES["performance"]
        assert _module_active(self.COND, user_state=_state(d, tested=False), target_date=d) is False

    def test_phases_only(self):
        d = DATES["performance"]
        assert _module_active({"phases": ["performance"]}, user_state=_state(d, tested=False), target_date=d)

    @pytest.mark.parametrize("cond", [
        {"phases": ["performance"], "unknown": 1},   # unknown key
        {"tested": "elbow"},                         # unknown axis
        {"phases": "performance"},                   # not a list
        None, [], "performance",
    ])
    def test_malformed_is_fail_closed(self, cond):
        d = DATES["performance"]
        assert _module_active(cond, user_state=_state(d), target_date=d) is False

    def test_no_state_or_date(self):
        d = DATES["performance"]
        assert _module_active(self.COND, user_state=None, target_date=d) is False
        assert _module_active(self.COND, user_state=_state(d), target_date=None) is False


# ---------------------------------------------------------------------------
# 2. limit_boulder_gym — where the max hang is, and where it is not
# ---------------------------------------------------------------------------

class TestLimitSession:
    @pytest.mark.parametrize("phase", ["power_endurance", "performance"])
    def test_three_by_seven_seconds_in_pe_and_performance(self, phase):
        r = _resolve(_state(DATES[phase]))
        hangs = [i for i in _instances(r) if i["exercise_id"] == "max_hang_7s"]
        assert len(hangs) == 1
        p = hangs[0]["prescription"]
        assert (p["sets"], p["work_seconds"], p["rest_between_sets_seconds"]) == (3, 7, 180)

    @pytest.mark.parametrize("phase", ["power_endurance", "performance"])
    def test_after_the_ramp_up_before_the_limit_attempts(self, phase):
        ids = _ids(_resolve(_state(DATES[phase])))
        assert ids.index("hang_rampup_progressive") < ids.index("max_hang_7s")
        limit = next(i for i, x in enumerate(ids) if x in ("limit_bouldering", "spray_wall_limit",
                                                           "board_limit_boulders"))
        assert ids.index("max_hang_7s") < limit

    def test_the_load_is_the_anchored_phase_load(self):
        # Performance: 116 kg tested, no working load yet → the cold target of
        # the phase, never above the 95 % cap (110.2 kg).
        r = _resolve(_state(DATES["performance"]))
        hang = next(i for i in _instances(r) if i["exercise_id"] == "max_hang_7s")
        sug = hang.get("suggested") or {}
        total = sug.get("target_total_load_kg")
        assert total is not None and 0 < total <= 0.95 * 116 + 0.5

    @pytest.mark.parametrize("phase", ["strength_power", "deload"])
    def test_absent_in_the_other_phases(self, phase):
        r = _resolve(_state(DATES[phase]))
        assert "max_hang_7s" not in _ids(r)
        assert "finger_max_maintenance" not in _block_ids(r)

    def test_absent_for_an_untested_athlete(self):
        r = _resolve(_state(DATES["performance"], tested=False))
        assert "max_hang_7s" not in _ids(r)

    def test_skipped_without_a_hangboard(self):
        r = _resolve(_state(DATES["performance"], equipment=GYM_NO_HANGBOARD))
        assert "max_hang_7s" not in _ids(r)

    def test_other_phases_resolve_as_without_the_block(self):
        """Strength-power: the resolution is identical to the catalog session
        with the A333 block removed (the gate leaves no trace)."""
        import json
        import backend.engine.resolve_session as rs

        d = DATES["strength_power"]
        with_block = _resolve(_state(d))
        orig = rs.load_json

        def _without(path):
            data = orig(path)
            if str(path).endswith("sessions/v1/limit_boulder_gym.json"):
                data = json.loads(json.dumps(data))
                data["modules"] = [m for m in data["modules"]
                                   if not (isinstance(m, dict) and m.get("block_id") == "finger_max_maintenance")]
            return data

        rs.load_json = _without
        try:
            without_block = _resolve(_state(d))
        finally:
            rs.load_json = orig
        assert with_block == without_block

    def test_deterministic(self):
        s = _state(DATES["performance"])
        assert _resolve(copy.deepcopy(s)) == _resolve(copy.deepcopy(s))

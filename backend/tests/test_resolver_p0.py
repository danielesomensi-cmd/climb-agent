from __future__ import annotations
import json
import os
import sys
import unittest
from copy import deepcopy

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, REPO_ROOT)

from backend.engine.resolve_session import resolve_session  # noqa: E402


def load_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def make_user_state(
    base_user_state: dict,
    *,
    location: str,
    gym_id: str | None = None,
    home_equipment: list[str] | None = None,
    gym_equipment_override: dict[str, list[str]] | None = None,
):
    us = deepcopy(base_user_state)
    us.setdefault("context", {})
    us["context"]["location"] = location
    us["context"]["gym_id"] = gym_id

    if home_equipment is not None:
        us.setdefault("equipment", {})
        us["equipment"]["home"] = home_equipment

    if gym_equipment_override:
        us.setdefault("equipment", {})
        gyms = us["equipment"].get("gyms", [])
        for g in gyms:
            gid = g.get("gym_id")
            if gid in gym_equipment_override:
                g["equipment"] = gym_equipment_override[gid]
    return us


def make_session_file(
    *,
    session_id: str,
    context_location: str,
    context_gym_id: str | None,
    finger_module_required: bool,
):
    return {
        "id": session_id,
        "version": "1.0",
        "context": {"location": context_location, "gym_id": context_gym_id},
        "modules": [
            {"template_id": "general_warmup", "version": "v1", "required": True},
            {"template_id": "finger_max_strength", "version": "v1", "required": finger_module_required},
            {"template_id": "core_short", "version": "v1", "required": False},
        ],
    }


def resolve_limit_boulder_with_equipment(base_user_state: dict, equipment: list[str]):
    """Resolve the real limit_boulder_gym session with a given gym equipment list."""
    us = make_user_state(
        base_user_state,
        location="gym",
        gym_id="blocx",
        gym_equipment_override={"blocx": equipment},
    )
    return resolve_session(
        repo_root=REPO_ROOT,
        session_path="backend/catalog/sessions/v1/limit_boulder_gym.json",
        templates_dir="backend/catalog/templates",
        exercises_path="backend/catalog/exercises/v1/exercises.json",
        out_path="output/__test_limit_boulder_out.json",
        user_state_override=us,
        write_output=False,
    )


class TestResolverP0Determinism(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_user_state = load_json(os.path.join(REPO_ROOT, "backend", "tests", "fixtures", "test_user_state.json"))

    def assert_filter_trace_present(self, out: dict):
        for b in out["resolved_session"]["blocks"]:
            self.assertIn("filter_trace", b, f"Missing filter_trace: {b.get('block_uid')}")
            ft = b["filter_trace"]
            self.assertIn("p_stage", ft, f"Missing filter_trace.p_stage: {b.get('block_uid')}")
            self.assertIn("counts", ft, f"Missing filter_trace.counts: {b.get('block_uid')}")




    def run_resolve(self, user_state_override: dict, session_obj: dict):
        rel_session_path = os.path.join("catalog", "sessions", "v1", f"__test__{session_obj['id']}.json")
        abs_session_path = os.path.join(REPO_ROOT, rel_session_path)
        write_json(abs_session_path, session_obj)

        try:
            out = resolve_session(
                repo_root=REPO_ROOT,
                session_path=rel_session_path,
                templates_dir="backend/catalog/templates",
                exercises_path="backend/catalog/exercises/v1/exercises.json",
                out_path="output/__test_out.json",
                user_state_override=user_state_override,
                write_output=False,
            )
        finally:
            if os.path.exists(abs_session_path):
                os.remove(abs_session_path)
        return out

    def assert_no_silent_blocks(self, out: dict):
        blocks = out["resolved_session"]["blocks"]
        for b in blocks:
            self.assertIsNotNone(b.get("status"), f"Silent block: {b.get('block_uid')}")

    def test_home_no_hangboard_optional_finger(self):
        us = make_user_state(
            self.base_user_state,
            location="home",
            gym_id=None,
            home_equipment=["pullup_bar", "dumbbell", "band"],  # no hangboard
        )
        sess = make_session_file(
            session_id="home_no_hb",
            context_location="home",
            context_gym_id=None,
            finger_module_required=False,
        )
        out = self.run_resolve(us, sess)
        self.assertEqual(out["resolution_status"], "success")
        self.assert_no_silent_blocks(out)
        self.assert_filter_trace_present(out)


    def test_home_hangboard_required_finger(self):
        us = make_user_state(self.base_user_state, location="home", gym_id=None)
        sess = make_session_file(
            session_id="home_hb",
            context_location="home",
            context_gym_id=None,
            finger_module_required=True,
        )
        out = self.run_resolve(us, sess)
        self.assertEqual(out["resolution_status"], "success")
        self.assert_no_silent_blocks(out)
        self.assert_filter_trace_present(out)


        ids = [x["exercise_id"] for x in out["resolved_session"]["exercise_instances"]]
        self.assertTrue(any(i for i in ids), "No exercises resolved at all.")

    def test_gym_blocx(self):
        us = make_user_state(self.base_user_state, location="gym", gym_id="blocx")
        sess = make_session_file(
            session_id="gym_blocx",
            context_location="gym",
            context_gym_id="blocx",
            finger_module_required=True,
        )
        out = self.run_resolve(us, sess)
        self.assertEqual(out["resolution_status"], "success")
        self.assert_no_silent_blocks(out)
        self.assertEqual(out["context"]["gym_id"], "blocx")

    def test_gym_blocx_plus_campus_board(self):
        gyms = self.base_user_state.get("equipment", {}).get("gyms", [])
        blocx = next((g for g in gyms if g.get("gym_id") == "blocx"), None)
        base_eq = deepcopy(blocx.get("equipment", []) if blocx else [])
        if "campus_board" not in base_eq:
            base_eq.append("campus_board")

        us = make_user_state(
            self.base_user_state,
            location="gym",
            gym_id="blocx",
            gym_equipment_override={"blocx": base_eq},
        )
        sess = make_session_file(
            session_id="gym_pang",
            context_location="gym",
            context_gym_id="blocx",
            finger_module_required=True,
        )
        out = self.run_resolve(us, sess)
        self.assertEqual(out["resolution_status"], "success")
        self.assert_no_silent_blocks(out)
        self.assert_filter_trace_present(out)
        self.assertIn("campus_board", out["context"]["available_equipment"])

    def test_outdoor_optional_finger(self):
        us = make_user_state(self.base_user_state, location="outdoor", gym_id=None)
        sess = make_session_file(
            session_id="outdoor",
            context_location="outdoor",
            context_gym_id=None,
            finger_module_required=False,
        )
        out = self.run_resolve(us, sess)
        self.assertEqual(out["resolution_status"], "success")
        self.assert_no_silent_blocks(out)

    def test_outdoor_performance_day_optional_finger(self):
        us = make_user_state(self.base_user_state, location="outdoor", gym_id=None)
        sess = make_session_file(
            session_id="outdoor_perf",
            context_location="outdoor",
            context_gym_id=None,
            finger_module_required=False,
        )
        sess["intent"] = {"performance_day": True}

        out = self.run_resolve(us, sess)
        self.assertEqual(out["resolution_status"], "success")
        self.assert_no_silent_blocks(out)
        self.assert_filter_trace_present(out)


    def _limit_projecting_block(self, out: dict) -> dict:
        return next(b for b in out["resolved_session"]["blocks"] if b.get("block_uid") == "inline.limit_projecting")

    def test_gym_limit_bouldering_selected_with_spraywall(self):
        out = resolve_limit_boulder_with_equipment(self.base_user_state, ["spraywall"])
        self.assertEqual(out["resolution_status"], "success")
        ids = [x["exercise_id"] for x in out["resolved_session"]["exercise_instances"]]
        self.assertIn("limit_bouldering", ids)

    def test_gym_limit_bouldering_selected_with_board_kilter(self):
        out = resolve_limit_boulder_with_equipment(self.base_user_state, ["board_kilter"])
        self.assertEqual(out["resolution_status"], "success")
        ids = [x["exercise_id"] for x in out["resolved_session"]["exercise_instances"]]
        self.assertTrue(
            "limit_bouldering" in ids or "board_limit_boulders" in ids,
            f"Expected a limit bouldering exercise, got {ids}",
        )

    def test_gym_limit_bouldering_selected_with_gym_boulder(self):
        out = resolve_limit_boulder_with_equipment(self.base_user_state, ["gym_boulder"])
        self.assertEqual(out["resolution_status"], "success")
        ids = [x["exercise_id"] for x in out["resolved_session"]["exercise_instances"]]
        self.assertIn("limit_bouldering", ids)

    def test_gym_limit_bouldering_skipped_without_required_any_equipment(self):
        out = resolve_limit_boulder_with_equipment(self.base_user_state, ["hangboard"])
        self.assertEqual(out["resolution_status"], "success")
        ids = [x["exercise_id"] for x in out["resolved_session"]["exercise_instances"]]
        self.assertNotIn("limit_bouldering", ids)
        # power_pullups_explosive is now strength_general (not "power"), so it must NOT appear
        # in the limit_projecting block — it belongs in supplementary_pulling
        self.assertNotIn("power_pullups_explosive", ids)
        # The inline limit_projecting block still resolves to something (filters drop — expected)
        main_block = self._limit_projecting_block(out)
        self.assertEqual(main_block.get("status"), "selected")


class TestResolverInlineBlocks(unittest.TestCase):
    """Tests for inline block resolution (F1 fix)."""

    @classmethod
    def setUpClass(cls):
        cls.base_user_state = load_json(os.path.join(REPO_ROOT, "backend", "tests", "fixtures", "test_user_state.json"))

    def _resolve_real_session(self, session_id: str, location: str = "gym", gym_id: str = "blocx"):
        us = make_user_state(self.base_user_state, location=location, gym_id=gym_id)
        return resolve_session(
            repo_root=REPO_ROOT,
            session_path=f"backend/catalog/sessions/v1/{session_id}.json",
            templates_dir="backend/catalog/templates",
            exercises_path="backend/catalog/exercises/v1/exercises.json",
            out_path="output/__test_inline_out.json",
            user_state_override=us,
            write_output=False,
        )

    def test_inline_block_power_endurance_gym(self):
        out = self._resolve_real_session("power_endurance_gym")
        self.assertEqual(out["resolution_status"], "success")
        n = len(out["resolved_session"]["exercise_instances"])
        self.assertGreaterEqual(n, 3, f"power_endurance_gym: {n} exercises, expected ≥3")
        # Must have an inline-resolved PE exercise
        inline_blocks = [b for b in out["resolved_session"]["blocks"] if b.get("block_uid", "").startswith("inline.")]
        self.assertGreater(len(inline_blocks), 0, "No inline blocks resolved")

    def test_inline_block_technique_focus_gym(self):
        out = self._resolve_real_session("technique_focus_gym")
        self.assertEqual(out["resolution_status"], "success")
        n = len(out["resolved_session"]["exercise_instances"])
        self.assertGreaterEqual(n, 3, f"technique_focus_gym: {n} exercises, expected ≥3")

    def test_inline_block_endurance_aerobic_gym(self):
        out = self._resolve_real_session("endurance_aerobic_gym")
        self.assertEqual(out["resolution_status"], "success")
        n = len(out["resolved_session"]["exercise_instances"])
        self.assertGreaterEqual(n, 3, f"endurance_aerobic_gym: {n} exercises, expected ≥3")

    def test_inline_block_prehab_maintenance_home(self):
        out = self._resolve_real_session("prehab_maintenance", location="home", gym_id=None)
        self.assertEqual(out["resolution_status"], "success")
        n = len(out["resolved_session"]["exercise_instances"])
        self.assertGreaterEqual(n, 3, f"prehab_maintenance: {n} exercises, expected ≥3")
        # All blocks should be inline
        for b in out["resolved_session"]["blocks"]:
            self.assertTrue(b["block_uid"].startswith("inline."), f"Expected inline block: {b['block_uid']}")

    def test_inline_block_deterministic(self):
        out_a = self._resolve_real_session("prehab_maintenance", location="home", gym_id=None)
        out_b = self._resolve_real_session("prehab_maintenance", location="home", gym_id=None)
        ids_a = [e["exercise_id"] for e in out_a["resolved_session"]["exercise_instances"]]
        ids_b = [e["exercise_id"] for e in out_b["resolved_session"]["exercise_instances"]]
        self.assertEqual(ids_a, ids_b, "Inline block resolution is not deterministic")

    def test_inline_block_has_filter_trace(self):
        out = self._resolve_real_session("prehab_maintenance", location="home", gym_id=None)
        for b in out["resolved_session"]["blocks"]:
            self.assertIn("filter_trace", b, f"Missing filter_trace: {b.get('block_uid')}")
            ft = b["filter_trace"]
            self.assertIn("p_stage", ft)
            self.assertIn("counts", ft)


class TestResolverHomewallEquipment(unittest.TestCase):
    """B137b: homewall implies gym_boulder in resolver equipment."""

    @classmethod
    def setUpClass(cls):
        cls.base_user_state = load_json(os.path.join(REPO_ROOT, "backend", "tests", "fixtures", "test_user_state.json"))

    def _resolve(self, session_id: str, location: str, home_equipment: list[str] | None = None, gym_id: str | None = None):
        us = make_user_state(self.base_user_state, location=location, gym_id=gym_id, home_equipment=home_equipment)
        return resolve_session(
            repo_root=REPO_ROOT,
            session_path=f"backend/catalog/sessions/v1/{session_id}.json",
            templates_dir="backend/catalog/templates",
            exercises_path="backend/catalog/exercises/v1/exercises.json",
            out_path="output/__test_homewall_out.json",
            user_state_override=us,
            write_output=False,
        )

    def test_homewall_boulder_circuit_has_climbing_exercises(self):
        """A boulder session at home WITH homewall should include climbing exercises requiring gym_boulder.

        C287: the vehicle is power_endurance_gym — boulder_circuit_gym is
        aerobic only now, and no aerobic climbing exercise allows ``home``."""
        out = self._resolve("power_endurance_gym", location="home",
                            home_equipment=["hangboard", "pullup_bar", "homewall"])
        self.assertEqual(out["resolution_status"], "success")
        exercises = out["resolved_session"]["exercise_instances"]
        exercise_ids = [e["exercise_id"] for e in exercises]
        # B162: boulder_circuit_gym now also matches climbing_intervals exercises
        gym_boulder_exercises = {"arc_easy_traverse", "linked_boulders", "flag_practice",
                                 "freeze_drill", "twist_lock_drill",
                                 "aerobic_pyramid_intervals", "emom_bouldering",
                                 "four_by_four_bouldering", "linked_boulders_circuit",
                                 "one_on_one_off_intervals"}
        found = [eid for eid in exercise_ids if eid in gym_boulder_exercises]
        self.assertGreater(len(found), 0,
                           f"Boulder Circuit at home with homewall should include exercises needing "
                           f"gym_boulder, got: {exercise_ids}")

    def test_no_homewall_boulder_circuit_no_climbing(self):
        """Boulder Circuit at home WITHOUT homewall should have no gym_boulder exercises."""
        out = self._resolve("boulder_circuit_gym", location="home",
                            home_equipment=["hangboard", "pullup_bar"])
        exercises = out["resolved_session"]["exercise_instances"]
        for e in exercises:
            eq_req = e.get("equipment_required", [])
            self.assertNotIn("gym_boulder", eq_req,
                             f"Exercise {e['exercise_id']} requires gym_boulder but user has no homewall")

    def test_gym_sessions_unchanged(self):
        """Gym resolution should not be affected by homewall logic."""
        out = self._resolve("boulder_circuit_gym", location="gym", gym_id="blocx")
        self.assertEqual(out["resolution_status"], "success")
        exercises = out["resolved_session"]["exercise_instances"]
        self.assertGreater(len(exercises), 0)

    def test_technique_focus_at_home_still_works(self):
        """Technique Focus at home should work regardless (regression)."""
        out = self._resolve("technique_focus_gym", location="home",
                            home_equipment=["hangboard", "pullup_bar", "homewall"])
        self.assertEqual(out["resolution_status"], "success")
        exercises = out["resolved_session"]["exercise_instances"]
        self.assertGreater(len(exercises), 0)

    def test_homewall_does_not_add_gym_routes(self):
        """Homewall should NOT imply gym_routes — no rope at home."""
        from backend.engine.resolve_session import get_location_equipment
        us = make_user_state(self.base_user_state, location="home",
                             home_equipment=["hangboard", "pullup_bar", "homewall"])
        session = {"context": {"location": "home"}}
        _loc, equipment = get_location_equipment(us, session)
        self.assertIn("gym_boulder", equipment)
        self.assertNotIn("gym_routes", equipment)


if __name__ == "__main__":
    unittest.main()

"""A318 — the fifth lunch family: shoulders, triceps, biceps + handstand.

Daniele (2026-10-17) enabled a fifth complementary lunch (Monday, 45', gym
"Work"). With the four A300 families one of them repeats; he asked for a fifth:
"mettiamo tricipiti, bicipiti, spalle e handstand".

What is pinned here:

1. catalog — ``arms_shoulders_handstand_lunch`` is a supplementary lunch
   session like the C274 ones (no climbing / finger load, meta == catalog,
   in no phase pool), loads only from ``external_load`` exercises;
2. resolution — at the Work gym it resolves to the intended exercises in every
   phase, the handstand at the end (D287: Daniele, 2026-10-25, "handstand
   solo alla fine, non mi piace farla quando c'è troppa gente") — after the
   four lifts, the wall hold as the very last row — inside the lunch budget,
   deterministically; a deload week drops one set from every lift (A312);
3. engine — ``arms_shoulders`` is a valid family, carries the biceps rule
   (curl → not in the 24 h before a heavy pull), and is opt-in: the default
   rotation is still the four A300 families, so every other user is unchanged
   (the A300 identity digests stay the other guard of that);
4. placement — five lunches with the five families get five different
   families, in rotation order when no rule is in the way.

C290 (D291-09, 2026-12-17): the triceps and biceps blocks are no longer pinned
— they are ``phase_anchor`` blocks, one exercise per training phase (the same
all phase long, so the load still progresses), never the push lunch's in that
phase. Performance and deload keep the pre-C290 exercises (overhead extension,
hammer curl), so ``EXPECTED`` / ``DANIELE_EXPECTED`` still hold there for a
tested athlete; an untested athlete gets a free pick in the same pools.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.engine import complementary_v1 as cv
from backend.engine.custom_session import estimate_custom_session_duration
from backend.engine.equipment_utils import KNOWN_EQUIPMENT_KEYS
from backend.engine.macrocycle_v1 import _build_session_pool
from backend.engine.planner_v2 import _SESSION_META
from backend.engine.resolve_session import resolve_session
from backend.engine.stimulus import is_finger_hard_session, is_pulling_hard_session, session_stimuli
from backend.tests import b413_lunch_golden_cases as lg
from backend.tests import test_a300_complementary_slots as a300

REPO = Path(__file__).resolve().parents[2]
SESSIONS = REPO / "backend" / "catalog" / "sessions" / "v1"
EXERCISES = "backend/catalog/exercises/v1/exercises.json"
SID = "arms_shoulders_handstand_lunch"
PHASES = ("base", "strength_power", "power_endurance", "performance", "deload")

#: Daniele's lunch gym "Work" (gym_id 3c7f08e0 in production), as in C275.
WORK = ["barbell", "cable_machine", "leg_press", "bench", "dumbbell", "pullup_bar", "weight",
        "resistance_band", "rings", "ab_wheel", "foam_roller", "treadmill"]

EXPECTED = [
    "general_pulse_raise",
    "mobility_thoracic_shoulders_flow",
    # B417: the press declares after_warmup (heaviest lift, fresh shoulders) ...
    "overhead_press",
    # ... the floor core (C279) and the arm lifts follow the generic order ...
    "core_hollow_hold",
    "side_plank",
    "hammer_curl",
    "lateral_raise",
    "overhead_tricep_extension",
    # ... and the handstand pair declares `order: last` (Daniele, 2026-10-25:
    # «Handstand solo alla fine»): toe pulls, then the wall hold.
    "heel_pulls_chest_to_wall",
    "wall_handstand_hold",
]
#: B417 — the press right after the warm-up, the handstand pair last, the
#: floor core and the arm lifts in between.
PRESS_BLOCK = "shoulder_press"
ARM_BLOCKS = ("lateral_delts", "triceps", "biceps")
LIFT_BLOCKS = (PRESS_BLOCK,) + ARM_BLOCKS
CORE_BLOCKS = ("core_lateral", "core_anti_extension")
HANDSTAND_BLOCKS = ("handstand_balance", "handstand_hold")
#: Daniele (B413 golden profile): Copenhagen dynamic and L-sit from his ladder.
DANIELE_EXPECTED = EXPECTED[:3] + ["copenhagen_dynamic", "core_l_sit"] + EXPECTED[5:]
#: block_id → (exercise_id, sets, deload_sets) of every loaded lift.
LOADED = {
    # C279 (2026-10-30): 4 sets each to fill a 55' lunch, still one less in deload.
    "shoulder_press": ("overhead_press", 4, 3),
    "lateral_delts": ("lateral_raise", 4, 3),
    # C290: the arm lifts rotate per phase (ARM_BY_PHASE), no pin.
    "triceps": (None, 4, 3),
    "biceps": (None, 4, 3),
}
#: C290 — block → pool of the per-phase rotation.
ARM_POOLS = {
    "triceps": {"triceps_cable_pushdown", "overhead_tricep_extension", "skullcrusher"},
    "biceps": {"hammer_curl", "reverse_barbell_curl", "bicep_curl"},
}
#: C290 — what a tested athlete gets at the Work gym, phase by phase.
ARM_BY_PHASE = {
    "base": {"triceps": "skullcrusher", "biceps": "reverse_barbell_curl"},
    "strength_power": {"triceps": "triceps_cable_pushdown", "biceps": "hammer_curl"},
    "power_endurance": {"triceps": "skullcrusher", "biceps": "reverse_barbell_curl"},
    "performance": {"triceps": "overhead_tricep_extension", "biceps": "hammer_curl"},
    "deload": {"triceps": "overhead_tricep_extension", "biceps": "hammer_curl"},
}
DUMBBELL_BLOCKS = ("shoulder_press", "lateral_delts", "triceps", "biceps")


def _session() -> dict:
    return json.loads((SESSIONS / f"{SID}.json").read_text(encoding="utf-8"))


def _module(block_id: str) -> dict:
    return next(m for m in _session()["modules"] if m.get("block_id") == block_id)


@pytest.fixture(scope="module")
def catalog() -> dict:
    data = json.loads((REPO / EXERCISES).read_text(encoding="utf-8"))
    return {e["id"]: e for e in data["exercises"]}


def _state(equipment=WORK, date="2026-10-19", phase=None) -> dict:
    st = {
        "bodyweight_kg": 78.0,
        "body": {"weight_kg": 78.0, "age": 40},
        "assessment": {"experience": {"climbing_years": 16}},
        "equipment": {"home": [], "gyms": [{"gym_id": "work", "name": "Work", "equipment": list(equipment)}]},
        "working_loads": {"entries": [], "rules": {}},
        "context": {"location": "gym", "gym_id": "work", "target_date": date, "date": date},
    }
    if phase:
        st["macrocycle"] = {"start_date": "2026-10-19",
                            "phases": [{"phase_id": phase, "duration_weeks": 1},
                                       {"phase_id": "base", "duration_weeks": 4}]}
    return st


def _resolve(phase="base", equipment=WORK, state=None) -> dict:
    r = resolve_session(
        str(REPO), f"backend/catalog/sessions/v1/{SID}.json", "backend/catalog/templates", EXERCISES, "",
        user_state_override=state or _state(equipment), write_output=False, phase=phase,
    )
    r.pop("generated_at", None)
    return r


def _insts(r: dict) -> list:
    return r["resolved_session"]["exercise_instances"]


def _ids(r: dict) -> list:
    return [i["exercise_id"] for i in _insts(r)]


# ---------------------------------------------------------------------------
# 1. Catalog contract
# ---------------------------------------------------------------------------

class TestCatalog:
    def test_supplementary_lunch_session(self):
        s = _session()
        assert s["id"] == SID and s["supplementary"] is True
        assert "lunch_short" in s["compatibility"]["slot"]
        assert s["time_budget"] == {"target_duration_min": 55, "hard_cap_min": 55}  # C279
        assert s["tags"] == {"hard": False, "finger": False}
        assert s["intent"]["primary_goal"] == "strength_general"

    def test_meta_matches_catalog(self):
        meta = _SESSION_META[SID]
        assert meta["hard"] is False and meta["finger"] is False and meta["climbing"] is False
        assert not meta.get("pulling")
        assert meta["intensity"] == "medium" and meta["location"] == ("gym",)
        assert set(_session()["required_equipment"]) <= KNOWN_EQUIPMENT_KEYS
        assert set(_session()["required_equipment"]) == set(meta["required_equipment"])

    @pytest.mark.parametrize("discipline", ("lead", "boulder", "all_round"))
    def test_in_no_phase_pool(self, discipline):
        for phase in PHASES:
            assert SID not in _build_session_pool(phase, discipline), (phase, discipline)

    def test_loaded_lifts_are_external_load_and_say_per_dumbbell(self, catalog):
        for block_id, (eid, sets, deload) in LOADED.items():
            prim = _module(block_id)["selection"]["primary"]
            if eid is None:  # C290: per-phase rotation, every candidate loaded
                assert "exercise_id" not in prim, block_id
                assert _module(block_id)["rotation"] == "phase_anchor", block_id
                by_phase = _module(block_id)["anchor_priority_by_phase"]
                assert set(by_phase) == set(PHASES), block_id
                for phase, lists in by_phase.items():
                    assert set(lists["tested"]) == ARM_POOLS[block_id], (block_id, phase)
                    assert lists["tested"][0] == ARM_BY_PHASE[phase][block_id], (block_id, phase)
                for pid in ARM_POOLS[block_id]:
                    assert catalog[pid]["load_model"] == "external_load", pid
            else:
                assert prim["exercise_id"] == eid
                assert catalog[eid]["load_model"] == "external_load", eid
            ov = prim["prescription_overrides"]
            assert (ov["sets"], ov["deload_sets"]) == (sets, deload), block_id
            assert "RIR 1-2" in ov["notes"], block_id
            assert "load_kg" not in ov, block_id  # no load lives in the catalog
        for block_id in DUMBBELL_BLOCKS:
            notes = _module(block_id)["selection"]["primary"]["prescription_overrides"]["notes"]
            assert "per dumbbell" in notes or "that one dumbbell" in notes, block_id

    def test_handstand_blocks_close_the_session(self):
        """D287 + B417: the handstand moves from right after the warm-up to the
        end (``order: last``) and the press stays first (``after_warmup``);
        the floor core and the arm lifts declare nothing."""
        assert _session()["version"] == "1.4"  # C290: per-phase arm lifts
        declared = {m["block_id"]: m["order"] for m in _session()["modules"] if m.get("order")}
        assert declared == {PRESS_BLOCK: "after_warmup", "handstand_balance": "last", "handstand_hold": "last"}
        for block_id in ARM_BLOCKS + CORE_BLOCKS:
            assert "order" not in _module(block_id), block_id
        # Required flags and doses are the A318/C279 ones.
        assert _module("handstand_hold")["required"] is True
        assert _module("handstand_balance")["required"] is False
        hold = _module("handstand_hold")["selection"]["primary"]["prescription_overrides"]
        assert (hold["sets"], hold["work_seconds"], hold["rest_between_sets_seconds"]) == (4, 30, 60)
        balance = _module("handstand_balance")["selection"]["primary"]["prescription_overrides"]
        assert (balance["sets"], balance["reps"], balance["rest_between_sets_seconds"]) == (3, 3, 60)
        # No text still describes the old order.
        texts = [_session()["intent"]["notes"]]
        for m in _session()["modules"]:
            texts.append(m.get("notes") or "")
            texts.append(m["selection"]["primary"]["prescription_overrides"].get("notes") or "")
        blob = " ".join(texts)
        assert "handstand practice last" in _session()["intent"]["notes"]
        assert "always the last exercise" in _module("handstand_hold")["notes"]
        for stale in ("handstand practice first", "goes first", "Balance first",
                      "right after the handstand", "Floor core to close", "while you are still fresh"):
            assert stale not in blob, stale
        # After the lifts the handstand is practice on worked shoulders: every
        # handstand text says when to stop.
        for block_id in HANDSTAND_BLOCKS:
            notes = _module(block_id)["selection"]["primary"]["prescription_overrides"]["notes"]
            assert "elbows soften" in notes, block_id


# ---------------------------------------------------------------------------
# 2. Resolution at the Work gym
# ---------------------------------------------------------------------------

class TestResolution:
    @pytest.mark.parametrize("phase", PHASES)
    def test_resolves_to_the_intended_exercises(self, phase):
        """Untested athlete (no baseline): the fixed rows are EXPECTED's, the
        arm lifts a free pick in their C290 pool."""
        r = _resolve(phase)
        assert r["resolution_status"] == "success"
        arms = {i["source"]["block_id"]: i["exercise_id"] for i in _insts(r)
                if i["source"]["block_id"] in ARM_POOLS}
        assert set(arms) == set(ARM_POOLS)
        for block_id, eid in arms.items():
            assert eid in ARM_POOLS[block_id], (phase, block_id, eid)
        fixed = [x for x in EXPECTED if x not in ("hammer_curl", "overhead_tricep_extension")]
        assert [x for x in _ids(r) if x not in arms.values()] == fixed
        blocks = {b.get("block_id"): b for b in r["resolved_session"]["blocks"]}
        for m in _session()["modules"]:
            if m.get("required"):
                assert blocks[m["block_id"]]["selected_exercises"], m["block_id"]

    @pytest.mark.parametrize("equipment", [["dumbbell"], ["dumbbell", "cable_machine", "bench"]],
                             ids=["dumbbell_only", "dumbbell_cable_bench"])
    def test_needs_only_dumbbells(self, equipment, catalog):
        r = _resolve("base", equipment)
        assert r["resolution_status"] == "success"
        assert len(_ids(r)) == len(EXPECTED)
        for inst in _insts(r):
            if inst["source"]["block_id"] in ARM_POOLS:
                eid = inst["exercise_id"]
                assert eid in ARM_POOLS[inst["source"]["block_id"]], eid
                # "weight" is implied by dumbbells (equipment_utils).
                assert set(catalog[eid].get("equipment_required") or []) <= set(equipment) | {"weight"}, eid

    @pytest.mark.parametrize("phase", PHASES)
    def test_fits_the_lunch_budget(self, phase, catalog):
        rows = []
        for inst in _insts(_resolve(phase)):
            rx = dict(inst.get("prescription") or {})
            rx["alt_sides"] = bool(catalog[inst["exercise_id"]].get("alt_sides"))
            rows.append(rx)
        minutes = estimate_custom_session_duration(rows)
        assert 25 <= minutes <= _session()["time_budget"]["target_duration_min"], (phase, minutes)

    def test_no_finger_load_no_hanging_no_heavy_pull(self, catalog):
        r = _resolve("strength_power")
        for eid in _ids(r):
            e = catalog[eid]
            assert (e.get("stress_tags") or {}).get("fingers") in ("none", "low", None), eid
            assert not set(e.get("equipment_required") or []) & {
                "hangboard", "hangboard_20mm", "loading_pin", "campus_board", "gym_boulder", "gym_routes",
                "pullup_bar", "rings"}, eid
            assert "pullup" not in eid and "chinup" not in eid, eid
        planned = {"session_id": SID, "exercises": [{"exercise_id": x} for x in _ids(r)]}
        assert session_stimuli(planned) == []
        assert not is_finger_hard_session({"session_id": SID})
        assert not is_pulling_hard_session({"session_id": SID})

    def test_deload_week_drops_one_set_from_every_lift(self):
        by_block = {i["source"]["block_id"]: i for i in
                    _insts(_resolve("deload", state=_state(phase="deload")))}
        for block_id, (_eid, sets, deload) in LOADED.items():
            rx = by_block[block_id]["prescription"]
            assert rx["sets"] == deload and rx["stored_sets"] == sets, block_id
        normal = {i["source"]["block_id"]: i for i in
                  _insts(_resolve("strength_power", state=_state(phase="strength_power")))}
        for block_id, (_eid, sets, _d) in LOADED.items():
            assert normal[block_id]["prescription"]["sets"] == sets, block_id

    def test_deterministic(self):
        assert _resolve() == _resolve()

    @pytest.mark.parametrize("date,phase", lg.DANIELE_SLOTS)
    def test_daniele_gets_the_press_first_and_the_handstand_last(self, date, phase):
        """B417: with Daniele's B413 ladder levels (Copenhagen dynamic, L-sit)
        the session reads press → floor core → arm lifts → handstand in every
        phase: the handstand pair is the last two rows."""
        r = resolve_session(
            str(REPO), f"backend/catalog/sessions/v1/{SID}.json", "backend/catalog/templates", EXERCISES, "",
            user_state_override=lg.daniele_state(date), write_output=False, phase=phase,
        )
        assert r["resolution_status"] == "success"
        if phase in ("performance", "deload"):  # C290: the pre-C290 arm lifts
            assert _ids(r) == DANIELE_EXPECTED
        arms = {i["source"]["block_id"]: i["exercise_id"] for i in _insts(r)
                if i["source"]["block_id"] in ARM_POOLS}
        assert arms == ARM_BY_PHASE[phase]
        assert len(_ids(r)) == len(DANIELE_EXPECTED)
        assert [i["source"]["block_id"] for i in _insts(r)[-2:]] == list(HANDSTAND_BLOCKS)

    @pytest.mark.parametrize("lateral", range(4))
    @pytest.mark.parametrize("l_sit", range(6))
    def test_press_first_and_handstand_pair_last_at_every_core_level(self, lateral, l_sit):
        """What holds whatever the B413 ladder picks for the two core blocks:
        the press right after the warm-up, the toe pulls and the wall hold as
        the last two rows (B417 ``order: last`` — the D287 catalog-only order
        let a core id after ``heel_pulls…`` land between them)."""
        levels = copy.deepcopy(lg.DANIELE_LEVELS)
        levels["lateral"]["level_idx"] = lateral
        levels["compression_floor"]["level_idx"] = l_sit
        r = resolve_session(
            str(REPO), f"backend/catalog/sessions/v1/{SID}.json", "backend/catalog/templates", EXERCISES, "",
            user_state_override=lg.daniele_state("2026-11-10", levels), write_output=False, phase="performance",
        )
        assert r["resolution_status"] == "success"
        blocks = [i["source"]["block_id"] for i in _insts(r)]
        assert blocks[:3] == ["pulse_raise", "shoulder_wrist_prep", PRESS_BLOCK]
        assert sorted(blocks[3:-2]) == sorted(CORE_BLOCKS + ARM_BLOCKS)
        assert blocks[-2:] == list(HANDSTAND_BLOCKS)
        assert _ids(r)[-1] == "wall_handstand_hold"


# ---------------------------------------------------------------------------
# 3. Engine: the family, the biceps rule, opt-in
# ---------------------------------------------------------------------------

class TestFamily:
    def test_registered(self):
        assert "arms_shoulders" in cv.FOCUS_FAMILIES
        assert cv.FAMILY_SESSIONS["arms_shoulders"] == (SID,)
        assert SID in cv.BICEPS_SESSIONS
        assert cv.family_of({"session_id": SID}) == "arms_shoulders"

    def test_default_rotation_unchanged(self):
        assert cv.DEFAULT_ROTATION == ("legs", "hiit", "z2", "upper_push_arms")
        for phase in PHASES:
            assert "arms_shoulders" not in cv.resolve_rotation(None, phase)
            assert "arms_shoulders" not in cv.resolve_rotation({}, phase)

    def test_validators_accept_the_family(self):
        rot = ["arms_shoulders", "legs", "hiit", "z2", "upper_push_arms"]
        assert cv.validate_structure(
            {"mon": {"lunch": {"role": "complementary", "max_minutes": 55, "focus": "arms_shoulders"}}},
            {"complementary_rotation": rot,
             "complementary_rotation_by_phase": {"deload": ["z2", "arms_shoulders"]}},
        ) == []
        assert cv.validate_structure(None, {"complementary_rotation": ["arms"]}) != []
        assert cv.resolve_rotation({"complementary_rotation": rot}, "base") == rot
        # Deload: HIIT → Z2 as before, the new family stays.
        assert cv.resolve_rotation({"complementary_rotation": rot}, "deload") == [
            "arms_shoulders", "legs", "z2", "z2", "upper_push_arms"]

    def test_put_state_accepts_the_family(self, tmp_path, monkeypatch):
        """PUT /api/state validates through validate_structure: the new family
        is accepted as a rotation entry and as a pinned focus."""
        api = a300.api.__wrapped__(tmp_path, monkeypatch)
        client, _deps = api
        av = _five_lunches()
        av["mon"]["lunch"]["focus"] = "arms_shoulders"
        r = client.put("/api/state", json={"availability": av, "planning_prefs": {"complementary_rotation": ROT5}})
        assert r.status_code == 200, r.text
        assert r.json()["planning_prefs"]["complementary_rotation"] == ROT5
        assert r.json()["availability"]["mon"]["lunch"]["focus"] == "arms_shoulders"

    def test_biceps_rule_applies(self):
        events = [{"offset": 0, "t": 19, "kinds": {"max", "heavy_pull"}, "date": "2026-10-19",
                   "session_id": "pulling_strength_gym"}]
        v = cv._violations(SID, 0, "lunch", events)
        assert [x["code"] for x in v] == ["biceps_before_heavy_pull"]
        # 24 h window only: the next day's evening heavy pull (30 h away) is fine.
        later = [{**events[0], "offset": 1, "t": 43}]
        assert cv._violations(SID, 0, "lunch", later) == []
        # Not HIIT, not legs: the other rules never fire on it.
        max_next = [{"offset": 1, "t": 43, "kinds": {"max", "limit", "outdoor"}, "date": "2026-10-20",
                     "session_id": "limit_boulder_gym"}]
        assert cv._violations(SID, 0, "lunch", max_next, frozenset({0})) == []

    def test_user_owned_session_is_flagged_before_a_heavy_pull(self):
        days = [{"date": "2026-10-19", "weekday": "mon", "sessions": [
            {"session_id": SID, "slot": "lunch", "status": "planned", "slot_role": "complementary",
             "focus": "arms_shoulders"},
            {"session_id": "pulling_strength_gym", "slot": "evening", "status": "planned",
             "intensity": "high", "tags": {"hard": True, "finger": False, "pulling": True}},
        ]}] + [{"date": f"2026-10-{20 + i}", "weekday": wd, "sessions": []}
               for i, wd in enumerate(("tue", "wed", "thu", "fri", "sat", "sun"))]
        wp = {"start_date": "2026-10-19", "weeks": [{"days": days}]}
        codes = [(w["code"], w["focus"]) for w in cv.complementary_warnings(wp, {})]
        assert codes == [("biceps_before_heavy_pull", "arms_shoulders")]


# ---------------------------------------------------------------------------
# 4. Placement: five lunches, five families
# ---------------------------------------------------------------------------

FIVE = ("mon", "tue", "wed", "thu", "fri")
ROT5 = ["arms_shoulders", "legs", "hiit", "z2", "upper_push_arms"]


def _five_lunches():
    av = a300.daniele_availability()
    av["mon"]["lunch"] = copy.deepcopy(av["tue"]["lunch"])
    return av


def _lunches(wp):
    out = {}
    for d in a300.days_of(wp):
        for s in d["sessions"]:
            if s.get("slot_role") == "complementary":
                out[d["weekday"]] = s
    return out


def lunches_by_date(wp):
    return {d["date"]: s["session_id"] for d in a300.days_of(wp) for s in d["sessions"]
            if s.get("slot_role") == "complementary"}


class TestPlacement:
    @pytest.mark.parametrize("phase", ("base", "strength_power", "power_endurance", "performance"))
    def test_five_lunches_get_five_different_families(self, phase):
        wp = a300.plan(phase, availability=_five_lunches(),
                       prefs={**a300.PREFS, "complementary_rotation": ROT5})
        lunches = _lunches(wp)
        assert sorted(lunches) == sorted(FIVE)
        fams = [lunches[wd]["focus"] for wd in FIVE]
        assert sorted(fams) == sorted(ROT5), fams
        s = next(x for x in lunches.values() if x["focus"] == "arms_shoulders")
        assert s["session_id"] == SID and s["gym_id"] == "work"
        assert wp["unmet_secondary"] == []
        # Penalties, never blocks: in a week with max days almost everywhere a
        # rule can be unavoidable (HIIT in performance) — then it is reported,
        # never silent, and it is never the new session's biceps rule.
        bad = a300.rule_violations(wp)
        reported = {(w["code"].split("_")[0], w["date"]) for w in wp["secondary_warnings"]}
        for kind, d, _with in bad:
            assert (kind, d) in reported, (kind, d, wp["secondary_warnings"])
        assert not [b for b in bad if b[0] == "biceps" and lunches_by_date(wp).get(b[1]) == SID]

    def test_rotation_order_maps_to_days_when_no_rule_is_in_the_way(self):
        """Ties go to the rotation order: with no rule in the way (no primary
        session at all), the k-th family of the rotation lands on the k-th
        complementary slot of the week — Monday gets the first one."""
        av = _five_lunches()
        for wd in a300.DAYS:
            av[wd]["evening"] = {"available": False}
        wp = a300.plan("base", availability=av, prefs={**a300.PREFS, "complementary_rotation": ROT5})
        lunches = _lunches(wp)
        assert [lunches[wd]["focus"] for wd in FIVE] == ROT5
        assert wp["secondary_warnings"] == []

    def test_deload_keeps_five_lunches_without_hiit(self):
        wp = a300.plan("deload", availability=_five_lunches(),
                       prefs={**a300.PREFS, "complementary_rotation": ROT5})
        fams = sorted(s["focus"] for s in _lunches(wp).values())
        assert fams == sorted(["arms_shoulders", "legs", "z2", "z2", "upper_push_arms"])

    def test_default_rotation_never_places_the_new_session(self):
        prefs = {k: v for k, v in a300.PREFS.items() if k != "complementary_rotation"}
        for phase in PHASES:
            wp = a300.plan(phase, availability=_five_lunches(), prefs=prefs)
            sids = {s["session_id"] for d in a300.days_of(wp) for s in d["sessions"]}
            assert SID not in sids, phase

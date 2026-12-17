"""C274 — lunch complementary sessions (catalog).

Four supplementary sessions sized for a lunch break at a weights gym with a
treadmill — 45' gross (about 35 useful) when written, ~55' since C279
(Daniele, 2026-10-30: «35 inaccettabile»):

- ``treadmill_hiit_4x4``     — VO2max 4x4 on the treadmill, ``tags.hiit`` true;
- ``treadmill_zone2_cardio`` — Zone 2 incline walk, floor core (D287) and
  optional hip mobility;
- ``upper_push_arms_lunch``  — chest press, triceps, biceps;
- ``legs_maintenance_lunch`` — goblet squat, RDL and a short foot-strength block.

What is pinned here:

1. catalog contract — supplementary, lunch-compatible, no climbing / finger
   load, one HIIT flag in the catalog, equipment the user can declare;
2. resolution — each session resolves at a gym with weights + cable + treadmill
   to the intended exercises, inside the lunch budget, deterministically;
3. opt-in — the sessions are in no phase pool, so a generated week is the same
   with or without the treadmill, and a gym without one never gets the HIIT
   exercise; a quick-add of a lunch session touches nothing but its own slot.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from backend.api.routers.onboarding import EQUIPMENT_GYM
from backend.engine.custom_session import estimate_custom_session_duration
from backend.engine.equipment_utils import KNOWN_EQUIPMENT_KEYS
from backend.engine.macrocycle_v1 import _BASE_WEIGHTS, _adjust_domain_weights, _build_session_pool
from backend.engine.planner_v2 import _SESSION_META, generate_phase_week
from backend.engine.replanner_v1 import apply_day_add
from backend.engine.resolve_session import resolve_session
from backend.engine.stimulus import HIIT_RECENCY_GROUP, is_hiit_session, session_flag

REPO = Path(__file__).resolve().parents[2]
SESSIONS = REPO / "backend" / "catalog" / "sessions" / "v1"
EXERCISES = "backend/catalog/exercises/v1/exercises.json"

LUNCH = ("treadmill_hiit_4x4", "treadmill_zone2_cardio", "upper_push_arms_lunch", "legs_maintenance_lunch")
PHASES = ("base", "strength_power", "power_endurance", "performance", "deload")

WORK_GYM = ["barbell", "cable_machine", "dumbbell", "bench", "pullup_bar", "weight", "treadmill"]

EXPECTED = {
    # C279: floor core and hip mobility after the intervals, never a second
    # treadmill exercise (a gym without one must not get a locomotion stand-in).
    "treadmill_hiit_4x4": ["general_pulse_raise", "treadmill_hiit_4x4", "core_hollow_hold", "pallof_press",  # C289
                           "hip_opener_flow"],
    # D287 (Daniele, 2026-10-13 and 2026-10-28: core on the Z2 day too): the
    # walk is 35' and two floor-core blocks follow it — hollow hold and arch
    # hold, no equipment, so a treadmill-only gym gets the same rows. The walk
    # is main work, the core is an accessory: the generic sort puts it after
    # (ties broken by exercise_id).
    "treadmill_zone2_cardio": ["treadmill_incline_walk", "arch_hold", "core_hollow_hold", "hip_opener_flow"],
    # C275: the strength lunches got a rotating core block; this gym has no
    # rings, so the optional ring push-up block falls back to a dumbbell fly
    # (the block's equipment filter is a preference, not a gate).
    # B381: the chest-press pin is dumbbell_bench_press (Daniele benches with
    # dumbbells even where a barbell exists); the generic sort puts it after
    # bicep_curl (tie broken by exercise_id).
    # C279: dumbbell_fly is now a block of its own, so the ring block of this
    # ringless gym falls back to the next push accessory (wall handstand
    # push-up); a second core block (hollow hold).
    # C286 (Daniele, 2026-11-13): the chest press is the barbell bench again
    # (dumbbell bench as the fallback chain); by id it now sorts before the curl.
    "upper_push_arms_lunch": ["general_pulse_raise", "core_hollow_hold", "side_plank", "bench_press",
                              "bicep_curl", "dumbbell_fly", "handstand_pushup_wall",
                              "triceps_cable_pushdown"],
    # NOTE: this order is the engine's generic phase sort
    # (exercise_ordering.sort_exercises_by_phase: strength_general ties broken
    # by exercise_id), not a design choice. The session notes say so; breaking
    # ties by module priority would be an engine-wide change with its own
    # golden diff.
    # B414 (GOBLET): this gym has a barbell, so the squat pin chain takes
    # back_squat (goblet_squat only without one); the id sort puts it first.
    # C290 (D291-09): the single-leg block rotates per phase (phase_anchor);
    # this athlete has no tested baseline, so P0 picks freely between the
    # two lunges of the pool — the reverse lunge here (by id it sorts after
    # the calf raise).
    "legs_maintenance_lunch": ["general_pulse_raise", "cable_woodchop", "core_hollow_hold", "back_squat",  # C289
                               "edge_calf_raise_bigtoe", "reverse_lunge", "romanian_deadlift",
                               "toe_flexor_isometric"],
}

# Gyms without a treadmill / cable machine, as they exist in production.
DUMBBELL_ONLY = ["dumbbell"]
BKL_LIKE = ["gym_boulder", "gym_routes", "hangboard", "pullup_bar", "dumbbell", "weight"]


def _session(sid: str) -> dict:
    return json.loads((SESSIONS / f"{sid}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def catalog() -> dict:
    data = json.loads((REPO / EXERCISES).read_text(encoding="utf-8"))
    return {e["id"]: e for e in data["exercises"]}


def _state(equipment, *, date="2026-10-07") -> dict:
    return {
        "bodyweight_kg": 78.0,
        "body": {"weight_kg": 78.0, "age": 40},
        "assessment": {"experience": {"climbing_years": 16}},
        "equipment": {"home": [], "gyms": [{"gym_id": "work", "name": "Work", "equipment": list(equipment)}]},
        "working_loads": {"entries": [], "rules": {}},
        "context": {"location": "gym", "gym_id": "work", "target_date": date, "date": date},
    }


def _resolve(sid: str, equipment=WORK_GYM, phase="base") -> dict:
    r = resolve_session(
        str(REPO), f"backend/catalog/sessions/v1/{sid}.json", "backend/catalog/templates", EXERCISES, "",
        user_state_override=_state(equipment), write_output=False, phase=phase,
    )
    r.pop("generated_at", None)
    return r


def _ids(r: dict) -> list:
    return [i["exercise_id"] for i in r["resolved_session"]["exercise_instances"]]


# ---------------------------------------------------------------------------
# 1. Catalog contract
# ---------------------------------------------------------------------------

class TestCatalogContract:
    @pytest.mark.parametrize("sid", LUNCH)
    def test_supplementary_and_lunch_compatible(self, sid):
        s = _session(sid)
        assert s["id"] == sid
        assert s["supplementary"] is True
        assert "lunch_short" in s["compatibility"]["slot"]
        tb = s["time_budget"]
        # C279: ~55' (the lunch slot is 55' since 2026-10-30).
        assert tb == {"target_duration_min": 55, "hard_cap_min": 55}

    @pytest.mark.parametrize("sid", LUNCH)
    def test_no_climbing_or_finger_load(self, sid, catalog):
        s = _session(sid)
        assert s["tags"]["hard"] is False and s["tags"]["finger"] is False
        meta = _SESSION_META[sid]
        assert meta["hard"] is False and meta["finger"] is False and meta["climbing"] is False
        assert not meta.get("pulling")
        for eid in _ids(_resolve(sid)):
            e = catalog[eid]
            # C279: "low" = hands flat on the floor (the wall handstand push-up
            # of a ringless gym), as A318 already allows.
            assert (e.get("stress_tags") or {}).get("fingers") in ("none", "low", None), eid
            assert not set(e.get("equipment_required") or []) & {
                "hangboard", "hangboard_20mm", "loading_pin", "campus_board", "gym_boulder", "gym_routes"}, eid

    def test_hiit_flag_is_a_catalog_tag_on_one_session_only(self):
        flagged = sorted(p.stem for p in SESSIONS.glob("*.json")
                         if (json.loads(p.read_text(encoding="utf-8")).get("tags") or {}).get("hiit"))
        assert flagged == ["treadmill_hiit_4x4"]
        # one source: the planner meta does not duplicate the flag
        assert not any("hiit" in m for m in _SESSION_META.values())
        # HIIT does not consume the hard / finger cap (decision 2026-10-05)
        assert _SESSION_META["treadmill_hiit_4x4"]["hard"] is False
        assert _SESSION_META["treadmill_hiit_4x4"]["max_per_week"] == 1

    @pytest.mark.parametrize("sid", LUNCH)
    def test_equipment_is_declarable_and_meta_matches_catalog(self, sid):
        s = _session(sid)
        assert set(s["required_equipment"]) <= KNOWN_EQUIPMENT_KEYS
        assert set(s["required_equipment"]) == set(_SESSION_META[sid]["required_equipment"])
        assert _SESSION_META[sid]["location"] == ("gym",)

    def test_treadmill_is_a_gym_equipment_option(self):
        assert "treadmill" in KNOWN_EQUIPMENT_KEYS
        assert "treadmill" in {item["id"] for item in EQUIPMENT_GYM}
        assert _session("treadmill_hiit_4x4")["required_equipment"] == ["treadmill"]
        assert _session("treadmill_zone2_cardio")["required_equipment"] == ["treadmill"]

    def test_treadmill_interval_exercise(self, catalog):
        e = catalog["treadmill_hiit_4x4"]
        assert e["equipment_required"] == ["treadmill"]
        assert e["intensity_level"] == "high" and e["load_model"] == "bodyweight_only"
        rx = e["prescription_defaults"]
        assert (rx["sets"], rx["work_seconds"], rx["rest_between_sets_seconds"]) == (4, 240, 180)
        assert e["stress_tags"]["fingers"] == "none" and e["stress_tags"]["elbow"] == "none"

    def test_no_new_movement_pattern(self, catalog):
        new = catalog["treadmill_hiit_4x4"]
        others = {e.get("pattern") for k, e in catalog.items() if k != "treadmill_hiit_4x4"
                  and isinstance(e.get("pattern"), str)}
        assert new["pattern"] in others


# ---------------------------------------------------------------------------
# 2. Resolution at the Work gym (weights + cable + treadmill)
# ---------------------------------------------------------------------------

class TestResolution:
    @pytest.mark.parametrize("sid", LUNCH)
    def test_resolves_to_the_intended_exercises(self, sid):
        r = _resolve(sid)
        assert r["resolution_status"] == "success"
        assert _ids(r) == EXPECTED[sid]

    @pytest.mark.parametrize("sid", LUNCH)
    @pytest.mark.parametrize("phase", PHASES)
    def test_fits_the_lunch_budget_in_every_phase(self, sid, phase, catalog):
        r = _resolve(sid, phase=phase)
        rows = []
        for inst in r["resolved_session"]["exercise_instances"]:
            rx = dict(inst.get("prescription") or {})
            rx["alt_sides"] = bool(catalog[inst["exercise_id"]].get("alt_sides"))
            rows.append(rx)
        minutes = estimate_custom_session_duration(rows)
        assert 15 <= minutes <= _session(sid)["time_budget"]["target_duration_min"], (sid, phase, minutes)

    @pytest.mark.parametrize("phase", PHASES)
    def test_zone2_core_needs_nothing_but_the_treadmill(self, phase, catalog):
        """D287: the core blocks must not make the session unavailable where
        it is available today — ``required_equipment`` stays the treadmill and
        a gym with only a treadmill resolves the same four rows."""
        sid = "treadmill_zone2_cardio"
        assert _session(sid)["required_equipment"] == ["treadmill"]
        assert _SESSION_META[sid]["required_equipment"] == ["treadmill"]
        r = _resolve(sid, ["treadmill"], phase)
        assert r["resolution_status"] == "success"
        assert _ids(r) == EXPECTED[sid]
        for eid in _ids(r):
            assert set(catalog[eid].get("equipment_required") or []) <= {"treadmill"}, eid
        for eid in ("arch_hold", "core_hollow_hold"):
            assert catalog[eid]["equipment_required"] == [], eid

    def test_zone2_walk_is_shorter_and_the_core_fills_the_slot(self, catalog):
        """D287: 35' of Zone 2 (it was 45') + hollow 3x30 s (the dose of the
        other lunches) + arch hold 3x15 s (the exercise's own catalog dose)
        + the optional hip mobility = the same ~55' lunch."""
        sid = "treadmill_zone2_cardio"
        by_block = {i["source"]["block_id"]: i
                    for i in _resolve(sid)["resolved_session"]["exercise_instances"]}
        assert list(by_block) == ["zone2_main", "core_posterior", "core_anti_extension", "hip_mobility"]
        assert by_block["zone2_main"]["prescription"]["work_seconds"] == 2100
        hollow = by_block["core_anti_extension"]["prescription"]
        assert (hollow["sets"], hollow["work_seconds"], hollow["rest_between_sets_seconds"]) == (3, 30, 45)
        arch = by_block["core_posterior"]["prescription"]
        assert (arch["sets"], arch["work_seconds"], arch["rest_between_sets_seconds"]) == (3, 15, 45)
        own = catalog["arch_hold"]["prescription_defaults"]
        assert (own["sets"], own["work_seconds"], own["rest_between_sets_seconds"]) == (3, 15, 45)
        assert by_block["hip_mobility"]["prescription"]["work_seconds"] == 480
        mods = {m["block_id"]: m for m in _session(sid)["modules"]}
        assert mods["zone2_main"]["required"] is True
        assert not any(mods[b]["required"] for b in ("core_anti_extension", "core_posterior", "hip_mobility"))
        for b in ("core_anti_extension", "core_posterior"):
            assert mods[b]["selection"]["primary"]["prescription_overrides"]["deload_sets"] == 2
        rows = []
        for inst in by_block.values():
            rx = dict(inst["prescription"])
            rx["alt_sides"] = bool(catalog[inst["exercise_id"]].get("alt_sides"))
            rows.append(rx)
        assert 50 <= estimate_custom_session_duration(rows) <= 55

    def test_foot_block_is_eight_to_twelve_minutes(self, catalog):
        """C279: 3 sets each (was 2, 5-8'): feet are Daniele's first limiter."""
        r = _resolve("legs_maintenance_lunch")
        rows = []
        for inst in r["resolved_session"]["exercise_instances"]:
            if inst["exercise_id"] in ("toe_flexor_isometric", "edge_calf_raise_bigtoe"):
                rows.append({**inst["prescription"], "alt_sides": True})
        assert len(rows) == 2
        assert 8 <= estimate_custom_session_duration(rows) <= 12

    def test_hiit_intervals_and_warmup_order(self):
        insts = _resolve("treadmill_hiit_4x4")["resolved_session"]["exercise_instances"]
        warm, main = insts[:2]
        assert warm["exercise_id"] == "general_pulse_raise" and warm["prescription"]["work_seconds"] == 480
        assert main["prescription"]["sets"] == 4 and main["prescription"]["work_seconds"] == 240
        # C279: after the intervals only floor core and mobility, no treadmill.
        assert [x["exercise_id"] for x in insts[2:]] == ["core_hollow_hold", "pallof_press", "hip_opener_flow"]

    def test_biceps_block_never_picks_a_weighted_pull(self):
        for phase in PHASES:
            ids = _ids(_resolve("upper_push_arms_lunch", phase=phase))
            assert not [i for i in ids if "chinup" in i or "pullup" in i], (phase, ids)

    @pytest.mark.parametrize("sid", LUNCH)
    def test_deterministic(self, sid):
        assert _resolve(sid) == _resolve(sid)

    @pytest.mark.parametrize("equipment", [
        [e for e in WORK_GYM if e != "treadmill"], DUMBBELL_ONLY, BKL_LIKE,
    ], ids=["work_without_treadmill", "dumbbell_only", "bkl_like"])
    @pytest.mark.parametrize("phase", PHASES)
    def test_hiit_without_treadmill_fails_loudly_never_degrades(self, equipment, phase, catalog):
        """Strict pin: no silent swap to an easy incline walk reported as success."""
        r = _resolve("treadmill_hiit_4x4", equipment=equipment, phase=phase)
        assert r["resolution_status"] == "failed"
        blocks = {b["block_id"]: b for b in r["resolved_session"]["blocks"]}
        assert blocks["hiit_intervals"]["status"] == "failed"
        assert blocks["hiit_intervals"]["selected_exercises"] == []
        for eid in _ids(r):
            assert catalog[eid].get("pattern") != "locomotion" or eid == "general_pulse_raise", eid
        assert "treadmill_incline_walk" not in _ids(r)

    def test_strict_pin_is_only_on_the_hiit_block(self):
        """pin_strict is opt-in per block: no other catalog session uses it, so
        every other resolution is unchanged (A290/C272 goldens)."""
        found = []
        for p in sorted(SESSIONS.glob("*.json")):
            for m in json.loads(p.read_text(encoding="utf-8")).get("modules") or []:
                if ((m.get("selection") or {}).get("primary") or {}).get("pin_strict"):
                    found.append((p.stem, m["block_id"]))
        # C276 adds the rope-route pins of lead_tryhard_gym / route_projecting_gym
        # (allowlist pinned in test_c276_tryhard_catalog).
        assert ("treadmill_hiit_4x4", "hiit_intervals") in found
        assert [f for f in found if f[0] not in ("lead_tryhard_gym", "route_projecting_gym")] == [
            ("treadmill_hiit_4x4", "hiit_intervals")]

    def test_upper_push_needs_a_cable_machine(self):
        """Without a cable machine the triceps block would fall back to an
        incline push-up (a second chest press): the session is not offered."""
        assert "cable_machine" in _session("upper_push_arms_lunch")["required_equipment"]
        assert "cable_machine" in _SESSION_META["upper_push_arms_lunch"]["required_equipment"]

    @pytest.mark.parametrize("phase", PHASES)
    def test_triceps_block_is_triceps_work_where_offered(self, phase, catalog):
        r = _resolve("upper_push_arms_lunch", phase=phase)
        blocks = {b["block_id"]: b for b in r["resolved_session"]["blocks"]}
        picked = [x["exercise_id"] for x in blocks["triceps"]["selected_exercises"]]
        assert picked and all("tricep" in eid for eid in picked), picked

    def test_without_a_treadmill_the_hiit_exercise_never_resolves(self):
        no_treadmill = [e for e in WORK_GYM if e != "treadmill"]
        for sid in sorted(p.stem for p in SESSIONS.glob("*.json")):
            for phase in PHASES:
                try:
                    ids = _ids(_resolve(sid, equipment=no_treadmill, phase=phase))
                except Exception:
                    continue
                assert "treadmill_hiit_4x4" not in ids, (sid, phase)


# ---------------------------------------------------------------------------
# 3. Opt-in: no generated week changes, quick-add touches only its slot
# ---------------------------------------------------------------------------

def _week_kwargs(phase_id: str, gym_equipment: list) -> dict:
    profile = {"finger_strength": 60, "pulling_strength": 55, "power_endurance": 45,
               "technique": 50, "endurance": 40}
    avail = {d: {"lunch": {"available": True, "locations": ["gym"]},
                 "evening": {"available": True, "locations": ["gym", "home"]}}
             for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    return dict(
        phase_id=phase_id,
        domain_weights=_adjust_domain_weights(_BASE_WEIGHTS[phase_id], profile),
        session_pool=_build_session_pool(phase_id),
        start_date="2026-10-05",
        availability=avail,
        allowed_locations=["home", "gym"],
        hard_cap_per_week=3,
        planning_prefs={"target_training_days_per_week": 6, "hard_day_cap_per_week": 3},
        default_gym_id="work",
        gyms=[{"gym_id": "work", "equipment": gym_equipment}],
        home_equipment=["hangboard", "pullup_bar"],
    )


def _week_without_timestamp(phase_id: str, gym_equipment: list) -> dict:
    """The generated week minus ``generated_at``, a wall-clock timestamp (B388)."""
    w = generate_phase_week(**_week_kwargs(phase_id, gym_equipment))
    w.pop("generated_at", None)
    return w


def _assert_treadmill_changes_no_week(phase: str) -> None:
    climbing = ["gym_boulder", "gym_routes", "hangboard", "dumbbell", "weight", "pullup_bar", "cable_machine"]
    without = _week_without_timestamp(phase, climbing)
    with_tm = _week_without_timestamp(phase, climbing + ["treadmill"])
    assert json.dumps(without, sort_keys=True, default=str) == json.dumps(with_tm, sort_keys=True, default=str)
    planned = {s["session_id"] for d in with_tm["weeks"][0]["days"] for s in d["sessions"]}
    assert not planned & set(LUNCH)


class TestOptIn:
    @pytest.mark.parametrize("discipline", ("lead", "boulder", "all_round"))
    def test_lunch_sessions_are_in_no_phase_pool(self, discipline):
        for phase in PHASES:
            assert not set(_build_session_pool(phase, discipline)) & set(LUNCH), (phase, discipline)

    @pytest.mark.parametrize("phase", PHASES)
    def test_declaring_a_treadmill_changes_no_generated_week(self, phase):
        _assert_treadmill_changes_no_week(phase)

    @pytest.mark.parametrize("phase", PHASES)
    def test_treadmill_comparison_survives_a_second_boundary(self, phase, monkeypatch):
        """B388: the two weeks are generated one after the other and
        ``generated_at`` is ``datetime.now()`` at second resolution
        (planner_v2.py:3029). About 0.2 % of real runs straddled a second and
        compared ``13:38:49`` against ``13:38:50``. A clock that moves one
        second per call makes that straddle certain."""
        import datetime as _dt

        import backend.engine.planner_v2 as pv2

        class _Tick(_dt.datetime):
            calls = 0

            @classmethod
            def now(cls, tz=None):
                cls.calls += 1
                return _dt.datetime(2026, 10, 17, 13, 38, 0) + _dt.timedelta(seconds=cls.calls)

        monkeypatch.setattr(pv2, "datetime", _Tick)
        _assert_treadmill_changes_no_week(phase)
        assert _Tick.calls >= 2  # the patched clock was really read

    @pytest.mark.parametrize("sid", LUNCH)
    def test_quick_add_at_lunch_touches_only_its_slot(self, sid):
        plan = {
            "start_date": "2026-10-05",
            "profile_snapshot": {"phase_id": "base"},
            "weeks": [{"days": [
                {"date": "2026-10-05", "sessions": [{
                    "session_id": "technique_focus_gym", "slot": "evening", "location": "gym",
                    "status": "done", "intensity": "medium", "tags": {"hard": False, "finger": False},
                    "feedback": {"rating": "ok"}, "completed_at": "2026-10-05T20:00:00",
                }]},
                {"date": "2026-10-06", "sessions": [{
                    "session_id": "limit_boulder_gym", "slot": "evening", "location": "gym",
                    "status": "planned", "intensity": "max", "tags": {"hard": True, "finger": True},
                }]},
                {"date": "2026-10-07", "sessions": []},
            ]}],
        }
        before = deepcopy(plan)
        updated, _warnings, adjustments = apply_day_add(
            plan, session_id=sid, target_date="2026-10-06", slot="lunch", location="gym",
            gym_id="work", today="2026-10-06",
        )
        assert plan == before  # input untouched
        days = {d["date"]: d for d in updated["weeks"][0]["days"]}
        # past session immutable, the evening key session untouched
        assert days["2026-10-05"] == before["weeks"][0]["days"][0]
        by_slot = {x["slot"]: x for x in days["2026-10-06"]["sessions"]}
        assert set(by_slot) == {"lunch", "evening"}
        assert by_slot["evening"] == before["weeks"][0]["days"][1]["sessions"][0]
        added = by_slot["lunch"]
        assert added["session_id"] == sid and added["slot"] == "lunch"
        assert added["tags"]["hard"] is False and added["tags"]["finger"] is False
        assert adjustments == []


# ---------------------------------------------------------------------------
# 4. HIIT: one catalog-backed accessor for A300
# ---------------------------------------------------------------------------

class TestHiitAccessor:
    def test_catalog_session_is_hiit_even_with_planner_slot_tags(self):
        # the slot as the planner / apply_day_add build it: only hard/finger
        slot = {"session_id": "treadmill_hiit_4x4", "tags": {"hard": False, "finger": False}}
        assert is_hiit_session(slot) is True
        # session_flag is NOT the API: it cannot see the catalog tag
        assert session_flag(slot, "hiit") is False

    @pytest.mark.parametrize("sid", [s for s in LUNCH if s != "treadmill_hiit_4x4"])
    def test_other_lunch_sessions_are_not_hiit(self, sid):
        assert is_hiit_session({"session_id": sid, "tags": {"hard": False, "finger": False}}) is False

    def test_no_existing_catalog_session_is_hiit(self):
        hiit = [p.stem for p in sorted(SESSIONS.glob("*.json"))
                if is_hiit_session({"session_id": p.stem, "tags": {}})]
        assert hiit == ["treadmill_hiit_4x4"]

    def test_custom_session_with_the_hiit_exercise_is_hiit(self, catalog):
        assert catalog["treadmill_hiit_4x4"]["recency_group"] == HIIT_RECENCY_GROUP
        custom = {"session_id": "custom_abc", "is_custom": True,
                  "exercises": [{"exercise_id": "general_pulse_raise"}, {"exercise_id": "treadmill_hiit_4x4"}]}
        assert is_hiit_session(custom) is True
        adhoc = {"session_id": "generated_x", "exercises": [{"exercise_id": "treadmill_incline_walk"}]}
        assert is_hiit_session(adhoc) is False

    def test_logged_skip_of_the_intervals_is_not_hiit(self):
        done = {"session_id": "custom_abc", "is_custom": True,
                "actual_exercises": [{"exercise_id": "treadmill_hiit_4x4", "completed": False}]}
        assert is_hiit_session(done) is False

    def test_explicit_slot_tag_wins(self):
        assert is_hiit_session({"session_id": "treadmill_hiit_4x4", "tags": {"hiit": False}}) is False
        assert is_hiit_session({"session_id": "treadmill_zone2_cardio", "tags": {"hiit": True}}) is True

    def test_resolved_catalog_slot_is_hiit(self):
        r = _resolve("treadmill_hiit_4x4")
        slot = {"session_id": "some_other_id", "resolved": r}
        assert is_hiit_session(slot) is True

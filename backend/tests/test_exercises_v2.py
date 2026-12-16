"""Tests for exercises.json v2.1 schema validation."""

import json
import os

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXERCISES_PATH = os.path.join(REPO_ROOT, "backend", "catalog", "exercises", "v1", "exercises.json")


@pytest.fixture(scope="module")
def exercises():
    with open(EXERCISES_PATH) as f:
        data = json.load(f)
    return data


@pytest.fixture(scope="module")
def exercise_list(exercises):
    return exercises["exercises"]


@pytest.fixture(scope="module")
def exercise_map(exercise_list):
    return {e["id"]: e for e in exercise_list}


def test_version_is_2_1(exercises):
    assert exercises["version"] == "2.1"


def test_total_count(exercise_list):
    assert len(exercise_list) == 339  # C288: +1 l_sit_bars. B380: +1 dumbbell_row (split from barbell_row). C274: +1 treadmill_hiit_4x4 on top of C272's 336 (+73 library-only: 54 bodyweight ladder levels, 19 technique / try-hard / pocket drills, on C266's 263)


def test_all_have_canonical_prescription_fields(exercise_list):
    canonical = {"sets", "reps", "work_seconds", "rest_between_reps_seconds", "rest_between_sets_seconds"}
    for e in exercise_list:
        pd = e.get("prescription_defaults", {})
        pd_keys = {k for k in pd.keys() if k != "notes"}
        missing = canonical - pd_keys
        assert not missing, f"{e['id']} missing prescription fields: {missing}"


def test_all_have_root_fields(exercise_list):
    for e in exercise_list:
        assert "description" in e, f"{e['id']} missing description"
        assert "cues" in e, f"{e['id']} missing cues"
        assert "video_url" in e, f"{e['id']} missing video_url"
        assert "load_model" in e, f"{e['id']} missing load_model"


VALID_LOAD_MODELS = {"total_load", "external_load", "grade_relative", "bodyweight_only", None}


def test_load_model_values(exercise_list):
    for e in exercise_list:
        lm = e.get("load_model")
        assert lm in VALID_LOAD_MODELS, f"{e['id']} has invalid load_model: {lm}"


HANGBOARD_IDS = {
    "max_hang_5s", "max_hang_7s", "max_hang_ladder",
    "repeater_hang_7_3", "density_hangs",
    "min_edge_hang", "dead_hang_easy", "long_duration_hang",
    "one_arm_hang_assisted", "pinch_block_training",
    # New hangboard exercises
    "max_hang_10s", "horst_7_53", "repeater_15_15",
    "lopez_subhangs",
}


def test_hangboard_have_attributes(exercise_map):
    for eid in HANGBOARD_IDS:
        if eid not in exercise_map:
            continue
        e = exercise_map[eid]
        attrs = e.get("attributes", {})
        assert "edge_mm" in attrs, f"{eid} missing attributes.edge_mm"
        assert "grip" in attrs, f"{eid} missing attributes.grip"


TECHNIQUE_IDS = {
    "silent_feet_drill", "no_readjust_drill", "downclimbing_drill",
    "slow_climbing", "flag_practice", "gym_technique_boulder_drills",
    "pangullich_ladders_easy",
    # New technique drills
    "sticky_feet", "foothold_stare", "tap_and_place",
    "hover_hands", "hip_rotation_drill", "straight_arms",
    "sloth_monkey", "breathing_awareness", "one_hand_climbing",
    "three_limb_drill",
}


def test_technique_have_focus(exercise_map):
    for eid in TECHNIQUE_IDS:
        if eid not in exercise_map:
            continue
        e = exercise_map[eid]
        assert "focus" in e, f"{eid} missing focus field"


NEW_EXERCISE_IDS = {
    "max_hang_10s", "horst_7_53", "repeater_15_15", "lopez_subhangs",
    "test_max_pullup_bw", "test_repeater_7_3_to_failure",
    "campus_touches", "campus_max_ladders", "campus_switches", "campus_sprint_endurance",
    "emom_bouldering", "otm_bouldering", "linked_boulders_circuit",
    "arc_training_progressive", "threshold_long_intervals", "regeneration_climbing",
    "sticky_feet", "foothold_stare", "tap_and_place", "hover_hands",
    "hip_rotation_drill", "straight_arms", "sloth_monkey", "breathing_awareness",
    "one_hand_climbing", "three_limb_drill",
}


def test_new_exercises_exist(exercise_map):
    for eid in NEW_EXERCISE_IDS:
        assert eid in exercise_map, f"New exercise {eid} not found in catalog"


def test_no_old_prescription_fields(exercise_list):
    """Ensure no exercises still have legacy field names in prescription_defaults."""
    old_fields = {
        "hang_seconds", "hold_seconds", "hold_seconds_range",
        "duration_seconds", "duration_seconds_range", "duration_min_range",
        "total_minutes_range", "sets_range", "reps_range", "reps_per_set_range",
        "rest_seconds", "rest_seconds_range", "protocol", "steps", "rounds",
        "tempo", "intensity_pct_of_total_load", "setup_fields", "intensity_notes",
    }
    for e in exercise_list:
        pd = e.get("prescription_defaults", {})
        found = old_fields & set(pd.keys())
        assert not found, f"{e['id']} still has old fields: {found}"


def test_no_duplicate_ids(exercise_list):
    ids = [e["id"] for e in exercise_list]
    assert len(ids) == len(set(ids)), f"Duplicate IDs found: {[x for x in ids if ids.count(x) > 1]}"


def test_intensity_pct_only_in_attributes(exercise_list):
    """intensity_pct must be in attributes, not in prescription_defaults."""
    for e in exercise_list:
        pd = e.get("prescription_defaults", {})
        assert "intensity_pct_of_total_load" not in pd, f"{e['id']} still has intensity_pct in prescription_defaults"
        assert "intensity_pct" not in pd, f"{e['id']} has intensity_pct in prescription_defaults"


# --- grade_ref / grade_offset validation ---

# A292: lead_pe_anchor is derived (max(OS, RP − 3 half grades)), not a stored grade.
VALID_GRADE_REFS = {"boulder_max_rp", "boulder_max_os", "lead_max_os", "lead_max_rp", "lead_pe_anchor"}

CAMPUS_IDS = {
    "pangullich_ladders_easy", "campus_laddering_feet_off",
    "campus_laddering_feet_on", "campus_bumps", "campus_double_dyno",
}


def test_grade_relative_non_campus_have_grade_ref(exercise_list):
    """All grade_relative exercises except campus board must have grade_ref."""
    for e in exercise_list:
        if e.get("load_model") != "grade_relative":
            continue
        if e["id"] in CAMPUS_IDS:
            continue
        pd = e.get("prescription_defaults", {})
        assert pd.get("grade_ref") is not None, (
            f"{e['id']} is grade_relative but missing grade_ref"
        )


def test_grade_ref_canonical_values(exercise_list):
    """grade_ref must be one of the 5 canonical values when present."""
    for e in exercise_list:
        pd = e.get("prescription_defaults", {})
        gr = pd.get("grade_ref")
        if gr is None:
            continue
        assert gr in VALID_GRADE_REFS, (
            f"{e['id']} has invalid grade_ref: {gr}"
        )


def test_grade_offset_range(exercise_list):
    """grade_offset must be int in [-6, 1] when present."""
    for e in exercise_list:
        pd = e.get("prescription_defaults", {})
        go = pd.get("grade_offset")
        if go is None:
            continue
        assert isinstance(go, int), f"{e['id']} grade_offset is not int: {type(go)}"
        assert -6 <= go <= 1, f"{e['id']} grade_offset out of range: {go}"


def test_grade_ref_implies_grade_offset(exercise_list):
    """If grade_ref is set, grade_offset must also be set (and vice versa)."""
    for e in exercise_list:
        pd = e.get("prescription_defaults", {})
        gr = pd.get("grade_ref")
        go = pd.get("grade_offset")
        if gr is not None:
            assert go is not None, f"{e['id']} has grade_ref but no grade_offset"
        if go is not None:
            assert gr is not None, f"{e['id']} has grade_offset but no grade_ref"


def test_timed_rep_exercises_have_correct_volume(exercise_list):
    """Exercises with reps > 1 AND work_seconds > 0 must have numeric reps and sets.

    The guided session timer loops sets × reps work intervals.
    This test verifies the data contract: sets and reps are both positive integers
    so the timer can compute total_work_intervals = sets × reps.
    """
    timed_rep_exercises = []
    for e in exercise_list:
        pd = e.get("prescription_defaults", {})
        reps = pd.get("reps")
        work_s = pd.get("work_seconds")
        if reps is not None and isinstance(reps, int) and reps > 1 and work_s and work_s > 0:
            # Technique drills use work_seconds as total drill time, not interval duration
            if e.get("category") == "technique":
                continue
            timed_rep_exercises.append(e)

    # At least density_hangs, repeater_hang_7_3, repeater_15_15 must be in this set
    ids = {e["id"] for e in timed_rep_exercises}
    assert "density_hangs" in ids
    assert "repeater_hang_7_3" in ids
    assert "repeater_15_15" in ids

    for e in timed_rep_exercises:
        pd = e["prescription_defaults"]
        sets = pd.get("sets")
        reps = pd.get("reps")
        work_s = pd.get("work_seconds")
        rest_sets = pd.get("rest_between_sets_seconds")

        assert isinstance(sets, int) and sets >= 1, f"{e['id']} sets must be positive int"
        assert isinstance(reps, int) and reps >= 2, f"{e['id']} reps must be >= 2"
        assert isinstance(work_s, (int, float)) and work_s > 0, f"{e['id']} work_seconds must be > 0"
        if sets > 1:
            assert rest_sets is not None and rest_sets > 0, f"{e['id']} must have rest_between_sets_seconds"

        total_intervals = sets * reps
        assert total_intervals >= 4, (
            f"{e['id']}: sets={sets} × reps={reps} = {total_intervals} intervals — "
            "seems too low for a timed-rep protocol"
        )


def test_density_hangs_protocol(exercise_map):
    """density_hangs must match Tyler Nelson protocol: 3 grips × 3 hangs, 90s rep rest."""
    dh = exercise_map["density_hangs"]
    pd = dh["prescription_defaults"]
    assert pd["sets"] == 3
    assert pd["reps"] == 3
    assert pd["work_seconds"] == 30
    assert pd["rest_between_reps_seconds"] == 90, "Nelson protocol: 90s rest between hangs"
    assert pd["rest_between_sets_seconds"] == 180


# --- B56: heavy conditioning muscle group expansion ---

B56_EXERCISE_IDS = {"dumbbell_bench_press", "bicep_curl", "lateral_raise"}


def test_b56_exercises_exist(exercise_map):
    """B56 exercises must be present in the catalog."""
    for eid in B56_EXERCISE_IDS:
        assert eid in exercise_map, f"B56 exercise {eid} not found in catalog"


def test_b56_exercises_patterns(exercise_map):
    """B56 exercises must have the correct new patterns."""
    assert exercise_map["bicep_curl"]["pattern"] == "elbow_flexion"
    assert exercise_map["lateral_raise"]["pattern"] == "shoulder_isolation"
    assert exercise_map["dumbbell_bench_press"]["pattern"] == "push"


# --- B224: forearms + biceps main expansion ---

B224_NEW_IDS = {
    "wrist_roller", "wide_pinch_extended_wrist_hold", "heavy_reverse_wrist_curl",
    "weighted_chinup", "hammer_curl", "reverse_barbell_curl",
}


def test_b224_new_exercises_exist(exercise_map):
    for eid in B224_NEW_IDS:
        assert eid in exercise_map, f"B224 exercise {eid} not found in catalog"


def test_b224_new_exercises_have_required_fields(exercise_map):
    required = {
        "id", "name", "description", "role", "domain", "pattern",
        "equipment_required", "load_model", "cues", "category",
        "intensity_level", "fatigue_cost", "recency_group",
        "prescription_defaults", "video_url",
    }
    for eid in B224_NEW_IDS:
        e = exercise_map[eid]
        missing = required - set(e.keys())
        assert not missing, f"{eid} missing fields: {missing}"


def test_b224_new_exercises_vocabulary_compliance(exercise_map, exercise_list):
    """All enum-valued fields must take values already present in the catalog."""
    valid_roles = set()
    valid_domains = set()
    valid_patterns = set()
    valid_equipment = set()
    valid_intensity = set()
    valid_categories = set()
    for e in exercise_list:
        valid_roles.update(e.get("role") or [])
        valid_domains.update(e.get("domain") or [])
        p = e.get("pattern")
        if isinstance(p, list):
            valid_patterns.update(p)
        elif isinstance(p, str):
            valid_patterns.add(p)
        valid_equipment.update(e.get("equipment_required") or [])
        valid_equipment.update(e.get("equipment_required_any") or [])
        if e.get("intensity_level"):
            valid_intensity.add(e["intensity_level"])
        if e.get("category"):
            valid_categories.add(e["category"])

    for eid in B224_NEW_IDS:
        e = exercise_map[eid]
        for r in e["role"]:
            assert r in valid_roles, f"{eid} role {r!r} not canonical"
        for d in e["domain"]:
            assert d in valid_domains, f"{eid} domain {d!r} not canonical"
        pats = e["pattern"] if isinstance(e["pattern"], list) else [e["pattern"]]
        for p in pats:
            assert p in valid_patterns, f"{eid} pattern {p!r} not canonical"
        for eq in (e.get("equipment_required") or []):
            assert eq in valid_equipment, f"{eid} equipment {eq!r} not canonical"
        assert e["intensity_level"] in valid_intensity, (
            f"{eid} intensity_level {e['intensity_level']!r} not canonical"
        )
        assert e["category"] in valid_categories, (
            f"{eid} category {e['category']!r} not canonical"
        )
        assert isinstance(e["fatigue_cost"], int) and 0 <= e["fatigue_cost"] <= 10, (
            f"{eid} fatigue_cost out of [0,10]: {e['fatigue_cost']}"
        )


def test_c231_intensity_level_canonical_enum(exercise_list):
    """C231: every intensity_level must be in the canonical 5-value set.

    Drift singletons ``moderate`` and ``very_high`` were normalized into the
    5-value ordinal set (``moderate``→``medium``, ``very_high``→``high``).
    """
    canonical = {"very_low", "low", "medium", "high", "max"}
    offenders = {
        e["id"]: e["intensity_level"]
        for e in exercise_list
        if e.get("intensity_level") and e["intensity_level"] not in canonical
    }
    assert not offenders, f"non-canonical intensity_level values: {offenders}"


def test_b224_forearms_biceps_main_reach_n3_gym_full(exercise_list):
    """After B224 catalog expansion, forearms and biceps pools have main >= 3 in gym_full."""
    from backend.engine.body_part_picker import build_body_part_index, _exercise_fits_equipment
    from backend.engine.equipment_utils import expand_equipment
    by_id = {e["id"]: e for e in exercise_list}
    index = build_body_part_index(exercise_list)
    gym_full = expand_equipment([
        "hangboard", "pullup_bar", "band", "weight", "dumbbell", "kettlebell",
        "foam_roller", "resistance_band", "ab_wheel", "bench", "barbell",
        "rings", "pinch_block", "cable_machine", "leg_press", "loading_pin",
    ])
    for bp in ["forearms", "biceps"]:
        kept = [by_id[i] for i in index[bp] if _exercise_fits_equipment(by_id[i], gym_full)]
        main_count = sum(1 for e in kept if "main" in (e.get("role") or []))
        assert main_count >= 3, (
            f"{bp}: only {main_count} main exercises in gym_full — "
            f"B224 catalog expansion did not satisfy N=3 target"
        )

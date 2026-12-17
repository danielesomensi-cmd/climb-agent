"""A338 — the athlete context findings of audit D291 (synthetic rows only).

- D291-13: «Storico per esercizio (28 gg)» — every exercise with an external
  load (or a grade) from ``actual_exercises`` of hot + archived weeks, custom
  included, with dose, kg, label, next load and the ``STALLED`` /
  ``HARD_LOOP`` flags; reps / seconds in «Esercizi fatti» (now 7 days).
- D291-08: «Varietà» — fixed exercises (anchored, key formats, the engine's
  «same movement» lifts) never «overused»; relative threshold per category;
  the least used equipment-compatible alternatives; the same-kind alert of
  ``--simulate``.
- D291-16: a past session still «planned» shows as «non fatta».
- D291-14 (context part): technique / try-hard «last target → result → next»,
  ``TARGET_NOT_MEASURED`` and ``AT_CEILING_NO_EVIDENCE``.

climb-agent is public: no health value anywhere in here.
"""

from __future__ import annotations

import importlib.util
import json
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path

import pytest

from backend.engine import athlete_context as ac
from backend.engine import bw_ladders as _bw

TODAY = "2026-12-17"  # Thursday

CAT = {
    "bench_press": {"category": "strength_accessory", "pattern": "push", "role": ["accessory"],
                    "recency_group": "bench_press", "intensity_level": "medium",
                    "equipment_required": ["barbell", "bench"], "name": "Bench Press"},
    "dumbbell_fly": {"category": "strength_accessory", "pattern": "push", "role": ["accessory"],
                     "recency_group": "chest_fly", "intensity_level": "medium", "equipment_required": ["dumbbell"]},
    "pushup": {"category": "strength_accessory", "pattern": "push", "role": ["accessory"],
               "recency_group": "pushup_variants", "intensity_level": "medium", "equipment_required": []},
    "ring_pushup": {"category": "strength_accessory", "pattern": "push", "role": ["accessory"],
                    "recency_group": "pushup_variants", "intensity_level": "medium", "equipment_required": ["rings"]},
    "weighted_pullup": {"category": "main_strength", "pattern": "pull_vertical", "role": ["main"],
                        "recency_group": "pullup_variants", "intensity_level": "max",
                        "equipment_required": ["pullup_bar"]},
    "chinup": {"category": "strength_accessory", "pattern": "pull_vertical", "role": ["accessory"],
               "recency_group": "pullup_variants", "intensity_level": "medium", "equipment_required": ["pullup_bar"]},
    "barbell_row": {"category": "strength_accessory", "pattern": "pull_horizontal", "role": ["accessory"],
                    "recency_group": "horizontal_pull", "intensity_level": "medium",
                    "equipment_required": ["barbell"]},
    "inverted_row": {"category": "strength_accessory", "pattern": "pull_horizontal", "role": ["accessory"],
                     "recency_group": "horizontal_pull", "intensity_level": "medium", "equipment_required": ["rings"]},
    "lock_off_isometric": {"category": "main_strength", "pattern": "pull_vertical", "role": ["main"],
                           "recency_group": "pullup_lock_off", "intensity_level": "high",
                           "equipment_required": ["pullup_bar"]},
    "campus_like_pull": {"category": "main_strength", "pattern": "pull_vertical", "role": ["main"],
                         "recency_group": "campus_like", "intensity_level": "high", "finger_load": "high",
                         "equipment_required": []},
    "goblet_squat": {"category": "strength_accessory", "pattern": "squat", "role": ["accessory"],
                     "recency_group": "squat", "intensity_level": "medium", "equipment_required": ["dumbbell"]},
    "split_squat": {"category": "strength_accessory", "pattern": "lunge", "role": ["accessory"],
                    "recency_group": "split_squat", "intensity_level": "medium", "equipment_required": ["dumbbell"]},
    "copenhagen_plank": {"category": "core", "pattern": "anti_lateral_flexion", "role": ["accessory"],
                         "recency_group": "core_anti_lateral", "intensity_level": "medium",
                         "equipment_required": []},
    "pallof_press": {"category": "core", "pattern": "anti_rotation", "role": ["accessory"],
                     "recency_group": "core_anti_rotation", "intensity_level": "medium",
                     "equipment_required": ["resistance_band"]},
    "dead_bug": {"category": "core", "pattern": "anti_extension", "role": ["accessory"],
                 "recency_group": "core_anti_extension", "intensity_level": "low", "equipment_required": []},
    "ab_wheel_rollout": {"category": "core", "pattern": "anti_extension", "role": ["accessory"],
                         "recency_group": "core_rollout", "intensity_level": "medium",
                         "equipment_required": ["ab_wheel"], "contraindications": ["lower_back_sensitive"]},
    "max_hang_7s": {"category": "main_strength", "pattern": "isometric_hang", "role": ["main"],
                    "recency_group": "max_hang", "intensity_level": "max", "equipment_required": ["hangboard"]},
    "limit_bouldering": {"category": "main_strength", "pattern": "climbing_limit_boulder", "role": ["main"],
                         "recency_group": "gym_limit_bouldering", "intensity_level": "max",
                         "equipment_required_any": ["gym_boulder", "spraywall"]},
    "glued_feet_board": {"category": "technique", "pattern": "technique_drill", "role": ["library"],
                         "recency_group": "technique_footwork_steep", "intensity_level": "medium"},
    "no_readjust_drill": {"category": "technique", "pattern": "technique_drill", "role": ["technique"],
                          "recency_group": "technique_footwork_drills", "intensity_level": "low"},
    "tech_barn_door_2000": {"category": "technique", "pattern": "technique_drill", "role": ["technique"],
                            "recency_group": "technique_body_position_drills", "intensity_level": "medium"},
    "silent_feet_drill": {"category": "technique", "pattern": "technique_drill", "role": ["technique"],
                          "recency_group": "technique_footwork_drills", "intensity_level": "low"},
    "general_pulse_raise": {"category": "warmup_general", "pattern": "locomotion", "role": ["warmup"],
                            "recency_group": "pulse_raise", "intensity_level": "low"},
}


#: Core exercises that are no bodyweight-ladder level (synthetic ids).
CORE_EXTRA = {
    "syn_core_a": {"category": "core", "pattern": "anti_extension", "role": ["accessory"], "recency_group": "syn_g1",
                   "intensity_level": "medium", "equipment_required": [], "contraindications": ["lower_back_sensitive"]},
    "syn_core_b": {"category": "core", "pattern": "anti_extension", "role": ["accessory"], "recency_group": "syn_g1",
                   "intensity_level": "medium", "equipment_required": ["ab_wheel"]},
    "syn_core_c": {"category": "core", "pattern": "rotation", "role": ["accessory"], "recency_group": "syn_g2",
                   "intensity_level": "high", "equipment_required": ["resistance_band"]},
    "syn_core_low": {"category": "core", "pattern": "anti_extension", "role": ["accessory"], "recency_group": "syn_g3",
                     "intensity_level": "low", "equipment_required": []},
}


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------

def _monday(d: str) -> str:
    x = date.fromisoformat(d)
    return (x - timedelta(days=x.weekday())).isoformat()


def _plans(by_date: dict) -> dict:
    """``{monday: plan}`` with one week per Monday of the dates given."""
    plans: dict = {}
    for d, sessions in by_date.items():
        ws = _monday(d)
        plan = plans.setdefault(ws, {"start_date": ws, "weeks": [{"week_index": 1, "days": [
            {"date": (date.fromisoformat(ws) + timedelta(days=k)).isoformat(), "sessions": []} for k in range(7)]}],
            "profile_snapshot": {"hard_cap_per_week": 4}})
        for day in plan["weeks"][0]["days"]:
            if day["date"] == d:
                day["sessions"].extend(sessions)
    return plans


def _done(slot, sid, actual, **kw):
    return {"slot": slot, "session_id": sid, "status": "done", "actual_exercises": actual, **kw}


def _bench(d, load, label, reps_last=None, sets=(4, 4)):
    e = {"exercise_id": "bench_press", "completed": True, "completed_sets": sets[0], "prescribed_sets": sets[1],
         "prescribed_reps": 6, "used_external_load_kg": load}
    if label:
        e["feedback_label"] = label
    if reps_last is not None:
        e["last_set_reps"] = reps_last
    return {d: [_done("lunch", "upper_push_arms_lunch", [e])]}


def _merge(*dicts) -> dict:
    out: dict = {}
    for d in dicts:
        for k, v in d.items():
            out.setdefault(k, []).extend(v)
    return out


def _history_state(extra: dict | None = None):
    by_date = _merge(
        _bench("2026-11-26", 80, "hard", reps_last=5),
        _bench("2026-12-03", 80, "hard"),
        _bench("2026-12-10", 80, "hard", sets=(2, 4)),
        {"2026-12-01": [_done("lunch", "custom_cs_fly", [
            {"exercise_id": "dumbbell_fly", "completed": True, "completed_sets": 3, "prescribed_sets": 3,
             "prescribed_reps": 12, "used_external_load_kg": 16, "feedback_label": "ok"},
            {"exercise_id": "ring_pushup", "completed": True, "completed_sets": 3, "prescribed_sets": 3,
             "prescribed_reps": 8, "used_external_load_kg": 0}], is_custom=True, name="Work — petto")]},
        {"2026-12-08": [_done("lunch", "upper_push_arms_lunch", [
            {"exercise_id": "dumbbell_fly", "completed": True, "completed_sets": 3, "prescribed_sets": 3,
             "prescribed_reps": 12, "used_external_load_kg": 16, "feedback_label": "ok"}])]},
        {"2026-12-15": [_done("lunch", "upper_push_arms_lunch", [
            {"exercise_id": "dumbbell_fly", "completed": True, "completed_sets": 3, "prescribed_sets": 4,
             "prescribed_reps": 12, "used_external_load_kg": 16}])]},
        {"2026-12-12": [_done("morning", "custom_cs_hang", [
            {"exercise_id": "max_hang_7s", "completed": True, "completed_sets": 5, "prescribed_sets": 5,
             "prescribed_reps": 1, "prescribed_work_seconds": 7, "hang_margin": "3-5",
             "used_external_load_kg": 30, "used_total_load_kg": 108, "feedback_label": "easy"}],
            is_custom=True, name="Casa — trave")]},
        {"2026-12-05": [_done("evening", "limit_boulder_gym", [
            {"exercise_id": "limit_bouldering", "completed": True, "used_grade": "7B"}])],
         "2026-12-09": [_done("evening", "limit_boulder_gym", [
             {"exercise_id": "limit_bouldering", "completed": True, "used_grade": "7B"}])],
         "2026-12-16": [_done("evening", "limit_boulder_gym", [
             {"exercise_id": "limit_bouldering", "completed": True, "used_grade": "7B"}])]},
        # A test session never counts; a skipped one neither.
        {"2026-12-02": [_done("evening", "test_max_hang_7s", [
            {"exercise_id": "max_hang_7s", "completed": True, "completed_sets": 3, "used_external_load_kg": 40}]),
            {"slot": "lunch", "session_id": "upper_push_arms_lunch", "status": "skipped", "actual_exercises": [
                {"exercise_id": "bench_press", "completed": True, "completed_sets": 4,
                 "used_external_load_kg": 90}]}]},
        # Older than 28 days: outside the window.
        _bench("2026-11-12", 85, "ok"),
        extra or {},
    )
    plans = _plans(by_date)
    # The first weeks live in the archive (A221), the rest is hot.
    archived = [{"week_start": ws, "plan": plans.pop(ws)} for ws in sorted(plans) if ws < "2026-11-30"]
    state = {
        "week_plans": plans,
        "working_loads": {"entries": [
            {"key": "bench_press", "exercise_id": "bench_press", "updated_at": "2026-12-10",
             "next_external_load_kg": 80.0, "dp_target_reps": 6, "dp_range": [6, 8]},
            {"key": "dumbbell_fly|old", "exercise_id": "dumbbell_fly", "updated_at": "2026-11-01",
             "next_external_load_kg": 14.0},
            {"key": "dumbbell_fly|bench", "exercise_id": "dumbbell_fly", "updated_at": "2026-12-15",
             "next_external_load_kg": 16.0, "dp_target_reps": 12, "dp_range": [12, 15]},
            {"key": "limit_bouldering", "exercise_id": "limit_bouldering", "updated_at": "2026-12-16",
             "next_target_grade": "7B"},
        ]},
    }
    return state, archived


ANCHORS = {"exercises": {"max_hang_7s": {"external": 30.0, "total": 108.0, "rep_scheme": "5x7s"},
                         "weighted_pullup": None}}


def _hist(state=None, archived=None, **kw):
    if state is None:
        state, archived = _history_state()
    return ac.exercise_history(state, TODAY, archived_weeks=archived, catalog=CAT, anchors=ANCHORS, **kw)


def _row(h, ex):
    return next(r for r in h["exercises"] if r["exercise_id"] == ex)


# ---------------------------------------------------------------------------
# D291-13 — per-exercise history
# ---------------------------------------------------------------------------

class TestExerciseHistory:
    def test_window_sources_and_exclusions(self):
        h = _hist()
        assert (h["window_start"], h["window_end"], h["days"]) == ("2026-11-19", TODAY, 28)
        ids = {r["exercise_id"] for r in h["exercises"]}
        # Archived (11-26) + hot weeks, engine + custom; 0 kg only (ring_pushup) left out.
        assert ids == {"bench_press", "dumbbell_fly", "max_hang_7s", "limit_bouldering"}
        bench = _row(h, "bench_press")
        # 11-12 is outside the window, the test session and the skipped session never count.
        assert [x["date"] for x in bench["exposures"]] == ["2026-11-26", "2026-12-03", "2026-12-10"]
        assert all(x["load_kg"] == 80 for x in bench["exposures"])
        fly = _row(h, "dumbbell_fly")
        assert fly["exposures"][0]["is_custom"] is True and fly["exposures"][0]["session"] == "Work — petto"
        assert [x["date"] for x in _row(h, "max_hang_7s")["exposures"]] == ["2026-12-12"]

    def test_dose_fields(self):
        h = _hist()
        first = _row(h, "bench_press")["exposures"][0]
        assert (first["completed_sets"], first["prescribed_sets"], first["reps"], first["last_set_reps"]) == (4, 4, 6, 5)
        hang = _row(h, "max_hang_7s")["exposures"][0]
        assert (hang["reps"], hang["work_seconds"], hang["hang_margin"]) == (1, 7, "3-5")

    def test_hard_loop_and_stalled(self):
        h = _hist()
        bench = _row(h, "bench_press")
        assert bench["flags"] == ["STALLED", "HARD_LOOP"]
        assert bench["run"] == {"value": 80, "stalled": 3, "hard": 3}
        # A label-less or «ok» session at the same load is still a stall, never a hard loop.
        assert _row(h, "dumbbell_fly")["flags"] == ["STALLED"]
        # Grade-only exercise: the same grade three times.
        lim = _row(h, "limit_bouldering")
        assert lim["by_grade"] is True and lim["flags"] == ["STALLED"] and lim["run"]["value"] == "7B"
        assert _row(h, "max_hang_7s")["flags"] == []
        # Flagged rows first.
        assert [r["exercise_id"] for r in h["exercises"]][-1] == "max_hang_7s"

    def test_loop_resolved_by_a_new_load(self):
        state, archived = _history_state(_bench("2026-12-14", 75, "ok"))
        bench = _row(_hist(state, archived), "bench_press")
        assert bench["flags"] == [] and bench["run"] == {"value": 75, "stalled": 1, "hard": 0}

    def test_two_hard_at_the_same_load_after_a_change(self):
        state, archived = _history_state(_merge(_bench("2026-12-14", 77.5, "hard"),
                                                _bench("2026-12-16", 77.5, "very_hard")))
        bench = _row(_hist(state, archived), "bench_press")
        assert bench["flags"] == ["HARD_LOOP"] and bench["run"]["hard"] == 2

    def test_next_load(self):
        h = _hist()
        assert _row(h, "bench_press")["next"] == {
            "source": "working_load", "external_kg": 80.0, "total_kg": None, "target_grade": None,
            "target_reps": 6, "rep_range": [6, 8], "updated_at": "2026-12-10"}
        # Setup-keyed entries: the most recently updated one.
        assert _row(h, "dumbbell_fly")["next"]["external_kg"] == 16.0
        assert _row(h, "limit_bouldering")["next"]["target_grade"] == "7B"
        # Anchored: the anchored load, never the raw working load.
        assert _row(h, "max_hang_7s")["next"] == {"source": "anchored", "external_kg": 30.0, "total_kg": 108.0,
                                                  "rep_scheme": "5x7s"}

    def test_pure_and_deterministic(self):
        state, archived = _history_state()
        snap = deepcopy((state, archived))
        assert _hist(state, archived) == _hist(state, archived)
        assert (state, archived) == snap
        json.dumps(_hist(state, archived))

    def test_context_render_and_warnings(self):
        state, archived = _history_state()
        ctx = ac.build_athlete_context(state, TODAY, archived_weeks=archived, catalog=CAT, with_proposals=False,
                                       include_next_week=False)
        assert ctx["version"] == ac.VERSION == "a338.1"
        assert {r["exercise_id"] for r in ctx["exercise_history"]["exercises"]} >= {"bench_press", "dumbbell_fly"}
        text = ac.render_text(ctx)
        assert "## Storico per esercizio (28 gg: 2026-11-19 → 2026-12-17" in text
        section = text.split("## Storico per esercizio", 1)[1].split("\n## ", 1)[0].splitlines()
        line = next(l for l in section if l.startswith("  bench_press [strength_accessory] STALLED HARD_LOOP:"))
        assert "11-26 4/4×6 (ultima 5) 80 kg «hard»" in line
        assert "12-10 2/4×6 80 kg «hard»" in line
        assert line.endswith("→ prossimo: 80 kg · 6 reps (range 6-8)")
        hang = next(l for l in section if l.startswith("  max_hang_7s ["))
        assert "12-12 5/5×7 s (margine 3-5 s) 30 kg «easy»" in hang
        # Anchored exercise: the anchored load, never the raw working load (no
        # tested max in this state → not available).
        assert hang.endswith("→ prossimo: ancorato, non disponibile (massimale non testato)")
        assert ac._next_text({"source": "anchored", "external_kg": 30.0, "rep_scheme": "5x7s"}) == (
            "prossimo (ancorato): +30 kg a 5x7s — da «Carichi ancorati oggi»")
        codes = {w["code"]: w for w in ctx["warnings"]}
        assert "HARD_LOOP" in codes and "bench_press: 3 «hard» di fila a 80 kg" in codes["HARD_LOOP"]["message"]
        assert codes["STALLED"]["exercise_ids"] == ["bench_press", "dumbbell_fly", "limit_bouldering"]


class TestRecentExercisesDose:
    def test_reps_and_seconds_in_the_rows(self):
        state, archived = _history_state()
        ctx = ac.build_athlete_context(state, TODAY, archived_weeks=archived, catalog=CAT, with_proposals=False,
                                       include_next_week=False)
        text = ac.render_text(ctx)
        assert "## Esercizi fatti negli ultimi 7 giorni (2026-12-10 → 2026-12-17)" in text
        assert "  dumbbell_fly [strength_accessory]: 2026-12-15 3/4 serie ×12 16 kg" in text
        assert "  max_hang_7s [main_strength]: 2026-12-12 5/5 serie ×7 s (margine 3-5 s) 30 kg «easy»" in text
        assert "  limit_bouldering [main_strength]: 2026-12-16 7B" in text
        rx = ctx["recent_exercises"]
        row = next(r for r in rx["exercises"] if r["exercise_id"] == "dumbbell_fly")
        assert (row["done"][0]["reps"], row["done"][0]["work_seconds"]) == (12, None)
        # The no-repeat rule is still 48 h.
        assert rx["no_repeat_days"] == 2

    def test_warmups_hidden_in_the_text_only(self):
        state, archived = _history_state({"2026-12-16": [_done("lunch", "custom_cs_w", [
            {"exercise_id": "general_pulse_raise", "completed": True, "completed_sets": 1, "prescribed_sets": 1,
             "prescribed_work_seconds": 300}], is_custom=True, name="W")]})
        ctx = ac.build_athlete_context(state, TODAY, archived_weeks=archived, catalog=CAT, with_proposals=False,
                                       include_next_week=False)
        assert any(r["exercise_id"] == "general_pulse_raise" for r in ctx["recent_exercises"]["exercises"])
        text = ac.render_text(ctx)
        assert "general_pulse_raise [" not in text
        assert "(+ 1 esercizi di riscaldamento / defaticamento / mobilità non mostrati)" in text


# ---------------------------------------------------------------------------
# D291-16 — a past session still «planned»
# ---------------------------------------------------------------------------

class TestMissedSession:
    def test_past_planned_session_reads_non_fatta(self):
        by_date = {
            "2026-12-13": [{"slot": "evening", "session_id": "custom_cs_bf", "is_custom": True,
                            "name": "Boulder Forest — tecnica", "tags": {"hard": True, "finger": True},
                            "exercises": [{"exercise_id": "limit_bouldering", "sets": 4}]}],
            "2026-12-14": [_done("lunch", "custom_cs_ok", [{"exercise_id": "pushup", "completed": True,
                                                              "completed_sets": 3}], is_custom=True, name="Ok")],
            "2026-12-17": [{"slot": "evening", "session_id": "technique_focus_gym", "status": "planned"}],
        }
        st = {"week_plans": _plans(by_date)}
        ctx = ac.build_athlete_context(st, TODAY, catalog=CAT, with_proposals=False, include_next_week=False)
        rows = ctx["recent"]["sessions"]
        missed = [s for s in rows if s.get("missed")]
        assert [(s["date"], s["session_id"], s["status"]) for s in missed] == [
            ("2026-12-13", "custom_cs_bf", "planned")]
        assert missed[0]["stimuli"] == [] and "limit_power" in missed[0]["planned_stimuli"]
        # Today's planned session is not past: not in the last 7 days.
        assert all(s["date"] < TODAY for s in rows)
        text = ac.render_text(ctx)
        assert ("  2026-12-13 evening  custom «Boulder Forest — tecnica» [non fatta] stimoli previsti: limit_power"
                in text)
        assert "  2026-12-14 lunch    custom «Ok» [done]" in text


# ---------------------------------------------------------------------------
# D291-08 — variety
# ---------------------------------------------------------------------------

def _variety_state(core_sessions: int, extra: dict | None = None):
    """Core sessions on consecutive days from 12-01: pallof_press in each, plus
    copenhagen_plank in the first 3; weighted_pullup / bench_press (fixed) and
    limit_bouldering (key) in every one of them."""
    by_date: dict = {}
    d0 = date(2026, 12, 1)
    for k in range(core_sessions):
        d = (d0 + timedelta(days=k)).isoformat()
        rows = [{"exercise_id": "pallof_press", "completed": True, "completed_sets": 3},
                {"exercise_id": "weighted_pullup", "completed": True, "completed_sets": 4},
                {"exercise_id": "bench_press", "completed": True, "completed_sets": 4},
                {"exercise_id": "limit_bouldering", "completed": True, "completed_sets": 4}]
        if k < 3:
            rows.append({"exercise_id": "copenhagen_plank", "completed": True, "completed_sets": 3})
        by_date[d] = [_done("lunch", f"custom_cs_{k}", rows, is_custom=True, name=f"S{k}")]
    for d, v in (extra or {}).items():
        by_date.setdefault(d, []).extend(v)
    return {"week_plans": _plans(by_date),
            "equipment": {"home": ["pullup_bar", "resistance_band"],
                          "gyms": [{"gym_id": "g", "equipment": ["rings", "dumbbell"]}]}}


@pytest.fixture
def fixed_bench(monkeypatch):
    """The engine's «same movement» lifts, pinned for the test (the real list
    is read from the session catalog, which other briefs may change)."""
    monkeypatch.setattr(ac, "same_movement_ids", lambda: frozenset({"bench_press"}))


class TestVariety:
    def test_fixed_exercises_never_overused(self, fixed_bench):
        v = ac._variety(_variety_state(4), date(2026, 12, 17), None, CAT)
        # Counted as before …
        assert v["exercise_counts"]["weighted_pullup"] == 4 and v["exercise_counts"]["bench_press"] == 4
        # … but never flagged: anchored, same movement, key format.
        assert v["overused_exercises"] == ["pallof_press", "copenhagen_plank"]
        assert v["overused"] == ["core_anti_rotation", "core_anti_lateral"]
        reasons = {e["exercise_id"]: e["reason"] for e in v["excluded"]}
        assert reasons == {"weighted_pullup": "anchored", "bench_press": "same_movement",
                           "limit_bouldering": "key_format"}
        assert v["rule"] == {"min_count": 3, "session_share": 0.4}

    def test_threshold_is_relative_to_the_category(self, fixed_bench):
        # 3 of 4 core sessions → overused; 3 of 10 → not (30 % < 40 %).
        assert "copenhagen_plank" in ac._variety(_variety_state(4), date(2026, 12, 17), None, CAT)["overused_exercises"]
        v = ac._variety(_variety_state(10), date(2026, 12, 17), None, CAT)
        assert v["overused_exercises"] == ["pallof_press"]
        core = next(c for c in v["categories"] if c["category"] == "core")
        assert core["sessions"] == 10
        assert [(e["exercise_id"], e["count"], e["share"], e["overused"]) for e in core["exercises"]] == [
            ("pallof_press", 10, 1.0, True), ("copenhagen_plank", 3, 0.3, False)]
        # Under the floor nothing is overused, whatever the share.
        assert ac._variety(_variety_state(2), date(2026, 12, 17), None, CAT)["overused_exercises"] == []

    def test_alternatives_least_used_compatible_one_per_group(self, fixed_bench):
        v = ac._variety(_variety_state(4), date(2026, 12, 17), None, CAT)
        alts = {c["category"]: [a["exercise_id"] for a in c["alternatives"]] for c in v["categories"]}
        # Pull: barbell_row needs a barbell (nowhere) → never; weighted_pullup is
        # anchored; campus_like_pull is finger-heavy. One per recency group.
        assert set(alts["pull"]) == {"chinup", "inverted_row", "lock_off_isometric"}
        # Push: bench_press is a fixed lift (and needs a barbell); pushup and
        # ring_pushup are levels of a bodyweight ladder whose current level is
        # unknown here → not proposed.
        idx = _bw.family_index()
        assert "pushup" in idx and "ring_pushup" in idx
        assert alts["push"] == ["dumbbell_fly"]
        # With the ladder's current level known, that level (and only it) is proposed.
        fam, lvl = idx["ring_pushup"]
        v2 = ac._variety(_variety_state(4), date(2026, 12, 17), None, CAT, ladder_levels={fam: lvl})
        push = next(c for c in v2["categories"] if c["category"] == "push")
        assert sorted(a["exercise_id"] for a in push["alternatives"]) == ["dumbbell_fly", "ring_pushup"]
        # Core: copenhagen_plank, pallof_press, ab_wheel_rollout are ladder
        # levels (unknown level here); dead_bug is activation (low).
        assert alts["core"] == []
        cat2 = {**CAT, **CORE_EXTRA}
        core = next(c for c in ac._variety(_variety_state(4), date(2026, 12, 17), None, cat2)["categories"]
                    if c["category"] == "core")
        # Least used first (never used), one per recency group.
        assert [a["exercise_id"] for a in core["alternatives"]] in (
            ["syn_core_a", "syn_core_c"], ["syn_core_c", "syn_core_a"])
        assert all(a["count"] == 0 and a["last_date"] is None for a in core["alternatives"])
        # Deterministic.
        assert ac._variety(_variety_state(4), date(2026, 12, 17), None, cat2) == \
            ac._variety(_variety_state(4), date(2026, 12, 17), None, cat2)

    def test_alternatives_respect_contraindications(self, fixed_bench):
        st = _variety_state(4)
        cat2 = {**CAT, **CORE_EXTRA}
        st["limitations"] = {"active_flags": ["lower_back_sensitive"]}
        core = next(c for c in ac._variety(st, date(2026, 12, 17), None, cat2)["categories"] if c["category"] == "core")
        assert [a["exercise_id"] for a in core["alternatives"]] == ["syn_core_c"]

    def test_tested_athlete_prefers_intensity_on_ties(self, fixed_bench):
        v = ac._variety(_variety_state(4), date(2026, 12, 17), None, CAT, tested=True)
        pull = next(c for c in v["categories"] if c["category"] == "pull")
        assert pull["alternatives"][0]["exercise_id"] == "lock_off_isometric"

    def test_ladder_alternatives_only_at_the_current_level(self):
        idx = _bw.family_index()
        fam = next(f for f in sorted({f for f, _ in idx.values()})
                   if len([e for e, (ff, _l) in idx.items() if ff == f]) >= 3)
        levels = sorted((lvl, e) for e, (ff, lvl) in idx.items() if ff == fam)[:3]
        cat = {e: {"category": "core", "pattern": "compression", "role": ["ladder"], "recency_group": f"g{lvl}",
                   "intensity_level": "medium", "equipment_required": []} for lvl, e in levels}
        out = ac._variety_alternatives({}, cat, {}, {}, {}, date(2026, 12, 17), {fam: levels[1][0]})
        assert [a["exercise_id"] for a in out["core"]] == [levels[1][1]]
        # Unknown level: no ladder alternative at all.
        assert ac._variety_alternatives({}, cat, {}, {}, {}, date(2026, 12, 17), {})["core"] == []

    def test_render(self, fixed_bench):
        st = _variety_state(4)
        ctx = ac.build_athlete_context(st, TODAY, catalog=CAT, with_proposals=False, include_next_week=False)
        text = ac.render_text(ctx)
        assert "## Varietà (2026-11-30 → 2026-12-17; «usato troppo» = ≥ 3 volte e in ≥ 40% delle sedute" in text
        assert "  Usati troppo (ruotare): pallof_press (core, 4/4 sedute), copenhagen_plank (core, 3/4 sedute)" in text
        assert "  core (4 sedute): più usati pallof_press 4× TROPPO, copenhagen_plank 3× TROPPO | alternative " in text
        assert "weighted_pullup 4× (ancorato)" in text and "bench_press 4× (stesso movimento)" in text
        assert "limit_bouldering 4× (formato chiave)" in text

    def test_same_movement_ids_read_from_the_catalog(self, tmp_path, monkeypatch):
        f = tmp_path / "s.json"
        f.write_text(json.dumps({"modules": [
            {"block_id": "a", "notes": "Press: the same movement every time so the load can progress.",
             "selection": {"primary": {"exercise_id": "x_press", "fallback_exercise_ids": ["y_press"]}}},
            {"block_id": "b", "notes": "Rotating accessory.", "selection": {"primary": {"exercise_id": "z"}}},
        ]}))
        ac.same_movement_ids.cache_clear()
        monkeypatch.setattr(ac, "_SAME_MOVEMENT_GLOBS", (str(tmp_path / "*.json"),))
        try:
            assert ac.same_movement_ids() == frozenset({"x_press", "y_press"})
        finally:
            ac.same_movement_ids.cache_clear()

    def test_real_catalog_same_movement_ids_exist(self):
        ids = ac.same_movement_ids()
        catalog = ac.load_exercise_catalog()
        assert ids and ids <= set(catalog)


class TestSameKind:
    def _state(self):
        by_date = {
            # Last legs session: goblet_squat (legs) + copenhagen_plank (core).
            "2026-12-10": [_done("lunch", "custom_cs_legs", [
                {"exercise_id": "goblet_squat", "completed": True, "completed_sets": 3},
                {"exercise_id": "copenhagen_plank", "completed": True, "completed_sets": 3},
                {"exercise_id": "bench_press", "completed": True, "completed_sets": 3}],
                is_custom=True, name="Work — gambe")],
            # A later core-only session: another kind.
            "2026-12-12": [_done("lunch", "custom_cs_core", [
                {"exercise_id": "pallof_press", "completed": True, "completed_sets": 3},
                {"exercise_id": "copenhagen_plank", "completed": True, "completed_sets": 3}],
                is_custom=True, name="Core")],
            # An older legs session.
            "2026-12-03": [_done("lunch", "custom_cs_legs_old", [
                {"exercise_id": "split_squat", "completed": True, "completed_sets": 3},
                {"exercise_id": "dead_bug", "completed": True, "completed_sets": 3}],
                is_custom=True, name="Work — gambe (vecchia)")],
        }
        return {"week_plans": _plans(by_date)}

    def test_last_session_of_the_same_kind(self, fixed_bench):
        sk = ac.same_kind_repeats(self._state(), ["split_squat", "copenhagen_plank", "dead_bug", "bench_press"],
                                  "2026-12-17", catalog=CAT)
        # The legs session also held a press: its focus is push + legs, it
        # shares «legs» with the draft.
        assert (sk["date"], sk["session_id"], sk["focus"], sk["draft_focus"]) == (
            "2026-12-10", "custom_cs_legs", ["push", "legs"], ["push", "legs"])
        # copenhagen_plank was in the last legs session; dead_bug only in an
        # older one; bench_press is a fixed lift.
        assert sk["repeats"] == ["copenhagen_plank"]

    def test_core_only_draft_compares_with_core_sessions(self):
        sk = ac.same_kind_repeats(self._state(), ["pallof_press", "dead_bug"], "2026-12-17", catalog=CAT)
        assert sk["session_id"] == "custom_cs_core" and sk["repeats"] == ["pallof_press"]

    def test_no_focus_or_no_session(self):
        assert ac.same_kind_repeats(self._state(), ["general_pulse_raise"], "2026-12-17", catalog=CAT) is None
        assert ac.same_kind_repeats({}, ["goblet_squat"], "2026-12-17", catalog=CAT) is None

    def test_simulate_alerts(self, fixed_bench):
        path = Path(__file__).resolve().parents[2] / "scripts" / "athlete_context.py"
        spec = importlib.util.spec_from_file_location("athlete_context_cli_a338", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        st = self._state()
        st["week_plans"].setdefault("2026-12-14", _plans({"2026-12-17": []})["2026-12-14"])
        real = ac.load_exercise_catalog()
        if not {"split_squat", "copenhagen_plank", "goblet_squat"} <= set(real):
            pytest.skip("catalog ids changed")
        draft = {"name": "Gambe", "exercises": [{"exercise_id": "split_squat", "sets": 3, "reps": 8},
                                                {"exercise_id": "copenhagen_plank", "sets": 3, "work_seconds": 20}]}
        sim = mod.simulate(st, draft, "2026-12-17", "evening", today="2026-12-17")
        sk = sim["same_kind"]
        assert sk["session_id"] == "custom_cs_legs" and "copenhagen_plank" in sk["repeats"]
        msg = next(w for w in sim["warnings"] if w.startswith("stesso accessorio dell'ultima seduta dello stesso tipo"))
        assert "2026-12-10 lunch «Work — gambe»" in msg and "copenhagen_plank" in msg and "alert, non blocco" in msg


# ---------------------------------------------------------------------------
# D291-14 — technique / try-hard targets, ceiling without evidence
# ---------------------------------------------------------------------------

def _tech_state():
    by_date = {
        # Measured target (custom row: session_note frozen when played).
        "2026-12-08": [_done("evening", "custom_cs_t1", [
            {"exercise_id": "glued_feet_board", "completed": True, "completed_sets": 3,
             "target_result": {"done": 4, "of": 6}},
            {"exercise_id": "silent_feet_drill", "completed": True, "completed_sets": 1, "prescribed_sets": 1}],
            is_custom=True, name="Tecnica 1",
            exercises=[{"exercise_id": "glued_feet_board", "sets": 3, "session_note": "TARGET: 70% senza piede staccato"},
                       {"exercise_id": "silent_feet_drill", "sets": 1}])],
        # Target pinned by hand on a planned instance, never measured.
        "2026-12-15": [_done("evening", "limit_boulder_gym", [
            {"exercise_id": "no_readjust_drill", "completed": True, "completed_sets": 1, "prescribed_sets": 1}],
            resolved={"resolved_session": {"exercise_instances": [
                {"exercise_id": "no_readjust_drill", "overrides": {"notes": {"value": "≤1 aggiustamento", "was": None}}}]}})],
        # A past custom never played: its target is not lost.
        "2026-12-13": [{"slot": "evening", "session_id": "custom_cs_bf", "status": "planned", "is_custom": True,
                        "name": "Boulder Forest"}],
        # Next planned rows.
        "2026-12-19": [{"slot": "evening", "session_id": "limit_boulder_gym", "status": "planned",
                        "resolved": {"resolved_session": {"exercise_instances": [{"exercise_id": "no_readjust_drill"}]}}}],
        "2026-12-21": [{"slot": "evening", "session_id": "custom_cs_next", "status": "planned", "is_custom": True,
                        "name": "Tecnica 2"}],
    }
    return {
        "week_plans": _plans(by_date),
        "custom_sessions": [
            {"id": "cs_bf", "name": "Boulder Forest", "exercises": [
                {"exercise_id": "tech_barn_door_2000", "sets": 6, "notes": "TARGET: porta fermata 4 su 6"},
                {"exercise_id": "glued_feet_board", "sets": 3}]},
            {"id": "cs_next", "name": "Tecnica 2", "exercises": [
                {"exercise_id": "glued_feet_board", "sets": 3, "notes": "TARGET: 75% senza piede staccato"}]},
        ],
    }


class TestTechniqueTargets:
    def test_last_target_result_next(self):
        t = ac.technique_targets(_tech_state(), TODAY, catalog=CAT)
        by = {r["exercise_id"]: r for r in t["drills"]}
        assert list(by) == ["no_readjust_drill", "tech_barn_door_2000", "glued_feet_board"]  # newest first
        g = by["glued_feet_board"]
        assert (g["date"], g["target"], g["done"], g["of"], g["measured"], g["session_done"]) == (
            "2026-12-08", "TARGET: 70% senza piede staccato", 4, 6, True, True)
        assert g["next"] == {"date": "2026-12-21", "slot": "evening", "session_id": "custom_cs_next",
                             "name": "Tecnica 2", "session": "Tecnica 2",
                             "target": "TARGET: 75% senza piede staccato"}
        n = by["no_readjust_drill"]
        assert (n["target"], n["measured"], n["session_done"]) == ("≤1 aggiustamento", False, True)
        assert n["next"]["date"] == "2026-12-19" and n["next"]["target"] is None
        b = by["tech_barn_door_2000"]
        assert (b["date"], b["session_done"], b["measured"], b["next"]) == ("2026-12-13", False, False, None)
        assert t["untargeted"] == {"silent_feet_drill": 1}

    def test_warning_and_render(self):
        ctx = ac.build_athlete_context(_tech_state(), TODAY, catalog=CAT, with_proposals=False, include_next_week=False)
        w = next(x for x in ctx["warnings"] if x["code"] == "TARGET_NOT_MEASURED")
        assert w["exercise_ids"] == ["no_readjust_drill"] and "no_readjust_drill 12-15" in w["message"]
        text = ac.render_text(ctx)
        assert "## Tecnica e try-hard: ultimo target → risultato → prossimo (28 gg)" in text
        assert ("  glued_feet_board: 12-08 custom «Tecnica 1» «TARGET: 70% senza piede staccato» → 4/6 → prossimo "
                "12-21 custom «Tecnica 2» «TARGET: 75% senza piede staccato»") in text
        assert ("  no_readjust_drill: 12-15 limit_boulder_gym «≤1 aggiustamento» → NON MISURATO → prossimo 12-19 "
                "limit_boulder_gym (target da scrivere)") in text
        assert "→ sessione non fatta → prossimo: nessuno in piano (14 gg)" in text
        assert "  Drill fatti senza target: silent_feet_drill 1×" in text


class TestCeilingNoEvidence:
    @staticmethod
    def _hist(*exposures):
        return {"exercises": [{"exercise_id": "weighted_pullup", "exposures": list(exposures)}]}

    @staticmethod
    def _x(d, load, **kw):
        return {"date": d, "load_kg": load, **kw}

    ANCH = {"exercises": {"weighted_pullup": {"clamped": "cap", "external": 31.5}}}

    def test_at_ceiling_for_weeks_without_a_measure(self):
        out = ac._ceiling_no_evidence(date(2026, 12, 17), self.ANCH, self._hist(
            self._x("2026-11-12", 28.0), self._x("2026-11-26", 31.5), self._x("2026-12-03", 33.0),
            self._x("2026-12-10", 31.5)))
        assert [(o["code"], o["exercise_id"], o["since"], o["days"], o["exposures"]) for o in out] == [
            ("AT_CEILING_NO_EVIDENCE", "weighted_pullup", "2026-11-26", 21, 3)]
        assert "chiedi le ripetizioni dell'ultima serie o proponi il test" in out[0]["message"]

    def test_no_warning_cases(self):
        today = date(2026, 12, 17)
        # Under 14 days at that load.
        assert ac._ceiling_no_evidence(today, self.ANCH, self._hist(
            self._x("2026-11-26", 28.0), self._x("2026-12-08", 31.5))) == []
        # A measure was logged on the run.
        assert ac._ceiling_no_evidence(today, self.ANCH, self._hist(
            self._x("2026-11-26", 31.5), self._x("2026-12-10", 31.5, last_set_reps=4))) == []
        # Valid evidence, a deload, or not at the cap.
        for a in ({"clamped": "cap", "external": 31.5, "evidence": {"one_rm": 130}},
                  {"clamped": "cap", "external": 31.5, "deload": {"from_total": 110}},
                  {"clamped": None, "external": 31.5}):
            assert ac._ceiling_no_evidence(today, {"exercises": {"weighted_pullup": a}}, self._hist(
                self._x("2026-11-20", 31.5), self._x("2026-12-10", 31.5))) == []

    def test_hang_reads_the_margin(self):
        anch = {"exercises": {"max_hang_7s": {"clamped": "cap", "external": 30.0}}}
        hist = {"exercises": [{"exercise_id": "max_hang_7s", "exposures": [
            {"date": "2026-11-20", "load_kg": 30.0}, {"date": "2026-12-10", "load_kg": 30.0}]}]}
        out = ac._ceiling_no_evidence(date(2026, 12, 17), anch, hist)
        assert out and "il margine dell'hang" in out[0]["message"]
        hist["exercises"][0]["exposures"][1]["hang_margin"] = "3-5"
        assert ac._ceiling_no_evidence(date(2026, 12, 17), anch, hist) == []

    def test_warning_reaches_the_context(self, monkeypatch):
        monkeypatch.setattr(ac, "_ceiling_no_evidence", lambda td, a, h: [
            {"code": "AT_CEILING_NO_EVIDENCE", "exercise_id": "weighted_pullup", "since": "2026-11-26", "days": 21,
             "message": "weighted_pullup al tetto da 21 gg"}])
        ctx = ac.build_athlete_context({}, TODAY, catalog=CAT, with_proposals=False, include_next_week=False)
        assert any(w["code"] == "AT_CEILING_NO_EVIDENCE" for w in ctx["warnings"])
        assert "[AT_CEILING_NO_EVIDENCE] weighted_pullup al tetto da 21 gg" in ac.render_text(ctx)

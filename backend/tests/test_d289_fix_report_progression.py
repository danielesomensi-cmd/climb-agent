"""D289-fix (review of B421) — the Progression card of the weekly report.

F2: the two values of a kg row come from ONE pair of fields. It read
``last_external or last_total`` on each side: a bodyweight side (external
0 kg, falsy) fell through to the TOTAL field while the other side kept the
external one — «Weighted Pull-up +72 → +2.5 kg −96.5%».

F3: a grade row carries ``grade_scale`` (french | font) so the app renders a
lead grade in French lower case, not as a Font boulder grade / V-grade.
"""

from __future__ import annotations

from backend.engine.report_engine import _build_progression

WEEK = "2026-12-07"


def _row(**entry):
    entry.setdefault("updated_at", "2026-12-09")
    rows = _build_progression({"entries": [entry]}, WEEK, None)
    assert len(rows) == 1, rows
    return rows[0]


def _kg(r):
    return (r["previous_load"], r["current_load"], r["change_pct"], r["direction"], r["load_kind"])


class TestOnePairOfFields:
    def test_bodyweight_to_added_load(self):
        r = _row(exercise_id="weighted_pullup",
                 last_external_load_kg=0.0, last_total_load_kg=72.0,
                 next_external_load_kg=2.5, next_total_load_kg=74.5)
        # +0 → +2.5 kg added: up, and no percentage from zero.
        assert _kg(r) == (0.0, 2.5, None, "up", "added")

    def test_added_load_to_bodyweight(self):
        r = _row(exercise_id="weighted_pullup",
                 last_external_load_kg=2.5, last_total_load_kg=74.5,
                 next_external_load_kg=0.0, next_total_load_kg=72.0)
        # Was «+2.5 → +72 kg total +2780%».
        assert _kg(r) == (2.5, 0.0, -100.0, "down", "added")

    def test_bodyweight_both_sides_is_flat(self):
        r = _row(exercise_id="weighted_pullup",
                 last_external_load_kg=0.0, last_total_load_kg=72.0,
                 next_external_load_kg=0.0, next_total_load_kg=72.0)
        assert _kg(r) == (0.0, 0.0, None, "same", "added")

    def test_total_pair_when_an_external_side_is_missing(self):
        r = _row(exercise_id="weighted_pullup",
                 last_external_load_kg=None, last_total_load_kg=100.0,
                 next_external_load_kg=2.5, next_total_load_kg=102.5)
        assert _kg(r) == (100.0, 102.5, 2.5, "up", "total")

    def test_external_pair_unchanged_for_an_implement(self):
        r = _row(exercise_id="back_squat", last_external_load_kg=30.0, next_external_load_kg=32.0)
        assert _kg(r) == (30.0, 32.0, 6.7, "up", "load")


class TestGradeScale:
    def test_lead_anchor_is_french(self):
        # route_intervals: grade_ref lead_pe_anchor.
        r = _row(exercise_id="route_intervals", last_used_grade="6C+", next_target_grade="7A")
        assert (r["unit"], r["grade_scale"]) == ("grade", "french")

    def test_boulder_family_is_font(self):
        r = _row(exercise_id="limit_bouldering", last_used_grade="7A", next_target_grade="7A+")
        assert (r["unit"], r["grade_scale"]) == ("grade", "font")

    def test_kg_rows_carry_no_grade_scale(self):
        r = _row(exercise_id="back_squat", last_external_load_kg=30.0, next_external_load_kg=32.0)
        assert "grade_scale" not in r

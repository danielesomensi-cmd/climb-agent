"""B426 (D291-05) — an engine row at the STORED ladder level after a long gap.

Production, 2026-12-14: ``bw_progression.push_horizontal`` = ring push-up (L2,
3x8, set by hand on 2026-11-04), ``last_session_date`` 2026-08-03. From
2026-12-02 the gap is above the 120-day window, so R11 makes the effective
level the push-up (L1). The push lunch's ``push_bodyweight`` block asks for
rings: the ladder stage offered only the push-up and the incline push-up,
both base-phase exercises, so in performance neither passed and the resolver
kept its pick, the ring push-up, at the catalog dose 3x8 with no
``bw_ladder`` source. The "easy" of that row fell in ``fixed_dose`` (3x8
against the re-entry dose 3x5): never applied, ``last_session_date`` never
moved — the family was frozen for good.

Fix (``bw_progression.swap_plan``): the stored level is offered LAST, dosed
like a custom row at that level (``reentry_at_stored_level``: bottom of its
band). The R11 level still wins wherever the block can take it.
"""

from __future__ import annotations

import copy

from backend.engine import bw_progression as bp
from backend.engine.progression_v1 import apply_feedback
from backend.tests import b413_lunch_golden_cases as lg
from backend.tests.test_b413_lunch_core_ladder import _resolve

PUSH = "upper_push_arms_lunch"
#: A performance day of the test profile's macrocycle (``apply_feedback`` reads
#: the phase from the state: its 2026-12-14 is a deload, where the ladder is frozen).
DAY = "2026-11-17"
GAP = "2026-07-01"     # 139 days before DAY: above the 120-day window (R11)
NO_GAP = "2026-10-01"  # 47 days
STORED = {"level_idx": 2, "sets": 3, "target": 8, "source": "user_edit"}  # ring push-up 3x8


def _state(day: str, last: str) -> dict:
    levels = dict(copy.deepcopy(lg.DANIELE_LEVELS), push_horizontal=dict(STORED))
    st = lg.daniele_state(day, levels)
    st["bw_progression"]["push_horizontal"]["last_session_date"] = last
    return st


def _row(r: dict) -> dict:
    insts = r["resolved_session"]["exercise_instances"]
    return next(i for i in insts if i["source"]["block_id"] == "push_bodyweight")


def _log(day: str, item: dict) -> dict:
    return {"date": day, "session_id": PUSH, "feedback_contract": 2,
            "actual": {"exercise_feedback_v1": [item]}}


class TestResolver:
    def test_stored_level_gets_the_reentry_dose_when_the_r11_level_cannot_be_placed(self):
        row = _row(_resolve(PUSH, _state(DAY, GAP), "performance"))
        rx = row["prescription"]
        assert row["exercise_id"] == "ring_pushup"
        assert (rx["sets"], rx["reps"], rx["source"]) == (3, 5, "bw_ladder")  # bottom of the band
        ladder = row["suggested"]["bw_ladder"]["ladder"]
        assert ladder["level_idx"] == 2 and ladder["entry_level_idx"] == 2
        assert ladder["reentry"] == {"gap_days": 139, "kept_level": True}
        assert ladder["proposal"] is None

    def test_the_r11_level_still_wins_where_the_block_takes_it(self):
        # Base phase: the push-up passes the block filters → R11, one level down.
        row = _row(_resolve(PUSH, _state(DAY, GAP), "base"))
        assert row["exercise_id"] == "pushup"
        assert row["prescription"]["source"] == "bw_ladder"
        assert "reentry" not in row["suggested"]["bw_ladder"]["ladder"]

    def test_no_gap_is_bit_for_bit(self):
        st = _state(DAY, NO_GAP)  # no re-entry
        row = _row(_resolve(PUSH, st, "performance"))
        assert (row["exercise_id"], row["prescription"]["sets"], row["prescription"]["reps"]) == ("ring_pushup", 3, 8)
        assert "reentry" not in row["suggested"]["bw_ladder"]["ladder"]
        ctx = bp.build_resolve_context(st, DAY, "performance")
        plan = bp.swap_plan(ctx, "ring_pushup")
        assert plan["order"] == [2, 1, 0] and "kept" not in plan

    def test_the_plan_offers_the_stored_level_last(self):
        ctx = bp.build_resolve_context(_state(DAY, GAP), DAY, "performance")
        plan = bp.swap_plan(ctx, "ring_pushup")
        assert plan["order"] == [1, 0, 2]
        assert plan["candidates"] == ["pushup", "incline_pushup", "ring_pushup"]
        assert plan["kept"]["level_idx"] == 2
        assert bp.pin_plan(ctx, "push_horizontal")["order"] == [1, 0]  # ladder_pin rows unchanged


class TestClosedLoop:
    def test_feedback_on_the_reentry_row_moves_the_ladder_again(self):
        st = _state(DAY, GAP)
        row = _row(_resolve(PUSH, st, "performance"))
        out = apply_feedback(_log(DAY, {
            "exercise_id": "ring_pushup", "feedback_label": "easy", "completed": True,
            "completed_sets": 3, "prescribed_sets": row["prescription"]["sets"],
            "prescribed_reps": row["prescription"]["reps"], "bw_ladder": "engine",
        }), st)
        e = out["bw_progression"]["push_horizontal"]
        assert (e["level_idx"], e["sets"], e["target"]) == (2, 3, 7)  # 3x5 + easy (+2)
        assert e["last_session_date"] == DAY
        assert e["source"] == "feedback"

    def test_mark_done_carries_the_reentry_row(self):
        r = _resolve(PUSH, _state(DAY, GAP), "performance")
        items = bp.mark_done_items({"session_id": PUSH, "resolved": r})
        ring = [i for i in items if i["exercise_id"] == "ring_pushup"]
        assert ring and ring[0]["bw_ladder"] == "engine" and ring[0]["prescribed_reps"] == 5

    def test_a_fixed_row_with_another_dose_still_moves_nothing(self):
        # The gate itself is unchanged: the row as production stored it on 14/12 (3x8, no source).
        st = _state(DAY, GAP)
        before = copy.deepcopy(st["bw_progression"]["push_horizontal"])
        out = apply_feedback(_log(DAY, {
            "exercise_id": "ring_pushup", "feedback_label": "easy", "completed": True,
            "completed_sets": 2, "prescribed_sets": 3, "prescribed_reps": 8,
        }), st)
        assert out["bw_progression"]["push_horizontal"] == before

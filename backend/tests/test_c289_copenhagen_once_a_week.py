"""C289 — the Copenhagen in one lunch a week (Daniele, 2026-12-16: «verifichi
come mai mi metti così spesso le Copenhagen dips»; OK the same evening).

Three lunches carried the lateral ladder: arms (his level, every week), HIIT
(one level below, every week), legs (every other week, at his level through the
A/B block). Since 2026-11-21 the legs lunch is on Monday, the day before the
arms one: the dynamic Copenhagen landed two days in a row. Now:

| lunch | before | C289 |
|---|---|---|
| legs (Mon) | Copenhagen / L-sit, week by week | cable woodchop |
| arms (Tue) | lateral ladder | unchanged |
| HIIT (Thu) | lateral ladder, one level below | Pallof press |
"""

from __future__ import annotations

import pytest

from backend.engine import bw_progression as bp
from backend.tests import b413_lunch_golden_cases as lg
from backend.tests.test_b413_lunch_core_ladder import PHASES, _block, _insts, _resolve, _state, _untested

ARMS, HIIT, LEGS, PUSH = lg.LUNCHES
LATERAL = {lv["exercise_id"] for lv in bp.family_doc("lateral")["levels"]} - {"side_plank"}
L_SIT = {lv["exercise_id"] for f in ("compression_floor", "compression_bars") for lv in bp.family_doc(f)["levels"]}
DATES = ("2026-11-10", "2026-11-17", "2026-11-24", "2026-12-01")  # both A/B weeks


def _ids(r: dict) -> list:
    return [i["exercise_id"] for i in _insts(r)]


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize("date", DATES)
def test_only_the_arms_lunch_has_the_copenhagen(phase, date):
    got = {sid: set(_ids(_resolve(sid, _state(date), phase))) for sid in lg.LUNCHES}
    assert [sid for sid in lg.LUNCHES if got[sid] & LATERAL] == [ARMS]
    # The day before the arms lunch (L-sit too): neither of its two families.
    assert not got[LEGS] & L_SIT


def test_what_takes_its_place():
    st = _state(DATES[0])
    legs = _block(_resolve(LEGS, st, "performance"), "core_rotation")
    hiit = _block(_resolve(HIIT, st, "performance"), "core_anti_rotation")
    assert (legs["exercise_id"], legs["prescription"]["sets"], legs["prescription"]["reps"]) == ("cable_woodchop", 3, 8)
    assert (hiit["exercise_id"], hiit["prescription"]["sets"], hiit["prescription"]["reps"]) == ("pallof_press", 3, 8)
    assert legs["alt_sides"] and hiit["alt_sides"]  # both sides, like the Copenhagen


def test_without_a_cable_the_band_then_nothing_to_rotate_against():
    band_only = _state(DATES[0], equipment=[e for e in lg.WORK if e != "cable_machine"])
    assert _block(_resolve(LEGS, band_only, "performance"), "core_rotation")["exercise_id"] == "pallof_press"
    assert _block(_resolve(HIIT, band_only, "performance"), "core_anti_rotation")["exercise_id"] == "pallof_press"
    neither = _state(DATES[0], equipment=[e for e in lg.WORK if e not in ("cable_machine", "resistance_band")])
    assert not [i for i in _insts(_resolve(LEGS, neither, "performance")) if i["source"]["block_id"] == "core_rotation"]
    side = _block(_resolve(HIIT, neither, "performance"), "core_anti_rotation")
    assert side["exercise_id"] == "side_plank" and side["prescription"]["work_seconds"]


def test_untested_athletes_get_the_same_two():
    st = _untested(DATES[0])
    assert _block(_resolve(LEGS, st, "base"), "core_rotation")["exercise_id"] == "cable_woodchop"
    assert _block(_resolve(HIIT, st, "base"), "core_anti_rotation")["exercise_id"] == "pallof_press"


def test_one_set_fewer_in_deload():
    for sid, block in ((LEGS, "core_rotation"), (HIIT, "core_anti_rotation")):
        rx = _block(_resolve(sid, _state("2026-12-01"), "deload"), block)["prescription"]  # the fixture's deload week
        assert rx["sets"] == 2, sid

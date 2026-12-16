"""C288 — L-sit on parallel bars: own exercise, own ladder, weight from 3x30 s.

Daniele's 60 s L-sit is a parallel-bars hold; the engine only had the floor
ladder, where the same athlete is limited by shoulders and flexibility.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from backend.engine import bw_ladders as bl
from backend.engine import bw_progression as bp
from backend.tests import b413_lunch_golden_cases as lg

REPO = Path(__file__).resolve().parents[2]
REF = "2026-12-17"
FAM = "compression_bars"
ARMS, HIIT, LEGS, PUSH = lg.LUNCHES


@pytest.fixture(scope="module")
def catalog():
    doc = json.loads((REPO / lg.golden.EXERCISES).read_text(encoding="utf-8"))
    return {e["id"]: e for e in doc["exercises"]}


def _entry(target, kg=0.0):
    return {"level_idx": 0, "sets": 3, "target": target, "added_kg": kg, "source": "feedback",
            "last_session_date": REF}


def _state(*, bars: bool, level=None):
    levels = deepcopy(lg.DANIELE_LEVELS)
    if level:
        levels[FAM] = level
    st = lg.daniele_state("2026-11-10", levels)
    gym = next(g for g in st["equipment"]["gyms"] if g["gym_id"] == "work")
    gym["equipment"] = [e for e in gym["equipment"] if e != "parallel_bars"] + (["parallel_bars"] if bars else [])
    return st


def _core(sid, st, phase="performance", block="core_anti_extension"):
    insts = lg._resolve(sid, st, phase)["resolved_session"]["exercise_instances"]
    return next(i for i in insts if i["source"]["block_id"] == block)


def test_the_exercise_needs_parallel_bars_and_belongs_to_its_own_ladder(catalog):
    assert catalog["l_sit_bars"]["equipment_required"] == ["parallel_bars"]
    assert bl.family_of("l_sit_bars", REF) == (FAM, 0)
    assert bl.family_of("core_l_sit", REF)[0] == "compression_floor"  # floor history stays on the floor


@pytest.mark.parametrize("held,target", [(20, 10), (40, 20), (60, 30), (90, 30)])
def test_test_hold_seeds_half_of_the_max(held, target):
    rule = bp.family_doc(FAM)["entry_seed"][0]
    assert held >= rule["min"] and rule["level"] == 0
    band = bp.family_doc(FAM)["levels"][0]["band"]
    assert bl._clamp_target(round(held * rule["target_from_test"]["factor"]), band) == target


def test_weight_starts_after_3x30_and_the_hold_restarts_at_20():
    fam = bp.family_doc(FAM)
    n, out = bp.next_state(_entry(30), fam, label="ok", ref_date=REF)
    assert (out["kind"], n["added_kg"], n["target"]) == ("load_up", 2.0, 20)
    assert bp.dose_for(n, fam)["summary"] == "3x20 s, +2 kg"
    for want in (25, 30):
        n, _ = bp.next_state(n, fam, label="ok", ref_date=REF)
        assert (n["target"], n["added_kg"]) == (want, 2.0)
    n, _ = bp.next_state(n, fam, label="ok", ref_date=REF)
    assert (n["target"], n["added_kg"]) == (20, 4.0)
    # Too hard: the weight goes back down, never below bodyweight.
    n, out = bp.next_state(_entry(20, 2.0), fam, label="very_hard", ref_date=REF)
    assert (out["kind"], n["added_kg"]) == ("load_down", 0.0)


@pytest.mark.parametrize("sid", [ARMS, PUSH])
def test_lunch_core_goes_to_the_bars(sid):
    core = _core(sid, _state(bars=True, level=_entry(30)))
    rx = core["prescription"]
    assert (core["exercise_id"], rx["sets"], rx["work_seconds"]) == ("l_sit_bars", 3, 30)
    loaded = _core(sid, _state(bars=True, level=_entry(20, 2.0)))["prescription"]
    assert (loaded["work_seconds"], loaded["load_kg"]) == (20, 2.0)


@pytest.mark.parametrize("sid", [ARMS, PUSH])
def test_a_gym_without_bars_keeps_the_floor_ladder(sid):
    core = _core(sid, _state(bars=False, level=_entry(30)))
    assert (core["exercise_id"], core["prescription"]["work_seconds"]) == ("core_l_sit", 10)


def test_legs_lunch_has_no_l_sit():
    """C289: the legs lunch can be the day before the arms one, which carries
    the L-sit already (C288 had put the bars in its weekly alternation)."""
    for day in ("2026-11-10", "2026-11-17"):
        st = _state(bars=True, level=_entry(30))
        st["context"].update({"target_date": day, "date": day})
        assert _core(LEGS, st, block="core_rotation")["exercise_id"] == "cable_woodchop"

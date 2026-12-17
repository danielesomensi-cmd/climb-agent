"""A339 (D291-11) — the engine's core A/B block rotates on three exercises.

Before A339 the two core blocks (``core_standard.core_main``,
``core_short.main``) alternated two exercises per phase with ``(week_idx +
occurrence_idx) % 2``: a session planned every other week (week_idx 0, 2, 4)
got the SAME core exercise for the whole phase (prod: ``limit_boulder_gym``
front lever on 13/11, 24/11, 08/12). They now declare ``ab_cycle: 3``: the
first three exercises of the pool, one per bodyweight-ladder family, and the
choice ``(week_idx + occurrence_idx) % 3`` (0, 2, 4 → 0, 2, 1). Every other
``ab`` block keeps its pair bit for bit; untested athletes are untouched (A290
golden). Synthetic data only.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date, timedelta

import pytest

from backend.engine import phase_anchor as pa
from backend.engine.bw_ladders import heavy_pull_exercise_ids
from backend.tests.test_a290_phase_anchor import (
    CATALOG,
    _pick,
    _plan,
    _resolve,
    _rot,
    _rotation_blocks,
    _tested,
)

CORE_BLOCKS = {("core_standard.json", "core_main"), ("core_short.json", "main")}


def _long_sp(test_date: str = "2026-09-10"):
    """A tested athlete whose strength & power phase lasts 6 weeks (2026-09-21 → 11-01)."""
    st = _tested(test_date=test_date)
    for p in st["macrocycle"]["phases"]:
        if p["phase_id"] == "strength_power":
            p["duration_weeks"] = 6
    return st


def _ctx(week_idx: int, sessions=(), target=date(2026, 10, 5)):
    return pa.RotationContext(
        target_date=target, phase_id="strength_power", phase_start=date(2026, 9, 21), week_idx=week_idx,
        finger_ratio=1.5, pulling_ratio=1.6, week_sessions=list(sessions),
    )


# ---------------------------------------------------------------------------
# catalog contract
# ---------------------------------------------------------------------------

def test_only_the_two_core_blocks_declare_a_cycle_of_three():
    declared = {(name, b.get("block_id")): b for name, b in _rotation_blocks() if "ab_cycle" in b}
    assert set(declared) == CORE_BLOCKS
    for b in declared.values():
        assert b["rotation"] == "ab" and b["ab_cycle"] == 3 == pa.AB_CYCLE_MAX
        assert "ab_cycle" not in json.dumps(b.get("selection") or {})


@pytest.mark.parametrize("raw, expected", [
    (None, 2), (2, 2), (3, 3), ("3", 3), (5, 3), (1, 2), (0, 2), ("x", 2), (True, 2), ([3], 2),
])
def test_ab_cycle_value(raw, expected):
    cfg = {"rotation": "ab"} if raw is None else {"rotation": "ab", "ab_cycle": raw}
    assert pa.ab_cycle(cfg) == expected


# ---------------------------------------------------------------------------
# plan + selection (unit)
# ---------------------------------------------------------------------------

def test_plan_cycles_on_three_and_pairs_stay_pairs():
    core = {"rotation": "ab", "ab_cycle": 3}
    pair = {"rotation": "ab"}
    for w in range(7):
        ctx = _ctx(w)
        p3 = pa.plan_block(ctx, core, session_id="limit_boulder_gym", block_id="core_main")
        p2 = pa.plan_block(ctx, pair, session_id="limit_boulder_gym", block_id="supplementary_pulling")
        assert (p3["choice"], p3["cycle"], p3["family_dedup"]) == (w % 3, 3, True)
        assert p3["trace"]["ab_slot"] == "ABC"[w % 3] and p3["trace"]["ab_cycle"] == 3
        assert (p2["choice"], p2["cycle"], p2["family_dedup"]) == (w % 2, 2, False)
        assert p2["trace"]["ab_slot"] == "AB"[w % 2] and "ab_cycle" not in p2["trace"]
    # Every other week (0, 2, 4): the three slots; the pair stays on one.
    assert {pa.plan_block(_ctx(w), core, session_id="s", block_id="b")["choice"] for w in (0, 2, 4)} == {0, 1, 2}
    assert {pa.plan_block(_ctx(w), pair, session_id="s", block_id="b")["choice"] for w in (0, 2, 4)} == {0}


def test_occurrence_in_the_week_moves_the_slot():
    sessions = [("2026-10-05", 0, "strength_long"), ("2026-10-08", 0, "strength_long")]
    mon = pa.plan_block(_ctx(2, sessions, date(2026, 10, 5)), {"rotation": "ab", "ab_cycle": 3},
                        session_id="strength_long", block_id="core_main")
    thu = pa.plan_block(_ctx(2, sessions, date(2026, 10, 8)), {"rotation": "ab", "ab_cycle": 3},
                        session_id="strength_long", block_id="core_main")
    assert (mon["choice"], thu["choice"]) == (2, 0)


def test_ladder_family_key_follows_the_ladders_and_their_aliases():
    k = pa.ladder_family_key
    assert k("hanging_leg_raise") == k("toes_to_bar") == k("knees_to_elbows") == "family:compression_hang"
    assert k("side_plank") == k("copenhagen_plank") == "family:lateral"
    assert k("front_lever_one_leg") == k("front_lever_straddle")
    assert k("suitcase_carry") == "id:suitcase_carry"  # no family: its own group


def _pool(ids):
    return [{"id": i} for i in ids]


POOL_IDS = ["side_plank", "copenhagen_plank", "copenhagen_dynamic", "toes_to_bar", "knees_to_elbows",
            "hanging_leg_raise", "front_lever_one_leg", "front_lever_straddle", "v_up", "suitcase_carry"]


def _raw_order(seed):
    return sorted(POOL_IDS, key=lambda i: pa._md5(f"{i}|{seed}"))


def test_family_dedup_keeps_one_level_per_family():
    # A seed whose md5 order puts two levels of one family in the first three.
    seed = next(f"s{n}" for n in range(500)
                if len({pa.ladder_family_key(i) for i in _raw_order(f"s{n}")[:3]}) < 3)
    raw = _raw_order(seed)
    plan = {"mode": pa.ROTATION_AB, "seed": seed, "choice": 0, "cycle": 3, "family_dedup": True}
    groups = []
    for choice in range(3):
        sel, info = pa.select_from_pool(_pool(POOL_IDS), {**plan, "choice": choice}, get_id=lambda e: e["id"])
        groups.append(info["ab_group"])
        assert sel["id"] == info["ab_group"][choice]
        assert "ab_pair" not in info
    group = groups[0]
    assert groups == [group] * 3  # same group whatever the slot
    assert len(group) == 3 and len({pa.ladder_family_key(i) for i in group}) == 3
    assert group != raw[:3] and group[0] == raw[0]
    # The first of each family in md5 order — never a later level of a family already in.
    expected, seen = [], set()
    for i in raw:
        if pa.ladder_family_key(i) not in seen:
            seen.add(pa.ladder_family_key(i))
            expected.append(i)
    assert group == expected[:3]
    # A pair plan (A290) is untouched: the raw first two, families and all.
    sel, info = pa.select_from_pool(_pool(POOL_IDS), {"mode": pa.ROTATION_AB, "seed": seed, "choice": 1},
                                    get_id=lambda e: e["id"])
    assert info["ab_pair"] == info["ab_group"] == raw[:2] and sel["id"] == raw[1]


def test_short_pool_and_session_local_swap():
    plan = {"mode": pa.ROTATION_AB, "seed": "x", "choice": 2, "cycle": 3, "family_dedup": True}
    # Two families only: the group has two, the choice wraps (2 % 2 = 0).
    sel, info = pa.select_from_pool(_pool(["side_plank", "copenhagen_plank", "toes_to_bar"]), plan,
                                    get_id=lambda e: e["id"])
    assert len(info["ab_group"]) == 2 and sel["id"] == info["ab_group"][0]
    # The pick already in the session → another of the group.
    full = pa.select_from_pool(_pool(POOL_IDS), plan, get_id=lambda e: e["id"])[1]["ab_group"]
    sel3, info3 = pa.select_from_pool(_pool(POOL_IDS), plan, get_id=lambda e: e["id"], session_local_ids={full[2]})
    assert info3.get("local_swap") and sel3["id"] in full and sel3["id"] != full[2]


# ---------------------------------------------------------------------------
# end to end (resolver)
# ---------------------------------------------------------------------------

BIWEEKLY = ("2026-09-22", "2026-10-06", "2026-10-20")  # weeks 0, 2, 4 of strength & power


def _biweekly_core_picks(st):
    out = []
    for d in BIWEEKLY:
        r = _resolve(st, "limit_boulder_gym", d, "gym", "g_board", phase="strength_power",
                     week_plan=_plan([(d, "limit_boulder_gym", "gym", "g_board")]))
        out.append((_rot(r, "core_standard.core_main"), _pick(r, "core_standard.core_main")))
    return out


def test_a_session_every_other_week_reaches_the_three_core_exercises():
    rows = _biweekly_core_picks(_long_sp())
    assert [rot["week_idx"] for rot, _ in rows] == [0, 2, 4]
    assert [rot["ab_slot"] for rot, _ in rows] == ["A", "C", "B"]
    assert len({tuple(rot["ab_group"]) for rot, _ in rows}) == 1
    picks = [p for _, p in rows]
    assert len(set(picks)) == 3, picks
    group = rows[0][0]["ab_group"]
    assert len({pa.ladder_family_key(i) for i in group}) == 3


def test_the_pre_a339_pair_kept_a_biweekly_session_on_one_exercise(monkeypatch):
    """The defect, reproduced with the cycle forced back to 2."""
    monkeypatch.setattr(pa, "ab_cycle", lambda cfg: pa.AB_CYCLE_DEFAULT)
    rows = _biweekly_core_picks(_long_sp())
    assert [rot["ab_slot"] for rot, _ in rows] == ["A", "A", "A"]
    assert len({p for _, p in rows}) == 1


def test_no_front_lever_the_day_before_limit_on_any_slot():
    st = _long_sp()
    thursdays = ("2026-10-01", "2026-10-08", "2026-10-15")  # weeks 1, 2, 3 → slots B, C, A
    pre, free = [], []
    for thu in thursdays:
        fri = (date.fromisoformat(thu) + timedelta(days=1)).isoformat()
        with_limit = _plan([(thu, "strength_long", "home", None), (fri, "limit_boulder_gym", "gym", "g_board")])
        alone = _plan([(thu, "strength_long", "home", None)])
        r = _resolve(st, "strength_long", thu, phase="strength_power", week_plan=with_limit)
        rot = _rot(r, "core_standard.core_main")
        assert rot["pre_limit_source"] == "plan"
        pre.append((rot["ab_slot"], _pick(r, "core_standard.core_main")))
        r2 = _resolve(st, "strength_long", thu, phase="strength_power", week_plan=alone)
        free.append(_pick(r2, "core_standard.core_main"))
    assert sorted(s for s, _ in pre) == ["A", "B", "C"]
    heavy = heavy_pull_exercise_ids()
    assert not {p for _, p in pre} & heavy, pre
    # Not vacuous: without the limit day one of the three slots is a front lever.
    assert {p for p in free} & heavy, free


def test_deterministic_and_untested_athletes_untouched():
    st = _long_sp()
    d = "2026-10-06"
    wp = _plan([(d, "limit_boulder_gym", "gym", "g_board")])
    a = _resolve(st, "limit_boulder_gym", d, "gym", "g_board", phase="strength_power", week_plan=wp)
    b = _resolve(deepcopy(st), "limit_boulder_gym", d, "gym", "g_board", phase="strength_power", week_plan=wp)
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    # No tested baseline → no rotation context → the core block is a free P0 pick.
    st_u = _long_sp()
    st_u["tests"] = {"max_strength": [], "pulling_strength": []}
    assert pa.build_rotation_context(st_u, date(2026, 10, 6), "strength_power") is None
    r = _resolve(st_u, "limit_boulder_gym", d, "gym", "g_board", phase="strength_power", week_plan=wp)
    assert "rotation" not in (next(bl for bl in r["resolved_session"]["blocks"]
                                   if bl["block_uid"] == "core_standard.core_main").get("p0_trace") or {})


def test_done_sessions_keep_their_core_exercise():
    """Past sessions are immutable: re-resolving the week never touches a done one."""
    from backend.api.routers.week import _auto_resolve

    st = _long_sp()
    frozen = {"resolved_session": {"exercise_instances": [
        {"exercise_id": "front_lever_straddle", "block_uid": "core_standard.core_main",
         "prescription": {"sets": 4}}]}}
    wp = {"start_date": "2026-10-05", "weeks": [{"days": [
        {"date": "2026-10-06", "sessions": [{"session_id": "limit_boulder_gym", "location": "gym",
                                             "gym_id": "g_board", "status": "done",
                                             "resolved": deepcopy(frozen), "feedback": {"difficulty": "ok"}}]},
        {"date": "2026-10-09", "sessions": [{"session_id": "strength_long", "location": "home", "gym_id": None,
                                             "status": "planned"}]},
    ]}]}
    before = deepcopy(wp["weeks"][0]["days"][0])
    _auto_resolve(wp, st, phase="strength_power")
    assert wp["weeks"][0]["days"][0] == before
    planned = wp["weeks"][0]["days"][1]["sessions"][0]
    assert (planned.get("resolved") or {}).get("resolved_session")

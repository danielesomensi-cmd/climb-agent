"""B422 (D289 U3) — one weekly load: Today / This Week say what the report says.

In production on 2026-12-12 /today read «6/11 sessions · Load 294 / 535» while
/reports/weekly read «Total Load 191» for the same week. The progress bar summed
the done load in the browser as ``session_load_score ?? estimated_load_score``
off the slot (where the prescribed score never lives), with its own outdoor and
free-session sources; the report used ``effective_session_load`` (B312).

Now ``report_engine.week_done_load`` is the one definition: the report's
``_build_load`` reads it, and ``GET /api/week`` serves it as ``load_done``
(computed at read on the served plan, never stored).
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path

import pytest

from backend.api import deps
from backend.api.plan_revision import strip_derived
from backend.engine.outdoor_log import compute_outdoor_load_score
from backend.engine.report_engine import _build_load, generate_weekly_report, week_done_load
from backend.tests.test_week_rollover_B216 import (  # noqa: F401 (fixture)
    _prev_monday,
    _seed_rollover_state,
    _this_monday,
    client,
    isolate_state,
)

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "b422_done_load_week.json").read_text(encoding="utf-8")
)

ROUTES_HARD = [
    {"name": "r1", "grade": "7a", "style": "onsight", "attempts": [{"result": "sent"}]},
    {"name": "r2", "grade": "7a+", "style": "redpoint", "attempts": [{"result": "fell"}, {"result": "sent"}]},
]
ROUTES_EASY = [
    {"name": "r3", "grade": "6b", "style": "repeat", "attempts": [{"result": "sent"}]},
]


def _outdoor(d: str, routes: list, spot: str = "Crag") -> dict:
    return {"date": d, "spot_name": spot, "discipline": "lead", "duration_minutes": 180, "routes": deepcopy(routes)}


def _free(d: str, load, finished: bool = True) -> dict:
    return {
        "session_id": f"fs_{d}_{load}", "date": d, "surface": "boulder_wall",
        "load_score": load if finished else None,
        "finished_at": f"{d}T20:00:00" if finished else None,
    }


# ---------------------------------------------------------------------------
# 1. The one definition
# ---------------------------------------------------------------------------


def test_plan_part_of_the_shared_fixture():
    """The fixture the frontend mirror is pinned to (b422-week-load.test.ts)."""
    out = week_done_load(FIXTURE["week_plan"], [], [], FIXTURE["week_start"])
    assert out["sessions"] == FIXTURE["expected"]["sessions"]
    assert out["other_activities"] == FIXTURE["expected"]["other_activities"]
    assert out["outdoor"] == 0 and out["free_sessions"] == 0
    assert out["total"] == FIXTURE["expected"]["sessions"] + FIXTURE["expected"]["other_activities"]


def test_outdoor_and_free_sessions_of_the_week_only():
    ws = FIXTURE["week_start"]
    outdoor = [
        _outdoor("2026-12-12", ROUTES_HARD),            # in the week
        _outdoor("2026-12-06", ROUTES_EASY),            # the Sunday before
        _outdoor("2026-12-14", ROUTES_EASY),            # next Monday
    ]
    free = [
        _free("2026-12-09", 12.5),                       # finished, in the week
        _free("2026-12-10", 30, finished=False),         # still running
        _free("2026-12-14", 40),                         # next week
    ]
    out = week_done_load(FIXTURE["week_plan"], outdoor, free, ws)
    assert out["outdoor"] == compute_outdoor_load_score(outdoor[0])
    assert out["free_sessions"] == 12.5
    assert out["total"] == (
        out["sessions"] + out["other_activities"] + out["outdoor"] + out["free_sessions"]
    )


def test_no_plan_still_counts_outdoor_and_free():
    out = week_done_load(None, [_outdoor("2026-12-08", ROUTES_EASY)], [_free("2026-12-08", 7)], "2026-12-07")
    assert out["sessions"] == 0 and out["other_activities"] == 0
    assert out["total"] == compute_outdoor_load_score(_outdoor("2026-12-08", ROUTES_EASY)) + 7


def test_report_load_section_reads_the_one_definition():
    """`_build_load` = `week_done_load` (no second summation left in the report)."""
    ws = FIXTURE["week_start"]
    outdoor = [_outdoor("2026-12-12", ROUTES_HARD)]
    free = [_free("2026-12-09", 12.5)]
    done = week_done_load(FIXTURE["week_plan"], outdoor, free, ws)
    load = _build_load(FIXTURE["week_plan"], [], outdoor, free, ws)
    assert load["actual_total"] == done["total"]
    assert load["outdoor_load"] == done["outdoor"]
    assert load["free_session_load"] == done["free_sessions"]


def test_week_done_load_is_pure():
    plan = deepcopy(FIXTURE["week_plan"])
    before = deepcopy(plan)
    week_done_load(plan, [], [], FIXTURE["week_start"])
    assert plan == before


# ---------------------------------------------------------------------------
# 2. GET /api/week serves it, and it equals the weekly report
# ---------------------------------------------------------------------------


@pytest.fixture
def tmp_logs(tmp_path, monkeypatch):
    from backend.engine import storage

    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    return tmp_path


def _week_plan(start: str) -> dict:
    """The fixture's sessions moved onto this week, plus a done catalog session
    never resolved in storage (GET resolves it, B375 persists it)."""
    d0 = date.fromisoformat(start)
    src_days = FIXTURE["week_plan"]["weeks"][0]["days"]
    days = []
    for i, src in enumerate(src_days):
        day = deepcopy(src)
        day["date"] = (d0 + timedelta(days=i)).isoformat()
        day["weekday"] = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][i]
        for s in day.get("sessions") or []:
            s.pop("_case", None)
        days.append(day)
    days[6]["sessions"].append({
        "session_id": "prehab_maintenance", "slot": "evening", "location": "home",
        "status": "done", "estimated_load_score": 25,
    })
    return {
        "start_date": start, "plan_revision": 3,
        "weekly_load_summary": {"planned_load": 535},
        "weeks": [{"phase": "base", "days": days}],
    }


def _seed_week(tmp_logs) -> str:
    from backend.engine import storage

    this_mon = _this_monday()
    _seed_rollover_state(
        legacy_start=this_mon, week_plans={this_mon: _week_plan(this_mon)}, mc_start=_prev_monday(),
    )
    state = deps.load_state(None)
    d0 = date.fromisoformat(this_mon)
    state["free_sessions"] = [
        _free((d0 + timedelta(days=2)).isoformat(), 12.5),
        _free((d0 + timedelta(days=3)).isoformat(), 30, finished=False),
        _free((d0 - timedelta(days=1)).isoformat(), 40),
    ]
    deps.save_state(state, None)
    for entry in (
        _outdoor((d0 + timedelta(days=5)).isoformat(), ROUTES_HARD),
        _outdoor((d0 - timedelta(days=2)).isoformat(), ROUTES_EASY),  # guard look-back, not this week
    ):
        storage.append_outdoor_log_line(None, entry)
    return this_mon


def test_get_week_load_done_equals_the_weekly_report(tmp_logs):
    this_mon = _seed_week(tmp_logs)
    r = client.get("/api/week/0")
    assert r.status_code == 200, r.text
    body = r.json()
    load_done = body["load_done"]

    report = generate_weekly_report(deps.load_state(None), None, this_mon)
    assert load_done["total"] == report["load"]["actual_total"]
    assert load_done["outdoor"] == report["load"]["outdoor_load"]
    assert load_done["free_sessions"] == report["load"]["free_session_load"] == 12.5

    # The never-resolved done session counts its prescribed score — the one GET
    # resolved and persisted — not the planner's estimate.
    served = body["week_plan"]["weeks"][0]["days"][6]["sessions"][-1]
    prescribed = served["resolved"]["session_load_score"]
    assert prescribed and prescribed != 25
    assert load_done["sessions"] == FIXTURE["expected"]["sessions"] + prescribed
    assert load_done["other_activities"] == FIXTURE["expected"]["other_activities"]


def test_load_done_carries_the_served_plan_revision(tmp_logs):
    _seed_week(tmp_logs)
    body = client.get("/api/week/0").json()
    assert body["load_done"]["plan_revision"] == body["week_plan"]["plan_revision"]


def test_load_done_is_never_stored(tmp_logs):
    this_mon = _seed_week(tmp_logs)
    assert client.get("/api/week/0").status_code == 200
    state = deps.load_state(None)
    assert "load_done" not in state
    assert "load_done" not in state["week_plans"][this_mon]
    assert "load_done" not in (state.get("current_week_plan") or {})


def test_unreadable_outdoor_log_omits_load_done(tmp_logs, monkeypatch):
    """The client then sums the load itself; the week is served as always."""
    from backend.engine import storage

    _seed_week(tmp_logs)

    def boom(*a, **k):
        raise RuntimeError("supabase down")

    monkeypatch.setattr(storage, "read_outdoor_logs", boom)
    r = client.get("/api/week/0")
    assert r.status_code == 200, r.text
    assert "load_done" not in r.json()
    assert r.json()["week_plan"]


def test_past_sessions_untouched_by_load_done(tmp_logs):
    """Reading the load changes no stored session (B375 may only add `resolved`)."""
    this_mon = _seed_week(tmp_logs)
    before = deepcopy(deps.load_state(None)["week_plans"][this_mon])
    client.get("/api/week/0")
    after = deps.load_state(None)["week_plans"][this_mon]
    for bd, ad in zip(before["weeks"][0]["days"], after["weeks"][0]["days"]):
        for bs, as_ in zip(bd["sessions"], ad["sessions"]):
            if bs.get("status") not in ("done", "skipped"):
                continue
            b = {k: v for k, v in bs.items() if k != "resolved"}
            a = {k: v for k, v in as_.items() if k != "resolved"}
            assert a == b
            if bs.get("resolved") is not None:
                assert as_["resolved"] == bs["resolved"]


def test_a_client_plan_never_carries_load_done_back():
    plan = {"start_date": "2026-12-07", "weeks": [], "load_done": {"total": 1}}
    assert "load_done" not in strip_derived(plan, None)

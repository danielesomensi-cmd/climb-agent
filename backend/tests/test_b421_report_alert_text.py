"""B421 (D289-1) — the text the athlete reads in the weekly report and in the alerts.

Seen in production on 2026-12-12:

- /reports/weekly «Day by Day» listed raw ids («custom cs 7be1cd8c»,
  «regeneration easy»): ``_build_days`` now sends ``name`` per session (the
  week card's title) and a skip stub reports what was skipped;
- the finger-gap alert named the other session by its id
  («within 1 day(s) of custom_cs_51b1b0cf on 2026-12-12»);
- alerts and key-session messages spoke in ISO dates and «1 day(s)»;
- the Progression card showed ids and numbers without a unit.

Only the MESSAGE strings change: codes, dates, ids and every structured field
keep their machine form (asserted below too).
"""
from __future__ import annotations

import copy
import re
from datetime import date, timedelta

import pytest

from backend.engine import alert_text as at
from backend.engine import guards_v1
from backend.engine import key_sessions_v1 as ks
from backend.engine.planner_v2 import _SESSION_META
from backend.engine.replanner_v1 import apply_events
from backend.engine.report_engine import _build_days, _build_progression, generate_weekly_report

ISO_DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
MON = "2026-10-05"


def _d(i: int, start: str = MON) -> str:
    return (date.fromisoformat(start) + timedelta(days=i)).isoformat()


def _assert_readable(msg: str) -> None:
    assert not ISO_DAY.search(msg), msg
    assert "day(s)" not in msg, msg
    assert "custom_cs_" not in msg and "custom cs" not in msg.lower(), msg


# ---------------------------------------------------------------------------
# Wording helpers
# ---------------------------------------------------------------------------

class TestAlertText:
    def test_short_day_matches_the_app(self):
        assert at.short_day("2026-12-13") == "Sun 13 Dec"
        assert at.short_day("2026-10-05") == "Mon 5 Oct"
        assert at.short_day(date(2026, 1, 1)) == "Thu 1 Jan"
        assert at.short_day("2026-12-13T18:00") == "Sun 13 Dec"
        assert at.short_day("not a date") == "not a date"
        assert at.short_day(None) == ""

    def test_spans_and_distances(self):
        assert at.day_span("2026-12-12", "2026-12-13") == "Sat 12 Dec – Sun 13 Dec"
        assert at.day_span("2026-12-12", "2026-12-12") == "Sat 12 Dec"
        assert (at.days_text(1), at.days_text(2)) == ("a day", "2 days")
        assert at.relative_days(1, "after") == "the day after"
        assert at.relative_days(-2, "before") == "2 days before"
        assert at.relative_days(0, "after") == "the same day as"

    def test_session_labels_never_show_a_custom_id(self):
        assert at.session_label({"session_id": "custom_cs_51b1b0cf", "name": "Casa — trave"}) == "Casa — trave"
        assert at.session_label({"session_id": "custom_cs_51b1b0cf"}) == "Custom session"
        assert at.session_label({"session_id": "limit_boulder_gym"}) == "Limit boulder gym"
        assert at.session_label({}) == "Session"
        assert at.ref_text("2026-10-11 test_max_hang_7s") == "Test max hang 7s on Sun 11 Oct"


# ---------------------------------------------------------------------------
# Guard alerts
# ---------------------------------------------------------------------------

def _sess(sid: str, slot: str = "evening", **kw) -> dict:
    m = _SESSION_META[sid]
    s = {"slot": slot, "session_id": sid, "location": "gym", "gym_id": "g1", "phase_id": "strength_power",
         "intensity": m["intensity"], "tags": {"hard": m["hard"], "finger": m["finger"]},
         "constraints_applied": []}
    if m.get("test"):
        s["tags"]["test"] = True
    s.update(kw)
    return s


def _custom(sid: str, name: str, slot: str = "evening", *, finger: bool = True, ex: str = "max_hang_7s") -> dict:
    return {"slot": slot, "session_id": sid, "custom_session_id": sid[7:], "is_custom": True,
            "name": name, "location": "home", "status": "planned", "intensity": "max",
            "tags": {"hard": True, "finger": finger}, "constraints_applied": ["custom_add"],
            "exercises": [{"exercise_id": ex, "sets": 5, "work_seconds": 7}]}


def _plan(days: dict, *, start: str = MON, hard_cap: int = 3) -> dict:
    d0 = date.fromisoformat(start)
    out = [{"date": (d0 + timedelta(i)).isoformat(), "sessions": copy.deepcopy(days.get(i, []))}
           for i in range(7)]
    return {"start_date": start, "plan_revision": 1,
            "profile_snapshot": {"phase_id": "strength_power", "hard_cap_per_week": hard_cap,
                                 "recovery_multiplier": 1.0},
            "weeks": [{"week_index": 1, "days": out}], "adaptations": []}


def _crag(day: dict, status: str = "planned") -> dict:
    day.update({"outdoor_spot_name": "Berdorf", "outdoor_spot_id": "spot_0_berdorf",
                "outdoor_discipline": "lead", "outdoor_session_status": status})
    return day


TRAVE = "custom_cs_51b1b0cf"
LIMIT_C = "custom_cs_7be1cd8c"


class TestGuardMessages:
    def test_finger_gap_names_the_other_session(self):
        """D289 U2: «…within 1 day(s) of custom_cs_51b1b0cf on 2026-12-12»."""
        plan = _plan({0: [_custom(TRAVE, "Casa — trave + addominali")],
                      1: [_custom(LIMIT_C, "Limit casa")]})
        alerts = guards_v1.evaluate(plan)
        [w] = [a for a in alerts if a["code"] == "finger_gap"]
        assert w["message"] == ("Limit casa on Tue 6 Oct loads the fingers the day after "
                                "Casa — trave + addominali on Mon 5 Oct: the finger gap asks for 48 h between them.")
        # Structured fields keep the machine form.
        assert (w["date"], w["session_id"], w["name"], w["gap_days"]) == (_d(1), LIMIT_C, "Limit casa", 1)
        assert w["with"] == [{"date": _d(0), "slot": "evening", "session_id": TRAVE}]
        [b2b] = [a for a in alerts if a["code"] == "hard_back_to_back"]
        assert b2b["message"] == ("Limit casa on Tue 6 Oct is a hard session the day after "
                                  "Casa — trave + addominali on Mon 5 Oct: back-to-back hard days.")

    def test_finger_gap_two_days_and_crag_side(self):
        plan = _plan({0: [_sess("strength_long")], 2: [_sess("limit_boulder_gym")]})
        plan["profile_snapshot"]["recovery_multiplier"] = 1.5
        [w] = [a for a in guards_v1.evaluate(plan) if a["code"] == "finger_gap"]
        assert "loads the fingers 2 days after Strength long on Mon 5 Oct" in w["message"]
        assert w["gap_days"] == 2
        plan = _plan({2: [_sess("limit_boulder_gym")]})
        _crag(plan["weeks"][0]["days"][3])
        msgs = [w["message"] for w in guards_v1.evaluate(plan) if w["code"] == "finger_gap"]
        assert msgs == ["Limit boulder gym on Wed 7 Oct loads the fingers the day before the outdoor day at "
                        "Berdorf on Thu 8 Oct (planned): the finger gap asks for 48 h between them."]

    @pytest.mark.parametrize("build", [
        # finger gap, hard cap, back-to-back between named customs
        lambda: (_plan({0: [_custom(TRAVE, "Trave")], 1: [_custom(LIMIT_C, "Limit")],
                        2: [_custom("custom_cs_a", "A", finger=False)],
                        3: [_custom("custom_cs_b", "B", finger=False)]}, hard_cap=2), None, None),
        # finger test 72 h, HIIT next to a (custom) max day
        lambda: (_plan({1: [_custom(TRAVE, "Trave")], 3: [_sess("treadmill_hiit_4x4")],
                        4: [_sess("test_max_hang_7s", slot="morning")]}), None, None),
        # heavy pulling
        lambda: (_plan({0: [_sess("strength_long")], 2: [_sess("pulling_strength_gym")],
                        5: [_sess("strength_long", slot="morning")]}), None, None),
        # post outdoor + hard the day before a crag day
        lambda: (_crag_week(), None, None),
        # a crag block (previous week's weekend) → rest day / no hard / fingers 72 h
        lambda: (_plan({0: [_sess("limit_boulder_gym")], 1: [_sess("power_endurance_gym")],
                        2: [_custom(TRAVE, "Trave", slot="lunch")]}), _prev_crag_weekend(), None),
        # light finger work too close + pre-trip
        lambda: (_plan({2: [_sess("finger_aerobic_base", slot="morning"),
                            _sess("finger_aerobic_base", slot="lunch")],
                        4: [_sess("power_endurance_gym")]}), None,
                 {"trips": [{"start_date": _d(6), "end_date": _d(9), "name": "Kalymnos"}]}),
    ])
    def test_no_iso_date_no_id_no_day_s(self, build):
        plan, prev, state = build()
        alerts = guards_v1.evaluate(plan, prev, None, state, include_week=True)
        assert alerts
        for w in alerts:
            _assert_readable(w["message"])
            assert ISO_DAY.fullmatch(w["date"])  # structured date unchanged

    def test_week_alert_says_the_monday(self):
        plan = _plan({i: [_sess("limit_boulder_gym")] for i in range(6)}, hard_cap=7)
        [w] = guards_v1.evaluate_week(plan)
        assert w["message"].startswith("The week of Mon 5 Oct has 1 true rest day (fewer than 2)")


def _crag_week() -> dict:
    plan = _plan({1: [_sess("limit_boulder_gym")], 3: [_sess("power_endurance_gym")]})
    days = plan["weeks"][0]["days"]
    days[0].update({"outdoor_spot_name": "Berdorf", "outdoor_session_status": "done", "outdoor_load_score": 80})
    _crag(days[4])
    return plan


def _prev_crag_weekend() -> list:
    p = _plan({}, start="2026-09-28")
    for i in (5, 6):
        _crag(p["weeks"][0]["days"][i])
    return p["weeks"][0]["days"]


# ---------------------------------------------------------------------------
# Key-session conflicts, hints, composer warnings
# ---------------------------------------------------------------------------

def _ks_state():
    from backend.tests.test_a294_key_sessions import _state

    return _state()


class TestKeySessionMessages:
    def test_insertion_conflicts_are_readable(self):
        from backend.tests.test_a294_key_sessions import _sess as _ks_sess

        st = _ks_state()
        st["week_plans"]["2026-10-05"]["weeks"][0]["days"][6]["sessions"] = [
            _ks_sess("evening", "test_max_hang_7s", tags={"hard": True, "finger": True, "test": True})]
        hangs = {"id": "cs_hang", "name": "Hangs", "exercises": [
            {"exercise_id": "max_hang_7s", "sets": 5, "work_seconds": 7, "load_mode": "anchored"}]}
        res = ks.check_insertion(st, "2026-10-05", plan=st["week_plans"]["2026-10-05"],
                                 events=[{"event_type": "add_custom_session", "custom_session_id": "cs_hang",
                                          "target_date": "2026-10-10", "slot": "lunch", "location": "home"}],
                                 custom_sessions=[hangs])
        by_code = {c["code"]: c for c in res["key_conflicts"]}
        pre = by_code["pre_test_fatigue"]
        assert pre["message"] == "Hard work on Sat 10 Oct within 72 h of a max test (Test max hang 7s on Sun 11 Oct)."
        assert pre["tests"] == ["2026-10-11 test_max_hang_7s"]  # structured: unchanged
        fg = by_code["finger_gap"]
        assert fg["message"].startswith("Finger-hard session on Sat 10 Oct within a day of another finger-hard day (")
        assert all(ISO_DAY.match(x) for x in fg["with"])
        for c in res["key_conflicts"]:
            _assert_readable(c["message"])
        for w in res["added_guard_warnings"]:
            _assert_readable(w["message"])

    def test_clash_with_a_named_custom_uses_its_name(self):
        from backend.tests.test_a294_key_sessions import _week

        st = _ks_state()
        st["week_plans"]["2026-10-05"] = _week("2026-10-05", {"2026-10-05": [
            {"slot": "evening", "session_id": "custom_cs_lim", "is_custom": True, "name": "Limit casa",
             "status": "done", "tags": {"hard": True, "finger": True},
             "exercises": [{"exercise_id": "limit_bouldering", "sets": 4}]}]})
        res = ks.check_insertion(st, "2026-10-06", plan=st["week_plans"]["2026-10-05"],
                                 events=[{"event_type": "add_custom_session", "custom_session_id": "cs_hang",
                                          "target_date": "2026-10-06", "slot": "evening", "location": "home"}],
                                 custom_sessions=[{"id": "cs_hang", "name": "Hangs", "exercises": [
                                     {"exercise_id": "max_hang_7s", "sets": 5, "work_seconds": 7}]}])
        [fg] = [c for c in res["key_conflicts"] if c["code"] == "finger_gap"]
        assert "(Limit casa on Mon 5 Oct)" in fg["message"]
        assert "2026-10-05 custom_cs_lim" in fg["with"]  # structured: unchanged

    def test_status_conflicts_hints_and_composer(self):
        st = _ks_state()
        s = ks.compute_key_status(st, "2026-10-05")
        for c in s["conflicts"]:
            _assert_readable(c["message"])
        for r in s["requirements"]:
            if r.get("hint"):
                _assert_readable(r["hint"])
        g = ks.composer_guard(st, "2026-10-08")  # the day before strength_long
        assert g["warnings"]
        for w in g["warnings"]:
            _assert_readable(w["message"])
        near = next(w for w in g["warnings"] if w["code"] == "near_finger_key")
        assert "Strength long on Fri 9 Oct" in near["message"] and near["date"] == "2026-10-09"

    def test_conflict_finger_gap_plural(self):
        """«within 2 days» with a 1.5 recovery multiplier — not «2 day(s)»."""
        from backend.tests.test_a294_key_sessions import _sess as _ks_sess, _week

        st = _ks_state()
        plan = _week("2026-10-05", {"2026-10-05": [_ks_sess("evening", "limit_boulder_gym")],
                                    "2026-10-07": [_ks_sess("evening", "strength_long")]})
        plan["profile_snapshot"]["recovery_multiplier"] = 1.5
        st["week_plans"]["2026-10-05"] = plan
        s = ks.compute_key_status(st, "2026-10-05")
        fg = [c for c in s["conflicts"] if c["code"] == "finger_gap"]
        assert fg and all("within 2 days of the key session on" in c["message"] for c in fg)


# ---------------------------------------------------------------------------
# Weekly report: Day by Day
# ---------------------------------------------------------------------------

WEEK = "2026-12-07"


def _rplan(days: dict) -> dict:
    return {"weeks": [{"days": [{"date": d, "sessions": ss} for d, ss in days.items()]}]}


def _stub(**extra) -> dict:
    s = {"slot": "lunch", "session_id": "regeneration_easy", "status": "skipped",
         "explain": ["deterministic refill", "fill_kind=recovery"]}
    s.update(extra)
    return s


def _day_sessions(days, iso):
    return next(d for d in days if d["date"] == iso)["sessions"]


class TestReportDays:
    def test_saturday_of_2026_12_12(self):
        """The production Saturday: a done custom + a skipped Technique Focus.
        Before B421: «custom cs 51b1b0cf» + «regeneration easy»."""
        plan = _rplan({"2026-12-12": [
            {"slot": "morning", "session_id": TRAVE, "is_custom": True, "name": "Casa — trave + addominali",
             "status": "done", "tags": {"hard": True, "finger": True}},
            {"slot": "evening", "session_id": "technique_focus_gym", "tags": {"hard": False, "finger": False}},
        ]})
        plan = apply_events(plan, [{"event_type": "mark_skipped", "date": "2026-12-12", "slot": "evening"}])
        sat = _day_sessions(_build_days(plan, [], [], WEEK), "2026-12-12")
        assert [(s["session_id"], s["name"], s["status"]) for s in sat] == [
            (TRAVE, "Casa — trave + addominali", "done"),
            ("technique_focus_gym", "Technique Focus (Gym — Drills + Intentional Climbing)", "skipped"),
        ]
        for s in sat:
            assert "regeneration" not in s["name"].lower() and "custom cs" not in s["name"].lower()

    def test_names_follow_the_week_card(self):
        plan = _rplan({"2026-12-08": [
            {"slot": "evening", "session_id": "limit_boulder_gym",
             "resolved": {"session": {"session_name": "Limit (resolved)"}}},
            {"slot": "lunch", "session_id": "strength_long"},
            {"slot": "morning", "session_id": "custom_cs_x", "is_custom": True},
            {"slot": "morning", "session_id": "made_up_id"},
        ]})
        names = [s["name"] for s in _day_sessions(_build_days(plan, [], [], WEEK, None, {"custom_cs_x": "Mine"}),
                                                    "2026-12-08")]
        assert names == ["Limit (resolved)", "Strength Day (Long Session) – Finger Max Strength Focus",
                         "Mine", "Made up id"]

    def test_skip_stubs(self):
        plan = _rplan({
            # A294 stub: id only — a custom named through state.custom_sessions
            "2026-12-08": [_stub(skipped_session_id="custom_cs_7be1cd8c")],
            # B367 stub: the original travels with it
            "2026-12-09": [_stub(skipped_session_id="custom_cs_q",
                                 skipped_original={"session_id": "custom_cs_q", "name": "Quick hangs"})],
            # legacy stub: the completion log names it
            "2026-12-10": [_stub()],
            # legacy stub nobody recorded
            "2026-12-11": [_stub()],
            # a slot skipped in place (no stub)
            "2026-12-13": [{"slot": "evening", "session_id": "strength_long", "status": "skipped"}],
        })
        scl = [{"date": "2026-12-10", "status": "skipped", "session_id": "technique_focus_gym"}]
        days = _build_days(plan, [], [], WEEK, scl, {"custom_cs_7be1cd8c": "Casa — limit"})
        got = {d["date"]: [(s["session_id"], s["name"]) for s in d["sessions"]] for d in days if d["sessions"]}
        assert got == {
            "2026-12-08": [("custom_cs_7be1cd8c", "Casa — limit")],
            "2026-12-09": [("custom_cs_q", "Quick hangs")],
            "2026-12-10": [("technique_focus_gym", "Technique Focus (Gym — Drills + Intentional Climbing)")],
            "2026-12-11": [("regeneration_easy", "Skipped session")],
            "2026-12-13": [("strength_long", "Strength Day (Long Session) – Finger Max Strength Focus")],
        }

    def test_weekly_report_wires_log_and_custom_names(self, tmp_path, monkeypatch):
        from backend.engine import storage

        monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
        state = {
            "current_week_plan": _rplan({"2026-12-08": [_stub(skipped_session_id="custom_cs_7be1cd8c")],
                                         "2026-12-10": [_stub()]}),
            "week_plans": {}, "feedback_log": [], "working_loads": {"entries": []},
            "custom_sessions": [{"id": "cs_7be1cd8c", "name": "Casa — limit"}],
            "session_completion_log": [{"date": "2026-12-10", "status": "skipped",
                                        "session_id": "technique_focus_gym"}],
        }
        report = generate_weekly_report(state, None, WEEK)
        names = [s["name"] for d in report["days"] for s in d["sessions"]]
        assert names == ["Casa — limit", "Technique Focus (Gym — Drills + Intentional Climbing)"]
        # B389's adherence list is unchanged and agrees with the timeline.
        assert [x["session_id"] for x in report["adherence"]["skipped_sessions"]] == [
            "custom_cs_7be1cd8c", "technique_focus_gym"]


# ---------------------------------------------------------------------------
# Weekly report: Progression
# ---------------------------------------------------------------------------

class TestReportProgression:
    def _rows(self, *entries):
        return {r["exercise_id"]: r for r in _build_progression({"entries": list(entries)}, WEEK, None)}

    def test_names_and_units(self):
        rows = self._rows(
            {"exercise_id": "back_squat", "last_external_load_kg": 30.0, "next_external_load_kg": 32.0,
             "updated_at": "2026-12-08"},
            {"exercise_id": "max_hang_7s", "last_external_load_kg": 18.0, "next_external_load_kg": 16.0,
             "updated_at": "2026-12-09"},
            {"exercise_id": "weighted_pullup", "last_total_load_kg": 100.0, "next_total_load_kg": 102.5,
             "updated_at": "2026-12-09"},
            {"exercise_id": "dumbbell_bench_press", "last_external_load_kg": 16.0, "next_external_load_kg": 17.0,
             "updated_at": "2026-12-10"},
            {"exercise_id": "limit_bouldering", "last_used_grade": "7A", "next_target_grade": "7A+",
             "updated_at": "2026-12-10"},
            {"exercise_id": "not_in_catalog", "last_external_load_kg": 5.0, "next_external_load_kg": 6.0,
             "updated_at": "2026-12-11"},
        )
        pick = lambda r: (r["exercise_name"], r["unit"], r["load_kind"], r["load_unit"])  # noqa: E731
        assert pick(rows["back_squat"]) == ("Back Squat", "kg", "load", "total")
        assert pick(rows["max_hang_7s"]) == ("Max Hang (7s)", "kg", "added", None)
        assert pick(rows["weighted_pullup"]) == ("Weighted Pull-up", "kg", "total", None)
        assert pick(rows["dumbbell_bench_press"]) == ("Dumbbell Bench Press", "kg", "load", "per_dumbbell")
        assert pick(rows["limit_bouldering"]) == ("Limit Bouldering (Deadpoint/Latching Focus)", "grade", None, None)
        assert pick(rows["not_in_catalog"]) == ("Not in catalog", "kg", "added", None)
        # The numbers and the direction are what they were.
        sq = rows["back_squat"]
        assert (sq["previous_load"], sq["current_load"], sq["change_pct"], sq["direction"]) == (30.0, 32.0, 6.7, "up")
        mh = rows["max_hang_7s"]
        assert (mh["change_pct"], mh["direction"]) == (-11.1, "down")

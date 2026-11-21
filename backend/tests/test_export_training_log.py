"""Regression guard for scripts/export_training_log.py (health-vault export).

The exporter feeds an HRV/sleep correlation analysis, so its honesty rules are
load-bearing: a faked start time or an invented RPE would poison the join. These
tests pin exactly those rules.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "export_training_log", REPO_ROOT / "scripts" / "export_training_log.py"
)
etl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(etl)


BASE_STATE = {
    "session_completion_log": [
        # real timer (guided, new started_at) → timer_reale
        {"date": "2026-08-05", "session_id": "finger_strength_home", "status": "done",
         "started_at": "2026-08-05T17:02:00+00:00", "finished_at": "2026-08-05T17:46:00+00:00",
         "completed_at": "2026-08-05T17:46:00+00:00", "difficulty": "hard", "exercise_count": 5,
         "session_duration_seconds": 2640},
        # no real start → ora_inizio reconstructed but flagged tap_stimato
        {"date": "2026-08-01", "session_id": "route_endurance_gym", "status": "done",
         "completed_at": "2026-08-01T20:10:00+00:00", "difficulty": "ok",
         "session_duration_seconds": 4200},
        # skipped → no load, no rpe
        {"date": "2026-07-30", "session_id": "limit_boulder_gym", "status": "skipped",
         "completed_at": "2026-07-30T21:00:00+00:00"},
    ],
    "week_plans": {
        "2026-08-03": {"start_date": "2026-08-03", "weeks": [{"days": [
            {"date": "2026-08-05", "sessions": [
                {"session_id": "finger_strength_home", "session_load_actual": 34, "session_load_score": 40}]},
            {"date": "2026-08-01", "sessions": [
                {"session_id": "route_endurance_gym", "session_load_score": 48}]},
        ]}]},
    },
    "outdoor_log": [
        {"date": "2026-08-05", "spot_name": "Berdorf", "discipline": "sport", "duration_minutes": 120,
         "started_at": "2026-08-05T18:00:00+00:00", "finished_at": "2026-08-05T20:00:00+00:00",
         "load_score": 58, "notes": "progetto 7b", "routes": [{"grade": "6c"}, {"grade": "7b"}]},
    ],
}


def _by(rows, date, sid_substr):
    for r in rows:
        if r["data"] == date and sid_substr in r["descrizione"].lower():
            return r
    raise AssertionError(f"row {date}/{sid_substr} not found in {rows}")


def test_real_timer_row_is_timer_reale_with_actual_load():
    rows = etl.build_rows(BASE_STATE)
    r = _by(rows, "2026-08-05", "finger")
    assert r["orari_fonte"] == "timer_reale"
    assert r["ora_inizio"] == "19:02"  # 17:02 UTC → CEST
    assert r["ora_fine"] == "19:46"
    assert r["load"] == 34 and r["load_fonte"] == "actual"
    assert r["tipo"] == "hangboard" and r["carico_dita"] == "alto"
    assert r["rpe_stimato"] != ""  # estimated, present


def test_no_real_start_leaves_fidelity_flagged():
    rows = etl.build_rows(BASE_STATE)
    r = _by(rows, "2026-08-01", "route endurance")
    # start reconstructed from measured duration off the real finish — flagged.
    assert r["orari_fonte"] == "tap_stimato"
    assert r["ora_fine"] == "22:10"
    assert r["load"] == 48 and r["load_fonte"] == "prescribed"


def test_skipped_session_has_no_load_and_no_rpe():
    rows = etl.build_rows(BASE_STATE)
    r = _by(rows, "2026-07-30", "limit")
    assert r["stato"] == "skipped"
    assert r["load"] == "" and r["rpe_stimato"] == ""


def test_outdoor_is_falesia_with_grade_load():
    rows = etl.build_rows(BASE_STATE)
    r = _by(rows, "2026-08-05", "berdorf")
    assert r["tipo"] == "falesia_outdoor"
    assert r["orari_fonte"] == "timer_reale"
    assert r["load"] == 58 and r["load_fonte"] == "outdoor_grade"
    assert "7b" in r["descrizione"]


def test_rpe_estimate_never_invented_without_any_signal():
    # No load, no difficulty → estimate must stay blank, not a fabricated number.
    assert etl.estimate_rpe(None, None) == ""
    # Load present → estimate produced, clamped into 1..10.
    assert etl.estimate_rpe(85, None) == "10"
    # load 0 blended 50/50 with very_easy (anchor 2) → 1, clamped to floor 1.
    assert etl.estimate_rpe(0, "very_easy") == "1"
    # a mid load with a very_hard label lands high.
    assert etl.estimate_rpe(60, "very_hard") == "8"


def test_since_filter():
    rows = etl.build_rows(BASE_STATE, since="2026-08-02")
    assert all(r["data"] >= "2026-08-02" for r in rows)
    assert rows  # 2026-08-05 rows survive


# ── outdoor times reconstructed from the save timestamp ─────────────────────
# The state's bookkeeping array has no duration; the outdoor_logs table does.
# These pin when that duration is allowed to become a clock time and when not.

OUTDOOR_STATE = {
    "session_completion_log": [],
    "outdoor_log": [
        {"date": "2026-07-19", "spot_name": "Berdorf", "load_score": 40},   # saved same day
        {"date": "2026-08-05", "spot_name": "Berdorf", "load_score": 24},   # saved next day
        {"date": "2026-07-21", "spot_name": "Berdorf", "load_score": 30},   # no detail row
    ],
}
OUTDOOR_DETAIL_ROWS = [
    {"session_date": "2026-07-19", "created_at": "2026-07-19T19:54:09+00:00",
     "entry": {"date": "2026-07-19", "duration_minutes": 493}},
    {"session_date": "2026-08-05", "created_at": "2026-08-06T10:23:14+00:00",
     "entry": {"date": "2026-08-05", "duration_minutes": 120}},
]


def _outdoor_rows(details=None):
    idx = etl.index_outdoor_details(details) if details is not None else None
    return {r["data"]: r for r in etl.build_rows(OUTDOOR_STATE, outdoor_details=idx)}


def test_outdoor_saved_same_day_gets_times_from_the_save():
    r = _outdoor_rows(OUTDOOR_DETAIL_ROWS)["2026-07-19"]
    assert r["orari_fonte"] == "salvataggio_stimato"
    assert r["ora_fine"] == "21:54"            # 19:54 UTC → CEST, the save
    assert r["ora_inizio"] == "13:41"          # save − 493 min


def test_outdoor_saved_the_day_after_stays_blank():
    # The motivating case: 05/08 Berdorf, logged the next morning. A window
    # reconstructed from a 10:23 save would be fiction, and it feeds the
    # night-validity criteria in health-vault.
    r = _outdoor_rows(OUTDOOR_DETAIL_ROWS)["2026-08-05"]
    assert r["orari_fonte"] == "manuale"
    assert r["ora_inizio"] == "" and r["ora_fine"] == ""


def test_outdoor_log_holding_two_sessions_stays_blank():
    # B412: morning + afternoon at the same crag are one row whose duration is
    # the sum and whose created_at is the morning's save — no clock window.
    merged = [dict(OUTDOOR_DETAIL_ROWS[0], entry={
        "date": "2026-07-19", "duration_minutes": 493, "session_keys": ["a", "b"]})]
    r = _outdoor_rows(merged)["2026-07-19"]
    assert r["orari_fonte"] == "manuale"
    assert r["ora_inizio"] == "" and r["ora_fine"] == ""
    # One session (one key) still gets the estimate.
    single = [dict(OUTDOOR_DETAIL_ROWS[0], entry={
        "date": "2026-07-19", "duration_minutes": 493, "session_keys": ["a"]})]
    assert _outdoor_rows(single)["2026-07-19"]["orari_fonte"] == "salvataggio_stimato"


def test_outdoor_without_a_detail_row_stays_blank():
    r = _outdoor_rows(OUTDOOR_DETAIL_ROWS)["2026-07-21"]
    assert r["orari_fonte"] == "manuale"
    assert r["ora_inizio"] == ""


def test_outdoor_details_are_optional_and_change_nothing_when_absent():
    # Backwards compatibility: no --outdoor-logs → the old behaviour, exactly.
    rows = _outdoor_rows(None)
    assert {r["orari_fonte"] for r in rows.values()} == {"manuale"}
    assert all(r["ora_inizio"] == "" and r["ora_fine"] == "" for r in rows.values())


def test_start_falling_on_the_previous_day_is_refused():
    # 09:00 save minus 10h would start at 23:00 the day before, contradicting
    # the row's own date → refuse rather than emit a cross-midnight window.
    detail = [{"session_date": "2026-07-19", "created_at": "2026-07-19T07:00:00+00:00",
               "entry": {"duration_minutes": 600}}]
    r = _outdoor_rows(detail)["2026-07-19"]
    assert r["orari_fonte"] == "manuale"
    assert r["ora_inizio"] == ""


def test_zero_or_missing_duration_is_not_a_zero_length_session():
    for bad in (0, None, "molto"):
        detail = [{"session_date": "2026-07-19", "created_at": "2026-07-19T19:54:09+00:00",
                   "entry": {"duration_minutes": bad}}]
        r = _outdoor_rows(detail)["2026-07-19"]
        assert r["orari_fonte"] == "manuale", bad


def test_duplicate_detail_rows_keep_the_earliest_save():
    detail = [
        {"session_date": "2026-07-19", "created_at": "2026-07-19T20:30:00+00:00",
         "entry": {"duration_minutes": 60}},
        {"session_date": "2026-07-19", "created_at": "2026-07-19T19:54:09+00:00",
         "entry": {"duration_minutes": 493}},
    ]
    idx = etl.index_outdoor_details(detail)
    assert idx["2026-07-19"]["duration_minutes"] == 493


def test_a_real_outdoor_timer_still_wins_over_the_save_estimate():
    state = {"session_completion_log": [], "outdoor_log": [
        {"date": "2026-07-19", "spot_name": "Berdorf", "load_score": 40,
         "started_at": "2026-07-19T09:00:00+00:00",
         "finished_at": "2026-07-19T12:00:00+00:00"},
    ]}
    idx = etl.index_outdoor_details(OUTDOOR_DETAIL_ROWS)
    r = etl.build_rows(state, outdoor_details=idx)[0]
    assert r["orari_fonte"] == "timer_reale"
    assert r["ora_inizio"] == "11:00" and r["ora_fine"] == "14:00"


# ── A272: archivio, RPE onesto, classificazione dal contenuto ───────────────

def test_archived_week_recovers_load_the_hot_state_no_longer_has():
    """A221 moves past weeks to the cold store; without reading it every
    session older than the hot window exported as load_fonte=unavailable.
    On the real 60-day export that was 18 of 41 completed sessions."""
    state = {
        "session_completion_log": [
            {"date": "2026-06-10", "session_id": "route_endurance_gym", "status": "done",
             "completed_at": "2026-06-10T13:23:00+00:00", "difficulty": "ok",
             "session_duration_seconds": 3600},
        ],
        "week_plans": {},  # hot state has already rolled over
    }
    archived = {
        "2026-06-08": {"start_date": "2026-06-08", "weeks": [{"days": [
            {"date": "2026-06-10", "sessions": [
                {"session_id": "route_endurance_gym", "session_load_score": 48}]},
        ]}]}
    }
    without = etl.build_rows(state)[0]
    assert without["load"] == "" and without["load_fonte"] == "unavailable"
    assert without["rpe_stimato"] == ""

    with_archive = etl.build_rows(state, archived=archived)[0]
    assert with_archive["load"] == 48
    assert with_archive["load_fonte"] == "prescribed"
    assert with_archive["rpe_stimato"] != ""


def test_hot_state_wins_over_the_archive_on_overlap():
    state = {
        "session_completion_log": [
            {"date": "2026-06-10", "session_id": "route_endurance_gym", "status": "done",
             "completed_at": "2026-06-10T13:23:00+00:00"},
        ],
        "week_plans": {"2026-06-08": {"start_date": "2026-06-08", "weeks": [{"days": [
            {"date": "2026-06-10", "sessions": [
                {"session_id": "route_endurance_gym", "session_load_score": 70}]}]}]}},
    }
    archived = {"2026-06-08": {"start_date": "2026-06-08", "weeks": [{"days": [
        {"date": "2026-06-10", "sessions": [
            {"session_id": "route_endurance_gym", "session_load_score": 10}]}]}]}}
    assert etl.build_rows(state, archived=archived)[0]["load"] == 70


def test_no_load_means_no_rpe_even_when_a_difficulty_label_exists():
    """The label alone used to produce an RPE. Since 'ok' is the default and
    appeared on 77 real entries out of 77, that emitted a constant 5 that read
    like a per-session measurement."""
    assert etl.estimate_rpe(None, "ok") == ""
    assert etl.estimate_rpe(None, "hard") == ""
    assert etl.estimate_rpe(None, None) == ""


def test_neutral_difficulty_does_not_drag_the_load_estimate():
    """Blending the neutral label flattened real variation toward 5 — a load of
    78 came out as 7 instead of 9, damping the very signal being correlated."""
    assert etl.estimate_rpe(78, "ok") == etl.estimate_rpe(78, None) == "9"
    assert etl.estimate_rpe(78, "easy") == "7"   # an informative label still moves it


def test_custom_session_typed_from_its_exercises_not_from_the_fallback():
    """A custom session is not in the catalog, so its id is a hash and the
    classifier fell through to 'generic indoor climbing': a treadmill evening
    exported as boulder_indoor with a finger load it never had."""
    exercises = {
        "treadmill_incline_walk": {"domain": ["aerobic_capacity"], "role": ["conditioning"],
                                   "time_min": 30, "equipment_required": []},
        "pallof_press": {"domain": ["core"], "role": ["accessory"], "time_min": 8,
                         "equipment_required": []},
        "dynamic_mobility_flow": {"domain": ["mobility"], "role": ["warmup"], "time_min": 5,
                                  "equipment_required": []},
    }
    session = {"id": "cs_x", "name": "Work — cardio montagna + core easy", "exercises": [
        {"exercise_id": "dynamic_mobility_flow"}, {"exercise_id": "treadmill_incline_walk"},
        {"exercise_id": "pallof_press"},
    ]}
    tipo, carico = etl.classify_custom_session(session, exercises)
    assert tipo == "cardio"
    assert carico == ""   # no finger work: say nothing rather than guess "medio"


def test_custom_session_wins_for_the_wall_when_climbing_is_present():
    exercises = {
        "boulder_4x4": {"domain": ["power_endurance"], "role": ["main"], "time_min": 30,
                        "equipment_required": ["gym_boulder"]},
        "bench_press": {"domain": ["strength_general"], "role": ["accessory"], "time_min": 40,
                        "equipment_required": ["weight"]},
    }
    session = {"id": "cs_y", "name": "misto", "exercises": [
        {"exercise_id": "bench_press"}, {"exercise_id": "boulder_4x4"},
    ]}
    tipo, _ = etl.classify_custom_session(session, exercises)
    assert tipo == "boulder_indoor"   # even though the weights hold more minutes


def test_outdoor_double_submit_collapses_but_two_real_sessions_survive():
    twin = {"date": "2026-07-07", "spot_name": "Berdorf", "discipline": "lead",
            "load_score": 20, "completed_at": "2026-07-08T16:35:13+00:00"}
    copy = {**twin, "completed_at": "2026-07-08T16:35:22+00:00"}    # 9s later
    later = {**twin, "completed_at": "2026-07-08T21:10:00+00:00"}   # hours later
    kept, dropped = etl.dedupe_outdoor([twin, copy])
    assert len(kept) == 1 and len(dropped) == 1
    kept2, dropped2 = etl.dedupe_outdoor([twin, later])
    assert len(kept2) == 2 and not dropped2


def test_skipped_session_carries_no_times():
    """completed_at on a skip is when the skip was tapped: three separate days
    skipped in one sitting all exported carrying the same 19:37."""
    state = {"session_completion_log": [
        {"date": "2026-07-24", "session_id": "prehab_maintenance", "status": "skipped",
         "completed_at": "2026-07-26T19:37:00+00:00"},
    ]}
    row = etl.build_rows(state)[0]
    assert row["ora_inizio"] == "" and row["ora_fine"] == ""
    assert row["orari_fonte"] == "manuale"


def test_outdoor_log_rows_keep_the_save_timestamp(tmp_path, monkeypatch):
    """The file backend must expose the same shape the exporter indexes.

    read_outdoor_logs projects to `entry` and drops the save timestamp — the one
    field that turns a typed duration into a clock time. This pins the parity so
    the exporter's --user-id path cannot silently lose outdoor times when it
    runs against the file backend.
    """
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    import importlib
    from backend.engine import storage_file
    importlib.reload(storage_file)

    log_dir = tmp_path / "users" / "u1" / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "outdoor_sessions_2026-07.jsonl").write_text(
        '{"date": "2026-07-19", "duration_minutes": 493, '
        '"completed_at": "2026-07-19T19:54:09+00:00"}\n',
        encoding="utf-8",
    )

    rows = storage_file.read_outdoor_log_rows("u1")
    assert rows and rows[0]["session_date"] == "2026-07-19"
    assert rows[0]["created_at"] == "2026-07-19T19:54:09+00:00"
    assert rows[0]["entry"]["duration_minutes"] == 493

    # …and the exporter turns exactly that shape into times.
    idx = etl.index_outdoor_details(rows)
    state = {"session_completion_log": [], "outdoor_log": [
        {"date": "2026-07-19", "spot_name": "Berdorf", "load_score": 35}]}
    row = etl.build_rows(state, outdoor_details=idx)[0]
    assert row["orari_fonte"] == "salvataggio_stimato"
    assert row["ora_inizio"] == "13:41" and row["ora_fine"] == "21:54"


def test_outdoor_log_rows_without_a_timestamp_yield_no_times():
    """No created_at means no anchor — never fall back to 'now'."""
    rows = [{"session_date": "2026-07-19", "created_at": None,
             "entry": {"duration_minutes": 493}}]
    idx = etl.index_outdoor_details(rows)
    state = {"session_completion_log": [], "outdoor_log": [
        {"date": "2026-07-19", "spot_name": "Berdorf", "load_score": 35}]}
    row = etl.build_rows(state, outdoor_details=idx)[0]
    assert row["orari_fonte"] == "manuale"
    assert row["ora_inizio"] == "" and row["ora_fine"] == ""


# ── A273: RPE dichiarato ─────────────────────────────────────────────────────
def test_declared_rpe_is_emitted_only_when_really_declared():
    """The measured column must stay blank rather than borrow from the estimate."""
    assert etl.declared_rpe({"rpe_declared": 8}) == "8"
    assert etl.declared_rpe({"rpe_declared": 8.4}) == "8"
    assert etl.declared_rpe({}) == ""
    assert etl.declared_rpe({"rpe_declared": None}) == ""
    # difficulty is a bucket the app asks for, not a number the athlete chose
    assert etl.declared_rpe({"difficulty": "very_hard"}) == ""
    # out of scale → refuse, don't clamp into a plausible-looking number
    assert etl.declared_rpe({"rpe_declared": 14}) == ""
    assert etl.declared_rpe({"rpe_declared": -1}) == ""
    # True is an int in Python; it is not an RPE
    assert etl.declared_rpe({"rpe_declared": True}) == ""


def test_declared_rpe_survives_a_load_that_understates_the_session():
    """load 24 + RPE 8 is the case the two columns exist to keep apart."""
    state = {
        "session_completion_log": [{
            "date": "2026-08-07",
            "session_id": "generated_hiit_2026-08-07_lunch",
            "status": "done",
            "completed_at": "2026-08-07T11:12:15+00:00",
            "session_duration_seconds": 2235,
            "difficulty": "hard",
            "rpe_declared": 8,
        }],
        "week_plans": {"2026-08-03": {"weeks": [{"days": [{
            "date": "2026-08-07",
            "sessions": [{
                "session_id": "generated_hiit_2026-08-07_lunch",
                "session_load_score": 24,
            }],
        }]}]}},
    }
    row = etl.build_rows(state)[0]
    assert row["rpe"] == "8"
    assert row["load"] == 24
    assert row["rpe_stimato"] != "8"      # the estimate is free to disagree
    assert row["ora_inizio"] == "12:35" and row["ora_fine"] == "13:12"


def test_skipped_session_declares_no_rpe_even_if_one_is_stored():
    state = {"session_completion_log": [{
        "date": "2026-08-07", "session_id": "x", "status": "skipped",
        "completed_at": "2026-08-07T11:00:00+00:00", "rpe_declared": 8,
    }]}
    assert etl.build_rows(state)[0]["rpe"] == ""


def test_generated_session_is_classified_from_its_own_exercises():
    """add_generated_session payloads live on the slot, not in custom_sessions[].

    Regression: a lunch HIIT (cardio + burpees + squat + abs) exported as
    boulder_indoor / carico_dita=medio, because the id matched no catalog entry
    and the fallback assumes climbing. Same hole hit every body-part-picker
    session.
    """
    state = {
        "session_completion_log": [{
            "date": "2026-08-07", "session_id": "generated_hiit_2026-08-07_lunch",
            "status": "done", "completed_at": "2026-08-07T11:12:15+00:00",
            "session_duration_seconds": 2235, "exercise_count": 5,
        }],
        "week_plans": {"2026-08-03": {"weeks": [{"days": [{
            "date": "2026-08-07",
            "sessions": [{
                "session_id": "generated_hiit_2026-08-07_lunch",
                "is_custom": True,
                "name": "Work — HIIT: cardio, burpees, alzate, squat, addominali",
                "session_load_score": 24,
                "exercises": [
                    {"exercise_id": "treadmill_incline_walk"},
                    {"exercise_id": "jump_rope"},
                    {"exercise_id": "lateral_raise"},
                    {"exercise_id": "goblet_squat"},
                    {"exercise_id": "v_up"},
                ],
            }],
        }]}]}},
    }
    row = etl.build_rows(state)[0]
    assert row["tipo"] == "cardio"
    assert row["carico_dita"] == ""          # no finger work: say nothing
    assert row["descrizione"].startswith("Work — HIIT")   # not the raw id


def test_catalog_session_is_not_hijacked_by_the_generated_branch():
    """Only slots that declare is_custom + exercises take the new path."""
    state = {
        "session_completion_log": [{
            "date": "2026-08-05", "session_id": "finger_strength_home",
            "status": "done", "completed_at": "2026-08-05T17:46:00+00:00",
        }],
        "week_plans": {"2026-08-03": {"weeks": [{"days": [{
            "date": "2026-08-05",
            "sessions": [{"session_id": "finger_strength_home", "session_load_score": 40}],
        }]}]}},
    }
    assert etl.build_rows(state)[0]["tipo"] == "hangboard"


# ── A331: tipo of sessions that are neither climbing nor weights ─────────────
def _tipo_row(sid, status="done"):
    state = {"session_completion_log": [{
        "date": "2026-08-05", "session_id": sid, "status": status,
        "completed_at": "2026-08-05T11:30:00+00:00",
    }]}
    return etl.build_rows(state)[0]


def test_treadmill_hiit_is_cardio_not_bouldering():
    """treadmill_hiit_4x4 matches no cardio keyword and its goal is the
    ambiguous 'conditioning': it fell through to boulder_indoor, with a medium
    finger load a treadmill never gave anyone."""
    row = _tipo_row("treadmill_hiit_4x4")
    assert (row["tipo"], row["carico_dita"]) == ("cardio", "")
    assert _tipo_row("treadmill_zone2_cardio")["tipo"] == "cardio"   # unchanged


def test_flexibility_and_yoga_are_mobilita():
    for sid in ("flexibility_full", "yoga_recovery"):
        row = _tipo_row(sid)
        assert (row["tipo"], row["carico_dita"]) == ("mobilita", ""), sid
    assert _tipo_row("flexibility_full", status="skipped")["tipo"] == "mobilita"


def test_regeneration_follows_the_wall():
    """No wall → mobilita; easy climbing on a wall stays climbing."""
    assert _tipo_row("deload_recovery")["tipo"] == "mobilita"
    assert _tipo_row("regeneration_easy")["tipo"] == "boulder_indoor"
    assert _tipo_row("easy_climbing_deload")["tipo"] == "boulder_indoor"


def test_weights_sessions_named_conditioning_stay_pesi():
    """'conditioning' is not a cardio word: only the treadmill decides."""
    assert _tipo_row("complementary_conditioning")["tipo"] == "pesi"
    assert _tipo_row("heavy_conditioning_gym")["tipo"] == "pesi"


def test_entry_without_session_id_has_a_blank_tipo(capsys):
    row = _tipo_row("")
    assert (row["tipo"], row["carico_dita"]) == ("", "")
    assert "senza session_id" in capsys.readouterr().err


def test_no_catalog_session_falls_back_to_the_climbing_default(capsys):
    """Every session in the catalog has a type of its own: the 'unrecognised →
    boulder_indoor' fallback must stay unused, so a new session cannot slip
    into the climbing bucket unseen."""
    catalog = etl.load_session_catalog()
    assert len(catalog) > 30
    for sid, meta in catalog.items():
        etl.classify_planned_tipo(sid, meta)
    assert "tipo non riconosciuto" not in capsys.readouterr().err

"""A331 — «Recupero (Garmin)» in scripts/athlete_context.py: information + alert only.

Every row here is SYNTHETIC. climb-agent is public and the real data is private
health data: no real value, fixture or log may be committed (the last test
guards the wiring that keeps it out of the API and the LLM prompts).
"""

from __future__ import annotations

import csv
import importlib.util
import inspect
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from backend.engine import athlete_context as ac
from backend.engine import recovery_context as rc
from backend.tests.test_a293_athlete_context import _outdoor, _state

REPO_ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("a331_athlete_context_cli", REPO_ROOT / "scripts" / "athlete_context.py")
cli = importlib.util.module_from_spec(_spec)
sys.modules["a331_athlete_context_cli"] = cli
_spec.loader.exec_module(cli)  # type: ignore[union-attr]

TODAY = date(2026, 10, 4)
COLUMNS = ["date", "sleep_score", "sleep_seconds", "hrv_overnight", "hrv_baseline_low",
           "hrv_baseline_high", "rhr", "readiness_level"]


def _row(day: str, hrv="50", level="HIGH", score="80", seconds="27000", low="42", high="58", rhr="47"):
    return {"date": day, "sleep_score": score, "sleep_seconds": seconds, "hrv_overnight": hrv,
            "hrv_baseline_low": low, "hrv_baseline_high": high, "rhr": rhr, "readiness_level": level}


def _three(hrvs=("50", "50", "50"), levels=("HIGH", "HIGH", "HIGH")):
    return [_row(d, hrv=h, level=lv) for d, h, lv in zip(("2026-10-02", "2026-10-03", "2026-10-04"), hrvs, levels)]


# ── pure builder ─────────────────────────────────────────────────────────────

def test_three_nights_with_band_position_and_no_alert():
    rec = rc.build_recovery(_three(), TODAY)
    assert [n["date"] for n in rec["nights"]] == ["2026-10-02", "2026-10-03", "2026-10-04"]
    last = rec["nights"][-1]
    assert last["hrv_position"] == "in" and last["hrv_zone"] == "intense"
    assert last["sleep_minutes"] == 450 and last["rhr"] == 47 and last["readiness_level"] == "HIGH"
    assert rec["alerts"] == [] and rec["age_days"] == 0


def test_no_rows_or_stale_last_row_is_not_available():
    assert rc.build_recovery([], TODAY) is None
    assert rc.build_recovery(None, TODAY) is None
    # newest row 4 days old → not available; 3 days old → still shown
    assert rc.build_recovery([_row("2026-09-30")], TODAY) is None
    assert rc.build_recovery([_row("2026-10-01")], TODAY)["age_days"] == 3


def test_rows_after_the_context_day_are_never_read():
    rec = rc.build_recovery(_three() + [_row("2026-10-05", hrv="20", level="POOR")], TODAY)
    assert rec["last_date"] == "2026-10-04" and rec["alerts"] == []


@pytest.mark.parametrize("level", ["LOW", "POOR"])
def test_hrv_below_band_with_low_readiness_alerts(level):
    rec = rc.build_recovery(_three(hrvs=("50", "50", "38"), levels=("HIGH", "HIGH", level)), TODAY)
    (alert,) = rec["alerts"]
    assert alert["code"] == "RECOVERY_LOW"
    assert alert["reasons"] == ["hrv_below_band_and_low_readiness"]
    assert alert["message"].startswith("recupero basso: oggi niente dita-hard né limit")
    assert "pattern" not in alert["message"]


def test_one_signal_alone_does_not_alert():
    assert rc.build_recovery(_three(hrvs=("50", "50", "38")), TODAY)["alerts"] == []          # HRV only
    assert rc.build_recovery(_three(levels=("HIGH", "HIGH", "LOW")), TODAY)["alerts"] == []  # readiness only


def test_three_nights_in_a_row_below_band_alert_with_the_pattern_note():
    rec = rc.build_recovery(_three(hrvs=("40", "39", "41")), TODAY)   # all < 42, readiness HIGH
    (alert,) = rec["alerts"]
    assert alert["reasons"] == ["hrv_below_band_streak"]
    assert "pattern 3+ giorni" in alert["message"]


def test_streak_needs_consecutive_nights_and_real_readings():
    gap = [_row("2026-09-30", hrv="40"), _row("2026-10-03", hrv="40"), _row("2026-10-04", hrv="40")]
    assert rc.build_recovery(gap, TODAY)["alerts"] == []
    # a night without an HRV reading is unknown, not "below"
    rec = rc.build_recovery(_three(hrvs=("40", "", "40")), TODAY)
    assert rec["nights"][1]["hrv_position"] is None and rec["nights"][1]["hrv_zone"] is None
    assert rec["alerts"] == []


def test_blank_or_garbage_cells_never_raise():
    rec = rc.build_recovery([{"date": "2026-10-04", "sleep_seconds": "n/a"}, {"date": "boh"}, "x"], TODAY)
    night = rec["nights"][0]
    assert night["sleep_minutes"] is None and night["hrv_overnight"] is None and night["readiness_level"] is None
    assert "HRV —" in "\n".join(rc.render_recovery(rec))


def test_hrv_zone_thresholds_are_the_declared_constants():
    assert (rc.HRV_INTENSE_MIN_MS, rc.HRV_VOLUME_MIN_MS) == (45.0, 40.0)
    assert [rc.hrv_zone(v) for v in (45.0, 44.9, 40.0, 39.9, None)] == ["intense", "volume", "volume", "easy", None]


# ── daily log titles ─────────────────────────────────────────────────────────

LOG = """## 2026-10-01 — Giovedì
### 🔧 Completamento — 01/10: raffreddore vecchio
testo che non deve uscire
## 2026-10-03 — Sabato
### 🧠 Soggettivo
### 🔧 Completamento — 03/10 sera: cena tardi
corpo privato della nota
## 2026-10-04 — Domenica
### 🔧 Completamento — 04/10 mattina: raffreddore e decongestionante
altro corpo privato
## 2026-10-05 — Lunedì
### 🔧 Completamento — 05/10: febbre futura
"""


def test_only_titles_of_the_last_48h_and_never_the_body():
    titles = rc.completion_titles(LOG, TODAY)
    assert titles == [
        {"date": "2026-10-03", "title": "03/10 sera: cena tardi", "illness": False},
        {"date": "2026-10-04", "title": "04/10 mattina: raffreddore e decongestionante", "illness": True},
    ]
    assert "privato" not in json.dumps(titles)


def test_reported_illness_alerts_even_with_good_numbers():
    rec = rc.build_recovery(_three(), TODAY, log_titles=rc.completion_titles(LOG, TODAY))
    (alert,) = rec["alerts"]
    assert alert["reasons"] == ["illness_reported"]
    text = "\n".join(rc.render_recovery(rec))
    assert "[sintomi/farmaci]" in text and "AVVISO: recupero basso" in text
    # a note without a symptom word is shown but does not alert
    calm = rc.build_recovery(_three(), TODAY, log_titles=[{"date": "2026-10-03", "title": "afta", "illness": False}])
    assert calm["alerts"] == [] and "«afta»" in "\n".join(rc.render_recovery(calm))


def test_render_unavailable():
    assert rc.render_recovery(None)[1].strip() == "dato non disponibile"


# ── CLI: read-only, never an error ───────────────────────────────────────────

@pytest.fixture
def state_files(tmp_path):
    st = tmp_path / "state.json"
    st.write_text(json.dumps([{"state": _state()}]), encoding="utf-8")
    od = tmp_path / "outdoor.json"
    od.write_text(json.dumps(_outdoor()), encoding="utf-8")
    return ["--state-file", str(st), "--outdoor-file", str(od), "--date", TODAY.isoformat()]


def _vault(tmp_path, rows, log=None):
    vault = tmp_path / "vault"
    vault.mkdir()
    with open(vault / "garmin_daily.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    if log is not None:
        (vault / "daily_log.md").write_text(log, encoding="utf-8")
    return vault


def test_cli_without_the_folder_says_not_available_and_exits_ok(state_files, capsys):
    # conftest points HEALTH_VAULT_DIR at a folder that does not exist
    assert not cli.health_vault_dir().exists()
    assert cli.main(state_files) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "## Recupero (Garmin)" in out and "dato non disponibile" in out
    assert "RECOVERY_LOW" not in out
    assert cli.main(state_files + ["--json"]) == cli.EXIT_OK
    assert json.loads(capsys.readouterr().out)["context"]["recovery"] is None


def test_cli_broken_file_is_not_available_not_an_error(state_files, tmp_path, monkeypatch, capsys):
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "garmin_daily.csv").write_bytes(b"\xff\xfe\x00 not a csv \x00")
    monkeypatch.setenv(cli.HEALTH_VAULT_ENV, str(vault))
    assert cli.main(state_files) == cli.EXIT_OK
    assert "dato non disponibile" in capsys.readouterr().out


def test_cli_reads_the_section_and_lists_the_alert(state_files, tmp_path, monkeypatch, capsys):
    vault = _vault(tmp_path, _three(hrvs=("50", "50", "38"), levels=("HIGH", "HIGH", "LOW")), LOG)
    monkeypatch.setenv(cli.HEALTH_VAULT_ENV, str(vault))
    before = {p.name: p.read_bytes() for p in vault.iterdir()}
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("no subprocess: no Garmin call"))

    assert cli.main(state_files) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "2026-10-04: sonno 80 (7h30) · HRV 38 ms (banda 42–58: SOTTO la banda, facile o riposo)" in out
    assert "[RECOVERY_LOW] recupero basso" in out            # also under «Avvisi»
    assert "corpo privato" not in out

    assert cli.main(state_files + ["--json"]) == cli.EXIT_OK
    ctx = json.loads(capsys.readouterr().out)["context"]
    assert len(ctx["recovery"]["nights"]) == 3
    assert [w["code"] for w in ctx["warnings"]].count("RECOVERY_LOW") == 1
    # read-only: nothing written into the vault, nothing added to it
    assert {p.name: p.read_bytes() for p in vault.iterdir()} == before


def test_cli_missing_daily_log_still_gives_the_nights(state_files, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(cli.HEALTH_VAULT_ENV, str(_vault(tmp_path, _three())))
    assert cli.main(state_files + ["--json"]) == cli.EXIT_OK
    rec = json.loads(capsys.readouterr().out)["context"]["recovery"]
    assert rec["log_titles"] == [] and rec["alerts"] == []


# ── privacy wiring ───────────────────────────────────────────────────────────

def test_engine_context_and_llm_prompts_never_carry_recovery():
    """The API / in-app coach context is built by the engine alone: it must not
    know the recovery section exists, and no prompt renderer may read it."""
    ctx = ac.build_athlete_context(_state(), TODAY, outdoor_rows=_outdoor())
    assert "recovery" not in ctx
    assert "Recupero (Garmin)" not in ac.render_text(ctx)
    for fn in (ac.build_athlete_context, ac.render_coach_block, ac.render_composer_block,
               ac.composer_guard_view):
        assert "recovery" not in inspect.getsource(fn)
    # the pure module does no I/O of its own
    src = inspect.getsource(rc)
    for needle in ("open(", "read_text", "os.environ", "subprocess", "requests", "urllib"):
        assert needle not in src

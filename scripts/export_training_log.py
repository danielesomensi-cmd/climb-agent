#!/usr/bin/env python3
"""Export a climb-agent user_state into health-vault's training_log.csv.

Turns one climb-agent backup (the JSON from GET /api/user/export, i.e. the
"Download backup" button) into the append-only row-per-session CSV the
health-vault repo joins against daily_log.md for HRV/sleep correlation.

    python scripts/export_training_log.py backup.json > training_log.csv
    python scripts/export_training_log.py backup.json --days 14 -o training_log.csv

Design contract (mirrors the health-vault mini-brief, 2026-08):

  columns:
    data          YYYY-MM-DD (join key)
    ora_inizio    HH:MM local (Europe/Luxembourg) — BLANK when not real
    ora_fine      HH:MM local (Europe/Luxembourg)
    orari_fonte   timer_reale | tap_stimato | salvataggio_stimato | manuale
                  — the fidelity of the times
                  timer_reale = real start AND end from a running timer
                  tap_stimato = real end, start reconstructed from the duration
                                (or start blank when no duration was recorded)
                  salvataggio_stimato = outdoor log saved the same day: the SAVE
                                timestamp stands in for the end, start = save −
                                the duration the athlete typed. Same fidelity
                                class as tap_stimato, one step weaker: nobody
                                saves at the exact second they stop climbing.
                  manuale     = NO reliable times on this row (outdoor logs saved
                                a day late, skipped sessions) — columns blank
    tipo          boulder_indoor|corda_indoor|falesia_outdoor|hangboard|pesi|cardio|mobilita
                  — mobilita (A331) = stretching / yoga / mobility, no wall, no load.
                  BLANK when the session cannot be identified (no session id):
                  an empty type is honest, a guessed one is invisible in a CSV.
    load          0-85 engine load (comparable indoor/outdoor by design, D151)
    load_fonte    actual | prescribed | free_session | outdoor_grade | unavailable
    rpe           0-10 DECLARED by the athlete after the session. Blank unless
                  really stated. This is the measurement; rpe_stimato is not.
    rpe_stimato   0-10, ESTIMATED from load (+difficulty). Not a measured RPE.
    carico_dita   basso|medio|alto — heuristic from session type (optional)
    stato         done | skipped
    descrizione   generated 1-liner (name + feedback + notes)

Honesty rules baked in (health-vault requirement #1: a faked timestamp is worse
than an empty field):
  - ora_inizio is emitted ONLY when a real start exists (guided/free/outdoor
    timer). For a quick "mark done" it stays blank; orari_fonte says why.
  - rpe_stimato is labelled an estimate, never presented as an independent
    measurement. The independent one is `rpe`, and it is emitted ONLY when the
    completion-log entry carries a declared value (`rpe_declared`). Keeping the
    two columns apart is the whole point of the field: a HIIT can come out at
    load 24 and RPE 8, and collapsing them would erase exactly the "low load,
    wrecked me" case the health-vault correlation is looking for.
  - a skipped session carries NO times: its completed_at is when the skip was
    tapped, not the end of a workout (see rows_from_completion_log).
  - outdoor logs double-submitted within seconds are collapsed to one session,
    and each dropped copy is reported on stderr (see dedupe_outdoor).
  - an outdoor session saved the day after is left with NO times: its save
    timestamp says nothing about when the athlete was on the rock.

Two things the backup JSON does not contain: the archived weeks (so historical
loads come out empty) and the duration the athlete typed for an outdoor session
(so every crag row comes out without times — the bookkeeping array in the state
carries only date/spot/load). --user-id reads both straight from storage, which
is why it is the supported way to refresh the CSV:

    python scripts/export_training_log.py --user-id <uid> --days 60 \
        -o ~/Projects/health-vault/training_log.csv

--outdoor-logs stays for the backup-file path: a JSON dump of the table rows
(session_date / entry / created_at). Without either, outdoor rows stay `manuale`.

All timestamps in the state are UTC; the athlete's TZ is Europe/Luxembourg
(same offset as the stored Europe/Brussels), converted here.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo("Europe/Luxembourg")
except Exception:  # pragma: no cover - zoneinfo always present on 3.9+
    LOCAL_TZ = timezone(timedelta(hours=1))

REPO_ROOT = Path(__file__).resolve().parents[1]
SESSIONS_DIR = REPO_ROOT / "backend" / "catalog" / "sessions" / "v1"
EXERCISES_FILE = REPO_ROOT / "backend" / "catalog" / "exercises" / "v1" / "exercises.json"

LOAD_CAP = 85.0

COLUMNS = [
    "data", "ora_inizio", "ora_fine", "orari_fonte", "tipo",
    "load", "load_fonte", "rpe", "rpe_stimato", "carico_dita", "stato", "descrizione",
]

DIFFICULTY_IT = {
    "very_easy": "molto facile", "easy": "facile", "ok": "giusta",
    "hard": "dura", "very_hard": "molto dura",
}
# Difficulty as a 0-10 anchor, blended 50/50 with the load-derived RPE.
DIFFICULTY_RPE = {"very_easy": 2, "easy": 4, "ok": 5, "hard": 7, "very_hard": 9}

SURFACE_TIPO = {
    "gym_boulder": "boulder_indoor",
    "gym_routes": "corda_indoor",
    "home_board": "boulder_indoor",
    "kilterboard": "boulder_indoor",
    "moonboard": "boulder_indoor",
    "spray_wall": "boulder_indoor",
}
SURFACE_IT = {
    "gym_boulder": "Boulder palestra", "gym_routes": "Vie palestra",
    "home_board": "Board di casa", "kilterboard": "Kilterboard",
    "moonboard": "MoonBoard", "spray_wall": "Spray wall",
}

# Session-id / name keywords → pesi (conditioning/weights, not climbing).
PESI_KEYWORDS = (
    "weights", "conditioning", "upper_body", "lower_body", "legs_strength",
    "pulling_strength", "antagonist", "core_training", "handstand",
)
CARDIO_KEYWORDS = ("cardio", "run", "aerobic_run", "bike")

# intent.primary_goal → tipo, for catalog sessions that carry no distinguishing
# equipment (a wall or a hangboard already decides those before we get here).
# A331: flexibility / regeneration map to their own bucket, `mobilita`. They used
# to be absent on purpose (no mobility bucket, and 'pesi' would overstate the
# load), which sent them to the "generic indoor climbing" default: a rest-day
# stretching session exported as bouldering with a medium finger load.
# A regeneration session that needs a wall (regeneration_easy,
# easy_climbing_deload) never gets here — the wall decides it first, and easy
# climbing IS climbing.
GOAL_TIPO = {
    "finger_max_strength": "hangboard",
    "finger_strength_endurance": "hangboard",
    "aerobic_capacity": "cardio",
    "strength_general": "pesi",
    "pulling_strength": "pesi",
    "core": "pesi",
    "handstand_skill": "pesi",
    "prehab_shoulder": "pesi",
    "prehab_elbow": "pesi",
    "prehab_wrist": "pesi",
    "flexibility": "mobilita",
    "regeneration": "mobilita",
}
# Equipment that decides the type on its own, like a wall or a hangboard does.
# A331: treadmill_hiit_4x4 matches no cardio keyword and its primary_goal is
# 'conditioning' — a word that also names weights sessions, so it cannot go in
# GOAL_TIPO. The treadmill it requires is unambiguous.
CARDIO_EQUIPMENT = {"treadmill"}


# ── catalog ────────────────────────────────────────────────────────────────
def load_session_catalog() -> Dict[str, Dict[str, Any]]:
    """{session_id: {name, required_equipment}} from the JSON catalog."""
    out: Dict[str, Dict[str, Any]] = {}
    if not SESSIONS_DIR.exists():
        return out
    for f in sorted(SESSIONS_DIR.glob("*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        sid = d.get("session_id") or d.get("id") or f.stem
        out[sid] = {
            "name": d.get("name") or d.get("display_name") or f.stem,
            "required_equipment": d.get("required_equipment") or [],
            "stem": f.stem,
            "primary_goal": (d.get("intent") or {}).get("primary_goal") or "",
        }
    return out


def load_exercise_catalog() -> Dict[str, Dict[str, Any]]:
    """{exercise_id: metadata} — needed to classify custom sessions by content."""
    if not EXERCISES_FILE.exists():
        return {}
    try:
        raw = json.loads(EXERCISES_FILE.read_text())
    except Exception:
        return {}
    return {e["id"]: e for e in (raw.get("exercises") or []) if isinstance(e, dict) and e.get("id")}


# Roles that are scaffolding around the session, not the training stimulus.
SUPPORT_ROLES = {"warmup", "cooldown"}
# Which tipo a dominant training domain maps to.
DOMAIN_TIPO = {
    "aerobic_capacity": "cardio",
    "finger_strength": "hangboard",
}


def classify_custom_session(
    session: Dict[str, Any], exercises: Dict[str, Dict[str, Any]]
) -> Tuple[str, str]:
    """(tipo, carico_dita) for a user-built session, read off its real exercises.

    A custom session is not in the session catalog, so the keyword/equipment
    classifier upstream matched nothing and fell through to its
    "generic indoor climbing" default — labelling a treadmill-and-core evening
    as boulder_indoor, with a finger load it never had. The name is a hash
    (``custom_cs_1f679d81``), so nothing in the row gave the error away.

    Method: sum ``time_min`` per training domain, ignoring warmup/cooldown-only
    entries, and let the dominant domain decide. Time, not exercise count — a
    30-minute Zone 2 walk next to four short core sets IS a cardio session, and
    counting entries would call it core. Wall climbing wins outright when
    present: it is the specific stimulus this log exists to correlate.
    """
    minutes: Dict[str, float] = {}
    finger_working = finger_support = False
    on_wall = ""

    for entry in session.get("exercises") or []:
        meta = exercises.get(entry.get("exercise_id") or "", {})
        roles = set(meta.get("role") or [])
        domains = list(meta.get("domain") or [])
        equip = set(meta.get("equipment_required") or [])
        support_only = bool(roles) and roles.issubset(SUPPORT_ROLES)

        if "gym_boulder" in equip and not on_wall:
            on_wall = "boulder_indoor"
        elif "gym_routes" in equip and not on_wall:
            on_wall = "corda_indoor"

        if "finger_strength" in domains:
            if support_only:
                finger_support = True
            else:
                finger_working = True

        if support_only:
            continue
        for d in domains:
            minutes[d] = minutes.get(d, 0) + float(meta.get("time_min") or 0)

    if on_wall:
        tipo = on_wall
    elif finger_working:
        tipo = "hangboard"
    elif minutes:
        tipo = DOMAIN_TIPO.get(max(minutes, key=lambda d: minutes[d]), "pesi")
    else:
        tipo = "pesi"

    if finger_working or tipo == "hangboard":
        carico = "alto"
    elif finger_support:
        carico = "basso"          # warmup hangs only — real, but not a stimulus
    elif tipo in ("boulder_indoor", "corda_indoor"):
        carico = carico_dita_for(tipo, "")
    else:
        carico = ""               # no finger work: say nothing, don't guess "medio"
    return tipo, carico


# ── time helpers ─────────────────────────────────────────────────────────────
def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _hhmm_local(ts: Optional[str]) -> str:
    dt = _parse_iso(ts)
    return dt.astimezone(LOCAL_TZ).strftime("%H:%M") if dt else ""


def _minus_seconds_local(end_ts: Optional[str], seconds: Optional[float]) -> str:
    dt = _parse_iso(end_ts)
    if not dt or not seconds or seconds <= 0:
        return ""
    return (dt - timedelta(seconds=seconds)).astimezone(LOCAL_TZ).strftime("%H:%M")


# ── load / rpe ───────────────────────────────────────────────────────────────
def effective_slot_load(slot: Dict[str, Any]) -> Tuple[Optional[float], str]:
    """Reproduces engine.load_score.effective_session_load cascade.

    Returns (load, fonte). fonte is 'actual' when the completed-exercise score
    is present (0 counts), else 'prescribed'.
    """
    resolved = slot.get("resolved") or {}
    if not isinstance(resolved, dict):
        resolved = {}
    for key, zero_ok, fonte in (
        ("session_load_actual", True, "actual"),
        ("session_load_score", False, "prescribed"),
        ("estimated_load_score", False, "prescribed"),
    ):
        for holder in (slot, resolved):
            v = holder.get(key)
            if isinstance(v, (int, float)) and (zero_ok or v):
                return float(v), fonte
    return None, "unavailable"


NEUTRAL_DIFFICULTY = "ok"


def estimate_rpe(load: Optional[float], difficulty: Optional[str]) -> str:
    """0-10 RPE DERIVED FROM LOAD. Empty when there is no load. Never measured.

    Two things this used to get wrong, both of which manufactured numbers:

    1. With no load it fell back to the difficulty label alone. In the real
       data ``difficulty`` is ``"ok"`` on 77 completion entries out of 77 — a
       constant — so that branch emitted a flat 5 for every loadless row and
       dressed it up as a per-session effort estimate. Blank is the honest
       answer: no load, no RPE.
    2. It blended the label 50/50 even when the label was that same neutral
       "ok", which does not report effort, it reports that the athlete never
       said anything. Blending it dragged every session toward the middle: a
       load of 78 came out as 7 instead of 9, damping exactly the variation
       the HRV correlation is looking for.

    So: load decides. A difficulty label moves the estimate only when the
    athlete actually said something other than neutral.
    """
    if not isinstance(load, (int, float)):
        return ""
    load_rpe = max(0.0, min(10.0, load / LOAD_CAP * 10.0))
    diff_rpe = DIFFICULTY_RPE.get(difficulty) if difficulty else None
    if diff_rpe is not None and difficulty != NEUTRAL_DIFFICULTY:
        load_rpe = 0.5 * load_rpe + 0.5 * diff_rpe
    return str(int(max(1, min(10, round(load_rpe)))))


def declared_rpe(entry: Dict[str, Any]) -> str:
    """The athlete's own 0-10 RPE, or blank. Never derived, never defaulted.

    Only `rpe_declared` counts. `difficulty` is a five-label bucket the app asks
    for, not a number the athlete chose, and it sits at "ok" on nearly every
    entry — promoting it to this column would refill the measured field with the
    same estimate `rpe_stimato` already carries.
    """
    v = entry.get("rpe_declared")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return ""
    if not 0 <= v <= 10:
        print(f"# ATTENZIONE: rpe_declared={v} fuori scala 0-10 su {entry.get('date')} "
              f"— colonna lasciata vuota", file=sys.stderr)
        return ""
    return str(int(round(v)))


# ── type / finger-load classification ────────────────────────────────────────
def classify_planned_tipo(sid: str, meta: Dict[str, Any]) -> str:
    stem = (meta.get("stem") or sid or "").lower()
    equip = set(meta.get("required_equipment") or [])
    if "hangboard" in equip or "finger" in stem or "hang" in stem:
        return "hangboard"
    if "gym_routes" in equip:
        return "corda_indoor"
    if "gym_boulder" in equip:
        return "boulder_indoor"
    if equip & CARDIO_EQUIPMENT or any(k in stem for k in CARDIO_KEYWORDS):
        return "cardio"
    if any(k in stem for k in PESI_KEYWORDS):
        return "pesi"
    # Every catalog session declares intent.primary_goal. Reading it beats
    # guessing from the file name: prehab_maintenance and test_max_weighted_pullup
    # match no keyword and carry no climbing equipment, so both used to fall
    # through to the "generic indoor climbing" default and were exported as
    # bouldering — shoulder CARs and a weighted pull-up test.
    goal = meta.get("primary_goal") or ""
    if goal in GOAL_TIPO:
        return GOAL_TIPO[goal]
    if not (sid or "").strip():
        # A331: a completion entry with no session id names nothing — there is
        # no session to classify. Blank, and said out loud.
        print("# ATTENZIONE: riga senza session_id — tipo lasciato vuoto", file=sys.stderr)
        return ""
    # Genuinely unrecognised. Never silent: a wrong tipo is invisible in a CSV.
    print(f"# ATTENZIONE: tipo non riconosciuto per '{sid}' (goal={goal or 'assente'}), "
          f"ripiego su boulder_indoor", file=sys.stderr)
    return "boulder_indoor"


def carico_dita_for(tipo: str, sid: str) -> str:
    stem = (sid or "").lower()
    if tipo == "hangboard":
        return "alto"
    if "limit" in stem or "power_contact" in stem or "max" in stem:
        return "alto"
    if tipo == "boulder_indoor":
        return "medio"
    if tipo == "falesia_outdoor":
        return "medio"
    if tipo == "corda_indoor":
        return "basso"
    return ""  # pesi / cardio / unknown → optional, left blank


# ── row builders ─────────────────────────────────────────────────────────────
def rows_from_completion_log(
    state: Dict[str, Any],
    catalog: Dict[str, Dict[str, Any]],
    archived: Optional[Dict[str, Any]] = None,
) -> List[dict]:
    log = state.get("session_completion_log") or []
    slot_index = _index_week_plan_slots(state, archived)
    exercises = load_exercise_catalog()
    # Custom sessions live in the state, not the catalog; their ids appear in the
    # completion log prefixed ("custom_cs_x" here, "cs_x" in custom_sessions).
    customs = {c["id"]: c for c in (state.get("custom_sessions") or []) if c.get("id")}
    rows: List[dict] = []
    for e in log:
        date = e.get("date")
        sid = str(e.get("session_id") or "")
        if not date:
            continue
        meta = catalog.get(sid, {"name": sid, "required_equipment": [], "stem": sid})
        status = e.get("status") or "done"
        difficulty = e.get("difficulty")

        started_at = e.get("started_at")
        finished_at = e.get("finished_at") or e.get("completed_at")
        duration_s = e.get("session_duration_seconds")

        if started_at:
            ora_inizio = _hhmm_local(started_at)
            ora_fine = _hhmm_local(finished_at)
            orari_fonte = "timer_reale"
        elif finished_at and isinstance(duration_s, (int, float)) and duration_s > 0:
            # start reconstructed from the measured duration off the real finish.
            ora_inizio = _minus_seconds_local(finished_at, duration_s)
            ora_fine = _hhmm_local(finished_at)
            orari_fonte = "tap_stimato"
        else:
            ora_inizio = ""
            ora_fine = _hhmm_local(finished_at)
            orari_fonte = "tap_stimato"

        # A skipped session has no training time to report. Its ``completed_at``
        # is the moment the skip was tapped, which is NOT the end of a workout —
        # in the real data three separate days were all skipped in one sitting
        # and came out carrying the same 19:37. Emitting that as ora_fine states
        # a training time that never happened, so it goes blank and orari_fonte
        # says the row has no reliable times.
        if status == "skipped":
            ora_inizio, ora_fine, orari_fonte = "", "", "manuale"

        slot = slot_index.get((date, sid))
        load: Optional[float] = None
        load_fonte = "unavailable"
        if slot:
            load, load_fonte = effective_slot_load(slot)

        custom = customs.get(sid.replace("custom_", "", 1)) if sid.startswith("custom_") else None
        # A session added by `add_generated_session` (body-part picker, ad-hoc
        # coach session, a manually registered workout) is in NEITHER the catalog
        # NOR custom_sessions[] — the payload IS the slot. Without this branch it
        # fell through to classify_planned_tipo, matched no keyword and no
        # primary_goal, and took the "generic indoor climbing" default: a HIIT of
        # cardio and burpees exported as boulder_indoor with carico_dita=medio,
        # and the descrizione was the raw session id. The slot carries the same
        # `exercises` list a custom session does, so it classifies the same way.
        if custom is None and slot and slot.get("is_custom") and slot.get("exercises"):
            custom = slot
        if custom:
            tipo, carico = classify_custom_session(custom, exercises)
            # The row said "custom_cs_1f679d81". Nobody can spot-check a hash —
            # the athlete's own title is what makes the row auditable.
            meta = {**meta, "name": custom.get("name") or sid}
        else:
            tipo = classify_planned_tipo(sid, meta)
            carico = carico_dita_for(tipo, sid)

        if status == "skipped":
            load, load_fonte = None, "unavailable"

        rows.append({
            "data": date,
            "ora_inizio": ora_inizio,
            "ora_fine": ora_fine,
            "orari_fonte": orari_fonte,
            "tipo": tipo,
            "load": "" if load is None else round(load),
            "load_fonte": load_fonte,
            # A skipped session was never performed: there is no effort to report,
            # declared or estimated.
            "rpe": "" if status == "skipped" else declared_rpe(e),
            "rpe_stimato": "" if status == "skipped" else estimate_rpe(load, difficulty),
            "carico_dita": carico,
            "stato": status,
            "descrizione": _desc_planned(meta, e, difficulty),
            "_sort": finished_at or (date + "T00:00"),
        })
    return rows


def rows_from_free_sessions(state: Dict[str, Any]) -> List[dict]:
    rows: List[dict] = []
    for s in state.get("free_sessions") or []:
        if not s.get("finished_at"):
            continue  # only completed sessions
        date = s.get("date")
        surface = s.get("surface") or ""
        mode = s.get("session_mode")
        tipo = "cardio" if mode == "cardio" else SURFACE_TIPO.get(surface, "boulder_indoor")
        load = s.get("load_score")
        rows.append({
            "data": date,
            "ora_inizio": _hhmm_local(s.get("started_at")),
            "ora_fine": _hhmm_local(s.get("finished_at")),
            "orari_fonte": "timer_reale",
            "tipo": tipo,
            "load": "" if load is None else round(float(load)),
            "load_fonte": "free_session",
            "rpe": declared_rpe(s),
            "rpe_stimato": estimate_rpe(float(load) if load is not None else None, None),
            "carico_dita": carico_dita_for(tipo, surface),
            "stato": "done",
            "descrizione": _desc_free(s, surface),
            "_sort": s.get("finished_at") or (str(date) + "T00:00"),
        })
    return rows


DOUBLE_SUBMIT_WINDOW_S = 120


def dedupe_outdoor(entries: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Collapse double-submitted outdoor logs. Returns (kept, dropped).

    The outdoor log has no session id, so an accidental double tap on "save"
    writes the row twice. In the real data (4 cases over 34 entries) the two
    copies are identical in EVERY field except ``completed_at``, which differs
    by 4-10 seconds — nobody logs two separate crag sessions five seconds apart.

    The window is what keeps this conservative: two genuine sessions at the same
    spot on the same day with the same load would be saved minutes or hours
    apart, and survive. Only a near-simultaneous exact copy is dropped, and the
    caller reports how many.
    """
    kept: List[Dict[str, Any]] = []
    dropped: List[Dict[str, Any]] = []
    for entry in entries:
        signature = {k: v for k, v in entry.items() if k != "completed_at"}
        stamp = _parse_iso(entry.get("completed_at"))
        twin = None
        for seen in kept:
            if {k: v for k, v in seen.items() if k != "completed_at"} != signature:
                continue
            seen_stamp = _parse_iso(seen.get("completed_at"))
            if stamp is None or seen_stamp is None:
                twin = seen  # no timestamps to compare: an exact copy is a copy
                break
            if abs((stamp - seen_stamp).total_seconds()) <= DOUBLE_SUBMIT_WINDOW_S:
                twin = seen
                break
        if twin is None:
            kept.append(entry)
        else:
            dropped.append(entry)
    return kept, dropped


def index_outdoor_details(detail_rows: Any) -> Dict[str, Dict[str, Any]]:
    """Index the `outdoor_logs` table rows by session date.

    Accepts the raw table rows (session_date / entry / created_at). The state's
    bookkeeping array is keyed one-entry-per-date (B277), so this is too; on the
    rare duplicate the earliest save wins, since a re-save minutes later is a
    correction typed from memory, not a second visit to the crag.
    """
    index: Dict[str, Dict[str, Any]] = {}
    for row in detail_rows or []:
        if not isinstance(row, dict):
            continue
        entry = row.get("entry") if isinstance(row.get("entry"), dict) else row
        date = row.get("session_date") or entry.get("date")
        if not date:
            continue
        created = row.get("created_at") or entry.get("created_at")
        prev = index.get(date)
        if prev is not None:
            prev_dt, new_dt = _parse_iso(prev.get("created_at")), _parse_iso(created)
            if prev_dt and new_dt and prev_dt <= new_dt:
                continue
        index[date] = {
            "created_at": created,
            "duration_minutes": entry.get("duration_minutes"),
            # B412: a log holding two sessions at the crag (morning +
            # afternoon) sums their durations and keeps the first save's
            # created_at — the save time anchors neither of them.
            "merged": len(entry.get("session_keys") or []) > 1,
        }
    return index


def _outdoor_times_from_save(date: str, detail: Optional[Dict[str, Any]]) -> Tuple[str, str, str]:
    """(ora_inizio, ora_fine, orari_fonte) for one outdoor row.

    The save timestamp is only allowed to stand in for the end when the log was
    saved on the session's own day. Saved the morning after — six of Daniele's
    fifteen crag days — it carries no information about when he was climbing,
    and a reconstructed window would quietly poison the night-validity criteria
    it feeds in health-vault. Those rows stay blank on purpose.
    """
    if not detail or detail.get("merged"):
        return "", "", "manuale"
    duration = detail.get("duration_minutes")
    created = _parse_iso(detail.get("created_at"))
    if not created or not isinstance(duration, (int, float)) or duration <= 0:
        return "", "", "manuale"
    end = created.astimezone(LOCAL_TZ)
    if end.strftime("%Y-%m-%d") != date:
        return "", "", "manuale"
    start = end - timedelta(minutes=float(duration))
    # A start that falls on the previous day contradicts the row's own date.
    if start.strftime("%Y-%m-%d") != date:
        return "", "", "manuale"
    return start.strftime("%H:%M"), end.strftime("%H:%M"), "salvataggio_stimato"


def rows_from_outdoor(
    state: Dict[str, Any],
    details: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[dict]:
    rows: List[dict] = []
    entries, dropped = dedupe_outdoor(state.get("outdoor_log") or [])
    if dropped:
        for d in dropped:
            print(
                f"# dedup: scartata copia outdoor {d.get('date')} {d.get('spot_name')} "
                f"(salvata a {d.get('completed_at')})",
                file=sys.stderr,
            )
    for o in entries:
        date = o.get("date")
        if not date:
            continue
        load = o.get("load_score")
        started_at = o.get("started_at")
        finished_at = o.get("finished_at")
        if started_at and finished_at:
            ora_inizio, ora_fine, fonte = _hhmm_local(started_at), _hhmm_local(finished_at), "timer_reale"
        else:
            ora_inizio, ora_fine, fonte = _outdoor_times_from_save(
                date, (details or {}).get(date)
            )
        rows.append({
            "data": date,
            "ora_inizio": ora_inizio,
            "ora_fine": ora_fine,
            "orari_fonte": fonte,
            "tipo": "falesia_outdoor",
            "load": "" if load is None else round(float(load)),
            "load_fonte": "outdoor_grade",
            "rpe": declared_rpe(o),
            "rpe_stimato": estimate_rpe(float(load) if load is not None else None, None),
            "carico_dita": "medio",
            "stato": "done",
            "descrizione": _desc_outdoor(o),
            "_sort": (started_at or (str(date) + "T00:00")),
        })
    return rows


# ── description generation ("commenti che fai tu") ───────────────────────────
def _desc_planned(meta: Dict[str, Any], entry: Dict[str, Any], difficulty: Optional[str]) -> str:
    bits = [str(meta.get("name") or entry.get("session_id") or "")]
    n = entry.get("exercise_count")
    if isinstance(n, int) and n > 0:
        bits.append(f"{n} esercizi")
    if difficulty in DIFFICULTY_IT:
        bits.append(f"percepita {DIFFICULTY_IT[difficulty]}")
    return " · ".join(b for b in bits if b)


def _desc_free(s: Dict[str, Any], surface: str) -> str:
    head = SURFACE_IT.get(surface, "Sessione libera")
    summary = s.get("summary") or {}
    n = summary.get("total_climbs") if isinstance(summary, dict) else None
    best = summary.get("hardest_grade") if isinstance(summary, dict) else None
    tail = []
    if isinstance(n, int) and n > 0:
        tail.append(f"{n} salite")
    if best:
        tail.append(f"max {best}")
    notes = (s.get("notes") or "").strip()
    line = head + (": " + ", ".join(tail) if tail else "")
    if notes:
        line += f" — {notes}"
    return line


def _desc_outdoor(o: Dict[str, Any]) -> str:
    spot = o.get("spot_name") or "Falesia"
    routes = o.get("routes") or []
    grades = [r.get("grade") for r in routes if r.get("grade")]
    tail = []
    if routes:
        tail.append(f"{len(routes)} vie")
    if grades:
        tail.append(f"fino a {max(grades)}")
    notes = (o.get("notes") or "").strip()
    line = spot + (": " + ", ".join(tail) if tail else "")
    if notes:
        line += f" — {notes}"
    return line


# ── week-plan slot index (for planned-session load) ──────────────────────────
def load_archived_weeks(user_id: str, since: Optional[str]) -> Dict[str, Any]:
    """Archived week plans from the cold store, keyed by week_start.

    This is where half the history lives. A221 moves past weeks out of
    ``state["week_plans"]`` into the ``week_archive`` table, so a plain
    ``GET /api/user/export`` backup only carries the last few weeks — for this
    athlete the hot state started at 2026-07-27 while 25 weeks sat archived.
    Every completed session older than that exported as
    ``load_fonte=unavailable``: the load was never missing, just never read.
    """
    from backend.engine import storage

    floor = since or "1970-01-01"
    try:
        return storage.read_archived_weeks_in_range(user_id, floor, "9999-12-31") or {}
    except Exception as exc:
        print(f"# ATTENZIONE: archivio non leggibile ({exc}) — i load storici resteranno vuoti",
              file=sys.stderr)
        return {}


def _index_week_plan_slots(
    state: Dict[str, Any], archived: Optional[Dict[str, Any]] = None
) -> Dict[Tuple[str, str], dict]:
    index: Dict[Tuple[str, str], dict] = {}

    def _ingest(plan: Any) -> None:
        if not isinstance(plan, dict):
            return
        for wk in plan.get("weeks", []):
            for dy in wk.get("days", []):
                d = dy.get("date")
                for ss in dy.get("sessions", []):
                    sid = str(ss.get("session_id") or "")
                    if d and sid:
                        index.setdefault((d, sid), ss)  # first (freshest) wins

    _ingest(state.get("current_week_plan"))
    for plan in (state.get("week_plans") or {}).values():
        _ingest(plan)
    # archived macrocycles may carry historical plans
    for arch in state.get("archived_macrocycles") or []:
        for plan in (arch.get("week_plans") or {}).values() if isinstance(arch, dict) else []:
            _ingest(plan)
    # A221 cold store, last: the hot state wins on any overlap.
    for plan in (archived or {}).values():
        _ingest(plan)
    return index


# ── main ─────────────────────────────────────────────────────────────────────
def build_rows(
    state: Dict[str, Any],
    since: Optional[str] = None,
    outdoor_details: Optional[Dict[str, Dict[str, Any]]] = None,
    archived: Optional[Dict[str, Any]] = None,
) -> List[dict]:
    catalog = load_session_catalog()
    rows = (
        rows_from_completion_log(state, catalog, archived)
        + rows_from_free_sessions(state)
        + rows_from_outdoor(state, outdoor_details)
    )
    if since:
        rows = [r for r in rows if r["data"] >= since]
    rows.sort(key=lambda r: (r["data"], r.pop("_sort", "")))
    for r in rows:
        r.pop("_sort", None)
    return rows


def _report_coverage(rows: List[dict]) -> None:
    """Print what the export actually knows, so gaps are seen and not assumed.

    Every column here has been silently wrong at least once — a treadmill
    evening typed as bouldering, a constant RPE, half the loads left empty
    because nobody read the cold store. Printing the coverage is what turns
    "the CSV looks fine" into a number you can argue with.
    """
    total = len(rows)
    n = total or 1

    def pct(k: int) -> str:
        return f"{k:3d}/{total} ({k * 100 // n:3d}%)"

    fonti: Dict[str, int] = {}
    tipi: Dict[str, int] = {}
    for r in rows:
        fonti[r["orari_fonte"]] = fonti.get(r["orari_fonte"], 0) + 1
        tipi[r["tipo"]] = tipi.get(r["tipo"], 0) + 1
    with_start = sum(1 for r in rows if r["ora_inizio"])
    with_load = sum(1 for r in rows if r["load"] != "")
    with_rpe = sum(1 for r in rows if r["rpe_stimato"] != "")
    with_rpe_real = sum(1 for r in rows if r["rpe"] != "")
    done = sum(1 for r in rows if r["stato"] == "done")
    load_of_done = sum(1 for r in rows if r["stato"] == "done" and r["load"] != "")

    print("#", "─" * 62, file=sys.stderr)
    print(f"# COPERTURA — {total} sessioni ({done} fatte, {total - done} saltate)", file=sys.stderr)
    print(f"#   con ora di inizio         {pct(with_start)}", file=sys.stderr)
    print(f"#   con load                  {pct(with_load)}"
          f"   [sulle fatte: {load_of_done}/{done}]", file=sys.stderr)
    print(f"#   con rpe DICHIARATO        {pct(with_rpe_real)}", file=sys.stderr)
    print(f"#   con rpe_stimato           {pct(with_rpe)}", file=sys.stderr)
    # The two columns disagreeing is the signal, not a defect: it is the
    # "load says easy, the athlete says wrecked" case. Naming it here stops it
    # from being read as a bug in the estimate.
    divergent = [
        r for r in rows
        if r["rpe"] != "" and r["rpe_stimato"] != ""
        and abs(int(r["rpe"]) - int(r["rpe_stimato"])) >= 3
    ]
    for r in divergent:
        print(f"#   ⚠ {r['data']}: rpe dichiarato {r['rpe']} vs stimato {r['rpe_stimato']} "
              f"(load {r['load']}) — il load sottostima la sessione", file=sys.stderr)
    print(f"#   fedeltà orari: {', '.join(f'{k}={v}' for k, v in sorted(fonti.items(), key=lambda x: -x[1]))}",
          file=sys.stderr)
    print(f"#   tipi: {', '.join(f'{k}={v}' for k, v in sorted(tipi.items(), key=lambda x: -x[1]))}",
          file=sys.stderr)
    print("#", "─" * 62, file=sys.stderr)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="climb-agent → health-vault training_log.csv")
    ap.add_argument("backup", nargs="?",
                    help="Path to user_state export JSON (GET /api/user/export). "
                         "Omit when using --user-id.")
    ap.add_argument("--user-id",
                    help="Read state AND the archived weeks straight from storage "
                         "(needs STORAGE_BACKEND=supabase + keys). Preferred: a backup "
                         "JSON carries no archived weeks, so historical loads come out empty.")
    ap.add_argument("-o", "--out", help="Output CSV path (default: stdout)")
    ap.add_argument("--days", type=int, help="Only sessions from the last N days")
    ap.add_argument("--since", help="Only sessions on/after YYYY-MM-DD")
    ap.add_argument(
        "--outdoor-logs",
        help="JSON dump of the outdoor_logs table rows (session_date/entry/created_at). "
             "Only needed with a backup JSON: --user-id reads the table itself.",
    )
    args = ap.parse_args(argv)

    if not args.backup and not args.user_id:
        ap.error("serve un backup JSON oppure --user-id")

    if args.user_id:
        sys.path.insert(0, str(REPO_ROOT))
        from backend.engine import storage
        state = storage.read_state(args.user_id)
        if not state:
            print(f"✗ nessuno stato per user_id={args.user_id}", file=sys.stderr)
            return 1
    else:
        state = json.loads(Path(args.backup).read_text())
    outdoor_details = None
    if args.outdoor_logs:
        outdoor_details = index_outdoor_details(json.loads(Path(args.outdoor_logs).read_text()))
    elif args.user_id:
        # Same reason as the archive: the duration lives in the outdoor_logs
        # table, so reading straight from storage is the only way one command
        # produces a complete CSV.
        from backend.engine import storage
        outdoor_details = index_outdoor_details(storage.read_outdoor_log_rows(args.user_id))

    since = args.since
    if args.days and not since:
        anchor = None
        for e in state.get("session_completion_log") or []:
            if e.get("date"):
                anchor = max(anchor, e["date"]) if anchor else e["date"]
        base = anchor or datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")
        since = (datetime.strptime(base, "%Y-%m-%d") - timedelta(days=args.days)).strftime("%Y-%m-%d")

    archived = load_archived_weeks(args.user_id, since) if args.user_id else {}
    if args.user_id:
        print(f"# archivio: {len(archived)} settimane lette dal cold store", file=sys.stderr)
    elif args.backup:
        print("# nota: export da backup JSON — non contiene le settimane archiviate, "
              "i load storici resteranno vuoti. Usa --user-id per averli.", file=sys.stderr)

    rows = build_rows(state, since=since, outdoor_details=outdoor_details, archived=archived)
    _report_coverage(rows)

    fh = open(args.out, "w", newline="") if args.out else sys.stdout
    try:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    finally:
        if args.out:
            fh.close()
    if outdoor_details is not None:
        outdoor_rows = [r for r in rows if r["tipo"] == "falesia_outdoor"]
        got = sum(1 for r in outdoor_rows if r["orari_fonte"] == "salvataggio_stimato")
        # Say out loud how many stayed blank: a silent 6-of-15 reads as "covered".
        print(
            f"# outdoor: {got}/{len(outdoor_rows)} righe con orari dal salvataggio "
            f"({len(outdoor_rows) - got} salvate in ritardo → orari vuoti)",
            file=sys.stderr,
        )
    print(f"# {len(rows)} sessions exported", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

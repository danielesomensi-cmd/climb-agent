#!/usr/bin/env python
"""A293 (R7a) — print the athlete context before composing a custom session.

READ-ONLY, ALWAYS. This script never writes anywhere: no Supabase write, no
API call, no ``deps.load_state`` (which saves migrations and bootstraps
missing users). Live data is read with explicit ``curl -X GET`` calls on the
Supabase REST API, every run (decision 2026-10-04: no mirror, read live).

What it prints (Italian, for Claude Code): position in the macrocycle,
official maxima with computed confidence, the anchored loads of the day
(B364 ``anchored_load`` — the only load numbers to use), key-session status
of the week (A294 key_sessions_v1), retest status (A289), per-day guards
(48 h finger gap, heavy pulling, HIIT), upcoming sessions, the last 7 days
(a past session never played reads «non fatta», A338), the exercises done in
the last 7 days with reps / seconds, the 28-day per-exercise history with the
next load and the STALLED / HARD_LOOP flags (A338), the technique / try-hard
targets («last target → result → next», A338), variety per category with the
least used compatible alternatives (A338), try-hard outcomes, limits, and the
athlete notes block of docs/training/athlete_plan.md.

``--simulate`` also flags an accessory / core of the draft already in the last
done session of the same kind (A338: alert, not a block).

Usage:
  python scripts/athlete_context.py                       # live, Daniele, today
  python scripts/athlete_context.py --date 2026-10-06     # context on another day
  python scripts/athlete_context.py --json                # machine-readable
  python scripts/athlete_context.py --state-file s.json [--archive-file a.json] [--outdoor-file o.json]
  # what-if: insert a custom-session draft and show what the replanner would do
  python scripts/athlete_context.py --simulate draft.json --target-date 2026-10-06 --slot evening [--replace]

``draft.json`` has the shape of a POST /api/custom-session body
(``{"name": ..., "exercises": [{"exercise_id": ..., "sets": ..., ...}]}``).
The simulation runs ``replanner_v1.apply_events`` on a COPY of the week plan,
exactly like POST /api/replanner/events (same availability / planning_prefs /
gyms kwargs), and diffs before/after. Since A301 the replanner rewrites nothing
around a user's insertion (``downgrades`` stays empty unless something is really
replaced): what the guards object to is listed as ``guard_alerts`` (the alerts
the insertion ADDS, ``guards_v1``), each marked when it touches a KEY session.
Nothing is written.

Stale weeks (D287): a week flagged ``_stale`` (B369) is regenerated only by
``GET /api/week``, which this script never calls. The context names it in the
``STALE_WEEK`` warning and ``--simulate`` says when it ran on such a week: what
is printed is the stored copy and may change at the next GET.

Exit codes: 0 ok, 1 bad arguments / fetch error, 3 no state for the user.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.engine import athlete_context as ac  # noqa: E402
from backend.engine import bw_ladders as _bw  # noqa: E402
from backend.engine import recovery_context as rc  # noqa: E402
from backend.engine import state_codec  # noqa: E402

#: Daniele's internal user id (memory reference_prod_user_debug).
DEFAULT_USER_ID = "7ea9f0ee-e629-4ce9-8f4f-f8e6e3dc771e"
#: Archived weeks read for the context. B413 (D1): the ONE ladder window,
#: Monday-aligned (``bw_ladders.archive_window_start``) — the ladder history
#: (120 d) and the confidence window of a test up to 90 days old (90 + 21 + 7,
#: the same GET /api/week filters out of it). An unaligned start lost the week
#: that contains it (up to ~8 days of history).
ARCHIVE_LOOKBACK_D = _bw.archive_lookback_days()
#: Outdoor days read: try-hard window (28 d) + the week.
OUTDOOR_LOOKBACK_D = 35

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_STATE = 3


# ---------------------------------------------------------------------------
# Live read (Supabase REST, GET only)
# ---------------------------------------------------------------------------

def _env_files() -> List[Path]:
    """``.env`` candidates: this checkout, then the primary worktree (a brief
    worktree has no ``.env``, it is gitignored)."""
    out = [REPO_ROOT / ".env"]
    try:
        common = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=10, check=False,
        ).stdout.strip()
        if common:
            out.append(Path(common).parent / ".env")
    except Exception:
        pass
    return out


def load_credentials() -> Tuple[str, str]:
    """``(SUPABASE_URL, SUPABASE_SERVICE_KEY)`` from the environment or ``.env``."""
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    for path in _env_files():
        if url and key:
            break
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.lstrip().startswith("#"):
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k == "SUPABASE_URL" and not url:
                url = v
            elif k == "SUPABASE_SERVICE_KEY" and not key:
                key = v
    if not url or not key:
        raise RuntimeError("SUPABASE_URL / SUPABASE_SERVICE_KEY non trovati (env o .env)")
    return url.rstrip("/"), key


def build_get_command(base_url: str, key: str, table: str, params: List[Tuple[str, str]]) -> List[str]:
    """The curl argv for ONE read. Explicit ``-X GET``, no body flag ever."""
    url = f"{base_url}/rest/v1/{table}?{urlencode(params)}"
    return [
        "curl", "-sS", "--fail-with-body", "-X", "GET", url,
        "-H", f"apikey: {key}",
        "-H", f"Authorization: Bearer {key}",
        "-H", "Accept: application/json",
    ]


_FORBIDDEN_CURL_FLAGS = {"-d", "--data", "--data-raw", "--data-binary", "--data-urlencode",
                         "-F", "--form", "-T", "--upload-file", "--json"}


def rest_get(base_url: str, key: str, table: str, params: List[Tuple[str, str]]) -> Any:
    cmd = build_get_command(base_url, key, table, params)
    # Belt and braces: this script must never be able to send a write.
    if cmd[cmd.index("-X") + 1] != "GET" or _FORBIDDEN_CURL_FLAGS.intersection(cmd):
        raise RuntimeError("refusing a non-GET request")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"GET {table} fallita (curl {proc.returncode}): {proc.stdout[:300]} {proc.stderr[:300]}")
    return json.loads(proc.stdout or "null")


def fetch_live(user_id: str, today: date) -> Dict[str, Any]:
    """State + archived weeks + outdoor rows for ``user_id``, read live."""
    base, key = load_credentials()
    users = rest_get(base, key, "users", [("select", "state,updated_at"), ("user_id", f"eq.{user_id}")])
    if not users:
        return {"state": None, "updated_at": None, "archived_weeks": None, "outdoor_rows": None}
    arch_since = _bw.archive_window_start(today).isoformat()
    archive = rest_get(base, key, "week_archive", [
        ("select", "week_start,plan"), ("user_id", f"eq.{user_id}"),
        ("week_start", f"gte.{arch_since}"), ("week_start", f"lte.{today.isoformat()}"),
    ])
    out_since = (today - timedelta(days=OUTDOOR_LOOKBACK_D)).isoformat()
    outdoor = rest_get(base, key, "outdoor_logs", [
        ("select", "session_date,entry"), ("user_id", f"eq.{user_id}"),
        ("session_date", f"gte.{out_since}"), ("order", "session_date.asc"),
    ])
    return {
        "state": users[0].get("state"),
        "updated_at": users[0].get("updated_at"),
        "archived_weeks": archive or [],
        "outdoor_rows": outdoor or [],
    }


# ---------------------------------------------------------------------------
# File read
# ---------------------------------------------------------------------------

def _read_json(path: Optional[str]) -> Any:
    if not path:
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_from_files(state_file: str, archive_file: Optional[str], outdoor_file: Optional[str]) -> Dict[str, Any]:
    raw = _read_json(state_file)
    # Accept a bare state, {"state": ...} or a Supabase row list [{"state": ...}].
    if isinstance(raw, list) and raw and isinstance(raw[0], dict) and "state" in raw[0]:
        raw = raw[0]
    state = raw.get("state") if isinstance(raw, dict) and isinstance(raw.get("state"), dict) else raw
    return {
        "state": state if isinstance(state, dict) and state else None,
        "updated_at": None,
        "archived_weeks": _read_json(archive_file),
        "outdoor_rows": _read_json(outdoor_file),
    }


# ---------------------------------------------------------------------------
# A331 — recovery (Garmin), read-only from a LOCAL private health-vault checkout
# ---------------------------------------------------------------------------

HEALTH_VAULT_ENV = "HEALTH_VAULT_DIR"
HEALTH_VAULT_DEFAULT = "~/Projects/health-vault"


def health_vault_dir() -> Path:
    return Path(os.environ.get(HEALTH_VAULT_ENV) or HEALTH_VAULT_DEFAULT).expanduser()


def read_recovery(today: date) -> Optional[Dict[str, Any]]:
    """The «Recupero (Garmin)» section, or None. Never raises, never writes.

    Health data stays where it is: this opens two files for reading and keeps
    nothing on disk. A missing folder, a missing or unreadable file, a changed
    header, a stale last row — all of them are "not available", not an error:
    the rest of the context must work exactly as it does without this."""
    try:
        base = health_vault_dir()
        with open(base / "garmin_daily.csv", newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        titles: List[Dict[str, Any]] = []
        try:
            titles = rc.completion_titles((base / "daily_log.md").read_text(encoding="utf-8"), today)
        except Exception:
            titles = []  # the notes are optional: the nights alone still make a section
        return rc.build_recovery(rows, today, log_titles=titles)
    except Exception:
        return None


def attach_recovery(ctx: Dict[str, Any], today: date) -> None:
    """Set ``ctx["recovery"]`` (None when unavailable) and list its advisory
    among the context warnings. CLI only: the engine context never has it."""
    recovery = read_recovery(today)
    ctx["recovery"] = recovery
    for a in (recovery or {}).get("alerts") or []:
        ctx.setdefault("warnings", []).append({"code": a["code"], "message": a["message"],
                                               "reasons": a.get("reasons")})


def plan_notes() -> Optional[str]:
    path = REPO_ROOT / ac.ATHLETE_PLAN_PATH
    if not path.is_file():
        return None
    return ac.extract_plan_notes(path.read_text(encoding="utf-8"))


def _age_line(updated_at: Optional[str], now: Optional[datetime] = None) -> str:
    if not updated_at:
        return "Fonte: file locale"
    try:
        ts = datetime.fromisoformat(str(updated_at).replace("Z", "+00:00"))
        now = now or datetime.now(timezone.utc)
        mins = int((now - ts).total_seconds() // 60)
        age = f"{mins} min fa" if mins < 120 else f"{mins // 60} h fa"
    except ValueError:
        age = "età sconosciuta"
    return f"Fonte: Supabase live (sola lettura), stato salvato {updated_at} ({age})"


# ---------------------------------------------------------------------------
# --simulate
# ---------------------------------------------------------------------------

def _week_plan_for(state: Dict[str, Any], target: date) -> Optional[Dict[str, Any]]:
    monday = (target - timedelta(days=target.weekday())).isoformat()
    plan = (state.get("week_plans") or {}).get(monday)
    if isinstance(plan, dict):
        return plan
    cur = state.get("current_week_plan")
    if isinstance(cur, dict) and cur.get("start_date") == monday:
        return cur
    return None


def _day_sessions(plan: Dict[str, Any]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for wk in plan.get("weeks") or []:
        for day in wk.get("days") or []:
            for s in day.get("sessions") or []:
                out[(str(day.get("date")), str(s.get("slot") or ""))] = s
    return out


def _enrich(sessions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    try:
        from backend.api.routers.custom_session import enrich_custom_sessions_for_play
    except Exception:  # pragma: no cover - API deps missing: raw exercises still simulate
        return sessions
    return enrich_custom_sessions_for_play(sessions)


SIM_SESSION_ID = "cs_simulated_a293"


def _retest_axes(state: Dict[str, Any], session: Dict[str, Any], day: date) -> List[str]:
    """A320: the axes the retest policy covers whose test *session* is. Removing
    it (``--replace`` → ``remove_session``) is the athlete's decline of that
    test for the week: it does not come back on another day."""
    from backend.engine import retest_policy as rp

    device = (state.get("preferences") or {}).get("finger_training_device")
    out: List[str] = []
    for axis in rp.RETEST_AXES:
        if session.get("session_id") not in rp.AXIS_TEST_SESSIONS_ALL[axis]:
            continue
        om = rp.axis_official(state, axis, day, finger_device=device)
        if om and om.get("tested"):
            out.append(axis)
    return out


def simulate(state: Dict[str, Any], draft: Dict[str, Any], target_date: str, slot: str,
             *, replace: bool = False, location: Optional[str] = None,
             gym_id: Optional[str] = None, archived_weeks: Any = None,
             outdoor_rows: Any = None, today: Optional[str] = None) -> Dict[str, Any]:
    """What POST /api/replanner/events would do with this draft. Read-only."""
    from backend.engine.anchored_load import resolve_custom_exercises
    from backend.engine.macro_position import position_on
    from backend.engine.replanner_v1 import apply_events
    from backend.engine.session_tags import derive_session_tags

    target = datetime.strptime(target_date, "%Y-%m-%d").date()
    plan = _week_plan_for(state, target)
    result: Dict[str, Any] = {"target_date": target_date, "slot": slot, "ok": False,
                              "downgrades": [], "removed": [], "warnings": []}
    # A314: an exercise of the draft already done within 48 h of the target
    # day (alert, not a block).
    try:
        recent = ac.recent_exercises(state, target, archived_weeks=archived_weeks)
        result["repeats"] = ac.repeated_exercises(
            [e.get("exercise_id") for e in draft.get("exercises") or [] if isinstance(e, dict)], recent, target)
    except Exception as exc:  # pragma: no cover - the simulation must still print
        result["repeats"] = []
        result["warnings"].append(f"controllo ripetizioni non riuscito: {exc}")
    for r in result["repeats"]:
        result["warnings"].append(f"ripetizione: {r['exercise_id']} fatto il {', '.join(r['dates'])}")
    # A338 (D291-08): an accessory / core of the draft already in the LAST done
    # session of the same kind (same focus: engine family or custom alike).
    # Alert, not a block; the 48 h repeats above are not listed twice.
    try:
        draft_ids = [e.get("exercise_id") for e in draft.get("exercises") or [] if isinstance(e, dict)]
        result["same_kind"] = ac.same_kind_repeats(state, draft_ids, target, archived_weeks=archived_weeks)
    except Exception as exc:  # pragma: no cover - the simulation must still print
        result["same_kind"] = None
        result["warnings"].append(f"controllo stesso tipo di seduta non riuscito: {exc}")
    sk = result.get("same_kind") or {}
    already = {r["exercise_id"] for r in result["repeats"]}
    same = [x for x in sk.get("repeats") or [] if x not in already]
    if same:
        focus = "/".join(ac.VARIETY_CATEGORY_IT.get(f, f) for f in sk.get("focus") or [])
        label = f"«{sk['name']}»" if sk.get("name") else str(sk.get("session_id"))
        result["warnings"].append(
            f"stesso accessorio dell'ultima seduta dello stesso tipo ({focus}: {sk['date']} {sk.get('slot')} "
            f"{label}): {', '.join(same)} — ruotalo con un'alternativa di «Varietà» (alert, non blocco)"
        )
    if plan is None:
        result["error"] = "settimana non generata: nessun week_plan per quella data"
        return result
    if plan.get(ac.STALE_WEEK_KEY):
        # D287: the week waits for a regeneration (B369). The simulation is
        # faithful to the stored copy; the generated sessions around the draft
        # may be different after the next GET /api/week.
        result["warnings"].append(
            f"settimana {plan.get('start_date')} marcata _stale (B369): la simulazione gira sulla copia salvata; "
            "il prossimo GET /api/week la rigenera e le sessioni generate intorno possono cambiare — guardie e "
            "conflitti di questa simulazione valgono per la copia salvata"
        )
    pos = position_on(state.get("macrocycle"), target) or {}
    phase_id = pos.get("phase_id")

    cs = {"id": SIM_SESSION_ID, "name": draft.get("name") or "Simulated custom",
          "exercises": deepcopy(draft.get("exercises") or [])}
    tags, intensity = derive_session_tags(cs["exercises"])
    result["custom_tags"] = tags
    result["custom_intensity"] = intensity
    pool = _enrich([dict(c) for c in state.get("custom_sessions") or []] + [cs])

    before = _day_sessions(plan)
    events: List[Dict[str, Any]] = []
    occupied = before.get((target_date, slot))
    if occupied is not None:
        if not replace:
            result["error"] = (f"slot {slot} del {target_date} occupato da {occupied.get('session_id')} "
                               "(usa --replace per simulare remove_session + add_custom_session)")
            result["warnings"].append("collisione di slot")
            return result
        events.append({"event_type": "remove_session", "date": target_date, "slot": slot})
        result["removed"].append({"date": target_date, "slot": slot, "session_id": occupied.get("session_id"),
                                  "key": ac.key_matches(occupied, phase_id),
                                  "retest_axes": _retest_axes(state, occupied, target)})
    add = {"event_type": "add_custom_session", "custom_session_id": SIM_SESSION_ID,
           "target_date": target_date, "slot": slot, "location": location or "home"}
    if gym_id:
        add["gym_id"] = gym_id
    events.append(add)
    prev_plan = (state.get("week_plans") or {}).get(
        (datetime.strptime(str(plan.get("start_date"))[:10], "%Y-%m-%d").date() - timedelta(days=7)).isoformat())
    prev_days = ((prev_plan or {}).get("weeks") or [{}])[0].get("days") if prev_plan else None
    try:
        updated = apply_events(
            deepcopy(plan), events,
            availability=deepcopy(state.get("availability")),
            planning_prefs=deepcopy(state.get("planning_prefs")),
            gyms=deepcopy((state.get("equipment") or {}).get("gyms")),
            custom_sessions=pool,
            prev_days=deepcopy(prev_days),  # A294: same seed as /events
            today=str(today)[:10] if today else None,  # A294 review: same frozen past as /events
            home_equipment=deepcopy((state.get("equipment") or {}).get("home")),  # B414: as /events
        )
    except ValueError as exc:
        result["error"] = f"il replanner rifiuterebbe gli eventi: {exc}"
        return result

    after = _day_sessions(updated)
    for (d, sl), s in sorted(before.items()):
        if (d, sl) == (target_date, slot) and replace:
            continue
        new = after.get((d, sl))
        if new is not None and new.get("session_id") == s.get("session_id"):
            continue
        keys = ac.key_matches(s, phase_id)
        result["downgrades"].append({
            "date": d, "slot": sl, "from": s.get("session_id"),
            "to": (new or {}).get("session_id"), "key": keys,
        })
    placed = after.get((target_date, slot))
    result["ok"] = placed is not None and placed.get("session_id") == f"custom_{SIM_SESSION_ID}"
    result["placed_tags"] = (placed or {}).get("tags")
    result["resolved_exercises"] = [
        {k: e.get(k) for k in ("exercise_id", "sets", "reps", "work_seconds", "load_kg", "load_source",
                               "suggested_external_load_kg", "suggested_total_load_kg", "stored_load_kg",
                               "anchored")}
        for e in resolve_custom_exercises(state, cs["exercises"], target_date)
    ]
    # A294: the key-session view of the same insertion (what the app's dry run
    # shows before adding a custom): key_removed / key_replaced / pre-test /
    # finger-gap conflicts.
    try:
        from backend.engine.key_sessions_v1 import check_insertion

        chk = check_insertion(state, today or target_date, plan=plan, events=events, custom_sessions=pool,
                              archived_weeks=archived_weeks, outdoor_rows=outdoor_rows)
        result["key_conflicts"] = chk["key_conflicts"]
        # A301: the guards are alerts — what the insertion adds to them, with
        # the key sessions they touch (flagged session or the other side).
        alerts = []
        for w in chk.get("added_guard_warnings") or []:
            # The key sessions it touches — never the inserted draft itself.
            refs = [(w.get("date"), w.get("slot"))] + [(x.get("date"), x.get("slot")) for x in w.get("with") or []]
            keys = sorted({k for r in refs if r != (target_date, slot)
                           for k in ac.key_matches(after.get(r) or {}, phase_id)})
            # B414 (INBOX-2026-11-02-d): WHICH session holds each key — the
            # flagged one or one of the «with» (the line used to print the
            # other session's key right after the draft's id).
            key_refs = [{"date": r[0], "slot": r[1], "session_id": (after.get(r) or {}).get("session_id"), "key": k}
                        for r in dict.fromkeys(refs) if r != (target_date, slot)
                        for k in ac.key_matches(after.get(r) or {}, phase_id)]
            alerts.append({**w, "key": keys, "key_refs": key_refs})
        result["guard_alerts"] = alerts
    except Exception as exc:  # pragma: no cover - the simulation must still print
        result["key_conflicts"] = []
        result["guard_alerts"] = []
        result["warnings"].append(f"controllo sessioni chiave non riuscito: {exc}")
    if any(dg["key"] for dg in result["downgrades"]):
        result["warnings"].append("una sessione CHIAVE verrebbe declassata: cambia giorno o contenuto")
    if any(a["key"] for a in result.get("guard_alerts") or []):
        result["warnings"].append(
            "una guardia scatterebbe su una sessione CHIAVE (solo alert, nulla viene declassato): "
            "cambia giorno o contenuto"
        )
    if any(r["key"] for r in result["removed"]):
        result["warnings"].append("--replace toglierebbe una sessione CHIAVE")
    if any(r.get("retest_axes") for r in result["removed"]):
        # A320: removing a policy test is a decline of it for the week.
        result["warnings"].append(
            "--replace toglierebbe un TEST della retest policy: vale come rifiuto del test per la settimana "
            "(non torna in un altro giorno, A320). Un test si rifiuta o si rinvia solo con "
            "POST /api/retest/decline (dry run, OK di Daniele, scrittura): cambia slot o giorno"
        )
    result["warnings"].append(
        "la simulazione riproduce /api/replanner/events (con prev_days dal 2026-10, A294); "
        "quick-add e override seguono percorsi diversi"
    )
    return result


def _play_line(e: Dict[str, Any]) -> str:
    """The load the player will prescribe for THIS draft's scheme, with the
    calculation note the command asks to copy into the line's ``notes``."""
    scheme = f"{e.get('sets')}×{e.get('reps') or (str(e.get('work_seconds')) + 's')}"
    line = f"  carico al play: {e['exercise_id']} {scheme} load_kg {e.get('load_kg')} ({e['load_source']})"
    an = e.get("anchored") or {}
    if e.get("load_source") == "anchored" and an:
        off = an.get("official") or {}
        ref = off.get("one_rm") or off.get("total")
        ref_lbl = "1RM" if off.get("one_rm") else "massimale"
        pct = an.get("pct_of_official")
        ext = e.get("suggested_external_load_kg")
        # B413: no re-entry factor on the load any more — the note names no «rientro».
        line += (f" → nota: «{'+' if (ext or 0) >= 0 else ''}{ext} kg (totale {e.get('suggested_total_load_kg')}) "
                 f"= {round(pct * 100) if pct else '—'}% di {ref} kg {ref_lbl}, test {off.get('date')}»")
    return line


def _alert_keys(a: Dict[str, Any]) -> str:
    """B414 (INBOX-2026-11-02-d): the keys of an ALERT line, each one attributed.
    A key of the flagged session reads «— CHIAVE x» (A293, unchanged); a key of
    a session of the «with» reads «— tocca CHIAVE x (data session_id)»."""
    refs = a.get("key_refs")
    if refs is None:  # an alert built before B414
        return f" — CHIAVE {','.join(a['key'])}" if a.get("key") else ""
    own = sorted({r["key"] for r in refs if (r["date"], r["slot"]) == (a.get("date"), a.get("slot"))})
    out = f" — CHIAVE {','.join(own)}" if own else ""
    for r in refs:
        if (r["date"], r["slot"]) != (a.get("date"), a.get("slot")):
            out += f" — tocca CHIAVE {r['key']} ({r['date']} {r['session_id']})"
    return out


def render_simulation(sim: Dict[str, Any]) -> str:
    L = [f"=== Simulazione: custom il {sim['target_date']} ({sim['slot']}) — nessuna scrittura ==="]
    if sim.get("error"):
        L.append(f"  ERRORE: {sim['error']}")
    else:
        L.append(f"  inserita: {'sì' if sim.get('ok') else 'NO'}; tag derivati {sim.get('custom_tags')} "
                 f"intensità {sim.get('custom_intensity')}")
        for r in sim.get("removed") or []:
            L.append(f"  rimossa (--replace): {r['date']} {r['slot']} {r['session_id']}"
                     + (f" — CHIAVE {','.join(r['key'])}" if r["key"] else "")
                     + (f" — TEST retest {','.join(r['retest_axes'])} (rifiuto della settimana)"
                        if r.get("retest_axes") else ""))
        if not sim.get("downgrades"):
            L.append("  nessuna altra sessione cambiata (A301: le guardie sono solo alert)")
        for dg in sim.get("downgrades") or []:
            L.append(f"  {dg['date']} {dg['slot']}: {dg['from']} → {dg['to'] or 'rimossa'}"
                     + (f" — CHIAVE {','.join(dg['key'])}" if dg["key"] else ""))
        for c in sim.get("key_conflicts") or []:
            L.append(f"  CHIAVE [{c.get('code')}] {c.get('message')}")
        for a in sim.get("guard_alerts") or []:
            L.append(f"  ALERT [{a.get('code')}] {a.get('date')} {a.get('slot')}: {a.get('session_id')}"
                     + _alert_keys(a) + f" — {a.get('message')}")
        for e in sim.get("resolved_exercises") or []:
            if e.get("load_source"):
                L.append(_play_line(e))
    for w in sim.get("warnings") or []:
        L.append(f"  avviso: {w}")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Contesto atleta in sola lettura (A293).")
    p.add_argument("--user-id", default=DEFAULT_USER_ID)
    p.add_argument("--date", help="giorno del contesto (YYYY-MM-DD, default oggi)")
    p.add_argument("--state-file", help="leggi lo stato da un file JSON invece che live")
    p.add_argument("--archive-file", help="settimane archiviate (con --state-file)")
    p.add_argument("--outdoor-file", help="righe outdoor_logs (con --state-file)")
    p.add_argument("--json", action="store_true", help="stampa il contesto in JSON")
    p.add_argument("--simulate", help="bozza di custom session (JSON) da simulare")
    p.add_argument("--target-date", help="giorno dell'inserimento simulato")
    p.add_argument("--slot", default="evening", help="slot dell'inserimento simulato")
    p.add_argument("--replace", action="store_true", help="simula remove_session dello slot occupato")
    p.add_argument("--location", help="location della custom simulata (default home)")
    p.add_argument("--gym-id", help="gym_id della custom simulata")
    p.add_argument("--reduced-week", action="store_true",
                   help="A328 (b): l'atleta chiede una settimana ridotta (solo avviso, non scrive niente)")
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    try:
        today = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else date.today()
    except ValueError:
        print("--date deve essere YYYY-MM-DD", file=sys.stderr)
        return EXIT_ERROR
    if args.simulate and not args.target_date:
        print("--simulate richiede --target-date", file=sys.stderr)
        return EXIT_ERROR

    try:
        data = (load_from_files(args.state_file, args.archive_file, args.outdoor_file)
                if args.state_file else fetch_live(args.user_id, today))
    except Exception as exc:
        print(f"Lettura fallita: {exc}", file=sys.stderr)
        return EXIT_ERROR
    # B387: the blob may store current_week_plan as a pointer (state_codec).
    state = state_codec.unpack(data.get("state"))
    if not state:
        print(f"Nessuno stato per l'utente {args.user_id}", file=sys.stderr)
        return EXIT_NO_STATE

    ctx = ac.build_athlete_context(state, today, archived_weeks=data.get("archived_weeks"),
                                   outdoor_rows=data.get("outdoor_rows"),
                                   reduced_week_request=bool(args.reduced_week))
    attach_recovery(ctx, today)
    sim = None
    if args.simulate:
        sim = simulate(state, _read_json(args.simulate) or {}, args.target_date, args.slot,
                       replace=args.replace, location=args.location, gym_id=args.gym_id,
                       archived_weeks=data.get("archived_weeks"), outdoor_rows=data.get("outdoor_rows"),
                       today=str(today))
    if args.json:
        payload: Dict[str, Any] = {"context": ctx, "source": {"updated_at": data.get("updated_at"),
                                                               "file": args.state_file}}
        if sim is not None:
            payload["simulation"] = sim
        print(json.dumps(payload, ensure_ascii=False, indent=1, default=str))
    else:
        sys.stdout.write(ac.render_text(ctx, plan_notes=plan_notes(),
                                        source_line=_age_line(data.get("updated_at")),
                                        state=state, outdoor_rows=data.get("outdoor_rows")))
        if sim is not None:
            sys.stdout.write("\n" + render_simulation(sim))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())

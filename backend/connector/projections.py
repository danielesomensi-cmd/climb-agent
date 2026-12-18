"""A340 — compact views of the app's answers (R7). Pure functions.

An endpoint answers the app with up to 270 KB; a tool answers the model with at
most :data:`MAX_CHARS`. Empty fields are left out. Nothing is computed here that
the engine did not say.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from backend.connector.config import APP_URL
from backend.connector.context import Account

MAX_CHARS = 6000
OPEN = (None, "planned")  # a session that can still change
#: Nothing new goes in the afternoon, but older custom sessions are there.
_SLOT_ORDER = {"morning": 0, "lunch": 1, "afternoon": 2, "evening": 3}


def dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def render(obj: Mapping[str, Any], *, cut: Sequence[str] = ()) -> str:
    """JSON within the budget. Over it, the lists named in *cut* lose items
    from the end, in that order, and the answer says ``truncated``."""
    text = dump(obj)
    if len(text) <= MAX_CHARS:
        return text
    short = {**obj, "truncated": True}
    for key in cut:
        items = list(short.get(key) or [])
        while items and len(text := dump({**short, key: items})) > MAX_CHARS:
            items.pop()
        short[key] = items
        if len(text := dump(short)) <= MAX_CHARS:
            return text
    return text[:MAX_CHARS]


def compact(d: Mapping[str, Any]) -> Dict[str, Any]:
    """Without the empty fields. A zero is a value and stays."""
    return {k: v for k, v in d.items() if not (v is None or v is False or v in ("", [], {}))}


def clip(text: Any, limit: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


# --------------------------------------------------------------------------- #
# Plan
# --------------------------------------------------------------------------- #

def plan_days(plan: Optional[Mapping[str, Any]]) -> List[dict]:
    return [d for w in (plan or {}).get("weeks") or [] for d in w.get("days") or []]


def session_ref(s: Mapping[str, Any]) -> str:
    """The id a tool names the session by. A skipped one keeps the id it had
    before the skip, not the id of the stand-in the engine puts there."""
    return str((s.get("skipped_session_id") if s.get("status") == "skipped" else None) or s.get("session_id") or "")


def name_of(session_id: Any, account: Account) -> str:
    from backend.engine.report_engine import _name_for_id

    return _name_for_id(str(session_id or ""), account.custom_names)


def session_name(s: Mapping[str, Any], account: Account) -> str:
    from backend.engine.report_engine import _plain_session_name

    if s.get("status") != "skipped":
        return _plain_session_name(s, account.custom_names)
    if s.get("skipped_original"):
        return _plain_session_name(s["skipped_original"], account.custom_names)
    return name_of(session_ref(s), account)


def place_name(s: Mapping[str, Any], account: Account) -> Optional[str]:
    place = account.places.get(s.get("gym_id") or "")
    return place.name if place else s.get("location")


def _minutes(s: Mapping[str, Any]) -> Optional[int]:
    if s.get("session_duration_seconds"):
        return round(s["session_duration_seconds"] / 60)
    resolved = (s.get("resolved") or {}).get("session") or {}
    return s.get("target_duration_min") or resolved.get("target_duration_min")


def session_head(s: Mapping[str, Any], account: Account, *, past: bool) -> Dict[str, Any]:
    source = (s.get("skipped_original") if s.get("status") == "skipped" else None) or s
    tags = (s.get("skipped_tags") if s.get("status") == "skipped" else None) or source.get("tags") or {}
    return compact({
        "slot": s.get("slot"),
        "session_ref": session_ref(s),
        "name": session_name(s, account),
        # Planned for a day that is over: nobody said whether it was done.
        "status": "not_logged" if past and s.get("status") in OPEN else s.get("status") or "planned",
        "custom": bool(source.get("is_custom")),
        "minutes": _minutes(source),
        "hard": bool(tags.get("hard")),
        "finger": bool(tags.get("finger")),
        "place": place_name(source, account),
    })


def day_lines(day: Mapping[str, Any], account: Account) -> List[str]:
    """One line for everything of the day: what a before/after shows."""
    from backend.engine.other_activity_v1 import normalize_other_activities

    out = []
    for s in sorted(day.get("sessions") or [], key=lambda s: _SLOT_ORDER.get(s.get("slot"), 9)):
        place = place_name((s.get("skipped_original") if s.get("status") == "skipped" else None) or s, account)
        out.append(f"{s.get('slot')}: {session_name(s, account)} [{s.get('status') or 'planned'}"
                   + (f", {place}]" if place else "]"))
    if d := _outdoor(day):
        out.append(f"{d.get('slot') or 'day'}: outdoor climbing{', ' + d['spot'] if d.get('spot') else ''} "
                   f"[{d['status']}]")
    return out + [f"{a.get('slot') or 'day'}: {a.get('name') or 'other activity'}"
                  for a in normalize_other_activities(dict(day))]


def _outdoor(day: Mapping[str, Any]) -> Dict[str, Any]:
    if not (day.get("outdoor_slot") or day.get("outdoor_spot_name")):
        return {}
    return compact({"spot": day.get("outdoor_spot_name"), "discipline": day.get("outdoor_discipline"),
                    "slot": day.get("outdoor_slot"), "status": day.get("outdoor_session_status") or "planned"})


def changed_days(before: Mapping[str, Any], after: Mapping[str, Any], account: Account) -> List[dict]:
    new = {d.get("date"): day_lines(d, account) for d in plan_days(after)}
    out = []
    for d in plan_days(before):
        old = day_lines(d, account)
        if new.get(d.get("date")) != old:
            out.append({"date": d.get("date"), "before": old, "after": new.get(d.get("date")) or []})
    return out


def messages(warnings: Optional[Iterable[Mapping[str, Any]]], limit: int = 240) -> List[str]:
    return list(dict.fromkeys(clip(w.get("message"), limit) for w in warnings or [] if w.get("message")))


def week(answer: Mapping[str, Any], account: Account, today: str) -> str:
    from backend.engine.key_sessions_v1 import key_status_text
    from backend.engine.other_activity_v1 import normalize_other_activities

    plan = answer["week_plan"]
    days = []
    for d in plan_days(plan):
        days.append(compact({
            "date": d.get("date"), "day": str(d.get("weekday") or "")[:3],
            "sessions": [session_head(s, account, past=str(d.get("date")) < today) for s in d.get("sessions") or []],
            "outdoor": _outdoor(d),
            "other_activities": [compact({k: a.get(k) for k in ("name", "slot", "status")})
                                 for a in normalize_other_activities(d)],
        }))
    return render(compact({
        "today": today, "start_date": plan.get("start_date"), "cycle_week": answer.get("week_num"),
        "phase": answer.get("phase_id"), "paused": account.paused, "days": days,
        "key_sessions": key_status_text(answer.get("key_status")),
        "warnings": messages(list(answer.get("guard_warnings") or []) + list(answer.get("week_guard_warnings") or [])),
        "plan_not_updated": bool(answer.get("regeneration_failed")),
        "app_url": f"{APP_URL}/week",
    }), cut=("warnings", "days"))


# --------------------------------------------------------------------------- #
# One session
# --------------------------------------------------------------------------- #

def exercise_rows(s: Mapping[str, Any]) -> List[dict]:
    """The exercises in the order the app shows them: a custom session carries
    its own, an engine session the resolved ones."""
    source = (s.get("skipped_original") if s.get("status") == "skipped" else None) or s
    resolved = ((source.get("resolved") or {}).get("resolved_session") or {}).get("exercise_instances")
    return list(source.get("exercises") or resolved or [])


def _num(v: Any) -> Any:
    return int(v) if isinstance(v, float) and v == int(v) else v


def _dose(p: Mapping[str, Any]) -> str:
    sets, reps, work = p.get("sets") or 1, p.get("reps"), p.get("work_seconds")
    if not reps and not work:
        return f"{sets} sets"
    if reps:
        return f"{sets} x {reps}" + (f" x {work} s" if work else "")
    return f"{sets} x " + (f"{work} s" if work < 180 else f"{_num(round(work / 60, 1))} min")


_PER_UNIT = {"per_dumbbell": " per dumbbell"}


def _load(row: Mapping[str, Any]) -> Optional[str]:
    """``"+32 kg (110 kg with bodyweight)"`` for a weight added to the body,
    ``"78 kg"`` for a barbell or a machine."""
    g = row.get("suggested") or {}
    for value in (g.get("suggested_external_load_kg"), row.get("suggested_external_load_kg"), row.get("load_kg"),
                  (row.get("prescription") or {}).get("load_kg")):
        if value is not None:
            if not value:
                return None
            total = g.get("suggested_total_load_kg")
            if total:
                return f"{_num(value):+} kg ({_num(total)} kg with bodyweight)"
            return f"{_num(value)} kg" + _PER_UNIT.get(row.get("load_unit") or g.get("load_unit"), "")
    return None


def exercise_grade(row: Mapping[str, Any]) -> Optional[str]:
    g = row.get("suggested") or {}
    target = g.get("suggested_boulder_target")
    if isinstance(target, Mapping):
        target = target.get("target_grade") or target.get("grade")
    return target or g.get("suggested_grade") or row.get("target_grade")


def exercise_note(row: Mapping[str, Any]) -> str:
    own = row.get("session_note") or ((row.get("overrides") or {}).get("notes") or {}).get("value")
    return str(own or (row.get("prescription") or row).get("notes") or "")


def _exercise(n: int, row: Mapping[str, Any], actual: Optional[Mapping[str, Any]],
              labels: Mapping[str, Any], note_chars: int) -> Dict[str, Any]:
    p = row.get("prescription") or row
    done = None
    if actual is not None:
        done = compact({
            "completed": None if actual.get("completed", True) else "no",
            "sets": actual.get("completed_sets"), "kg": actual.get("used_external_load_kg"),
            "grade": actual.get("used_grade"),
            "felt": actual.get("feedback_label") or labels.get(row.get("exercise_id")),
            "athlete_note": clip(actual.get("notes"), note_chars),
        })
    return compact({
        "position": n, "exercise_id": row.get("exercise_id"), "name": row.get("name"), "dose": _dose(p),
        "load": _load(row), "grade": exercise_grade(row), "rest_s": p.get("rest_between_sets_seconds"),
        "note": clip(exercise_note(row), note_chars), "done": done,
    })


def session(date: str, s: Mapping[str, Any], account: Account, today: str) -> str:
    rows, labels = exercise_rows(s), s.get("exercise_feedback") or {}

    def build(note_chars: int) -> Dict[str, Any]:
        actual, out = list(s.get("actual_exercises") or []), []
        for n, row in enumerate(rows, 1):
            mine = next((a for a in actual if a.get("exercise_id") == row.get("exercise_id")), None)
            if mine is not None:
                actual.remove(mine)
            out.append(_exercise(n, row, mine, labels, note_chars))
        return compact({"date": date, **session_head(s, account, past=date < today), "feedback": s.get("feedback_summary"),
                        "exercises": out, "app_url": f"{APP_URL}/today"})

    for note_chars in (240, 120, 60):
        obj = build(note_chars)
        if len(dump(obj)) <= MAX_CHARS:
            break
    return render(obj, cut=("exercises",))


# --------------------------------------------------------------------------- #
# History
# --------------------------------------------------------------------------- #

def history(reports: Iterable[Mapping[str, Any]], outdoor: Iterable[Mapping[str, Any]], account: Account, *,
            since: str, today: str) -> str:
    """Newest first, so a cut drops the oldest days."""
    from backend.engine.outdoor_attempt import route_lead_sent
    from backend.engine.report_engine import _higher_grade

    days = []
    for d in (d for r in reports for d in r.get("days") or []):
        if not since <= d["date"] <= today:
            continue
        sessions = d.get("sessions") or []
        row = compact({
            "date": d["date"],
            "done": [compact({"name": s.get("name"), "slot": s.get("slot"),
                              "load_score": s.get("estimated_load_score"),
                              "felt": account.felt.get((d["date"], str(s.get("session_id"))))})
                     for s in sessions if s.get("status") == "done"],
            "skipped": [s.get("name") for s in sessions if s.get("status") == "skipped"],
            "not_logged": [s.get("name") for s in sessions
                           if s.get("status") not in ("done", "skipped") and d["date"] < today],
            "free_climbing": [compact({"surface": f.get("surface"), "climbs": f.get("total_climbs"),
                                       "top": f.get("max_grade_sent"), "load_score": f.get("load_score")})
                              for f in d.get("free_sessions") or []],
            "other": [compact({"name": a.get("name"), "status": a.get("status"), "load_score": a.get("load")})
                      for a in d.get("other_activities") or []],
        })
        if len(row) > 1:
            days.append(row)
    crags = []
    for s in outdoor:
        if not since <= str(s.get("date")) <= today:
            continue
        routes, top = s.get("routes") or [], None
        sent = [r for r in routes if route_lead_sent(r)]
        for r in sent:
            top = _higher_grade(top, r.get("grade"))
        crags.append(compact({"date": s.get("date"), "crag": s.get("spot_name"), "discipline": s.get("discipline"),
                              "routes": len(routes), "sent_on_lead": len(sent), "top_sent": top,
                              "load_score": s.get("load_score")}))
    return render({
        "from": since, "to": today,
        "days": sorted(days, key=lambda r: r["date"], reverse=True),
        "outdoor": sorted(crags, key=lambda r: str(r.get("date")), reverse=True),
        "app_url": f"{APP_URL}/week",
    }, cut=("days", "outdoor"))


# --------------------------------------------------------------------------- #
# Suggestions
# --------------------------------------------------------------------------- #

def suggestions(date: str, rows: List[dict], free_slots: List[str], limits: List[str]) -> str:
    return render({"date": date, "free_slots": free_slots, **compact({"recovery_limits": limits}), "sessions": rows,
                   "app_url": f"{APP_URL}/week"}, cut=("sessions",))

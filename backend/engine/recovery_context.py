"""A331 — recovery view for the athlete context CLI (information and alert only).

Pure and deterministic: rows in, a dict out. No file, network or state access
here — ``scripts/athlete_context.py`` reads the files (a local, private
health-vault checkout) and hands the rows over.

PRIVACY. climb-agent is a public repository; the data this module reads is
health data from a private one. So:

- nothing here is wired into ``build_athlete_context`` — the context the API
  and the in-app coach build never carries a ``recovery`` key, and no LLM
  prompt renderer reads one (``test_a331_recovery_context.py`` pins both);
- no value, fixture or log of real data belongs in this repo: tests use
  synthetic rows only.

SCOPE. This never changes a plan. The deterministic engine (planner,
replanner, progression, closed loop) does not import this module; the output
is a section of text plus one advisory for whoever composes a custom session.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

#: The section is "not available" when the newest row is older than this.
MAX_AGE_D = 3
#: Nights shown, and the length of the "below the band" streak that alerts.
NIGHTS = 3
#: Completion notes of the daily log are read this many days back (48 h).
LOG_LOOKBACK_D = 2
#: At most this many note titles are shown.
LOG_TITLES_MAX = 6

#: ENGINEERING CONSTANT (design choice, no published source): the athlete's own
#: working thresholds for overnight HRV, taken from his health-vault protocol.
#: >= 45 ms an intense session is fine, 40-44 volume or technique only, < 40
#: easy or rest. Used for the reading line only — the alert rule below is the
#: personal band plus readiness, not these numbers.
HRV_INTENSE_MIN_MS = 45.0
HRV_VOLUME_MIN_MS = 40.0

#: Garmin Training Readiness levels that count as "low" (POOR is the level
#: below LOW on Garmin's scale: POOR < LOW < MODERATE < HIGH < PRIME).
LOW_READINESS = frozenset({"LOW", "POOR"})

#: ENGINEERING CONSTANT (design choice): words in a completion-note TITLE that
#: mean "illness, or a drug that confounds HR and HRV". Matched as lowercase
#: substrings of the title only — the body of the note is never read.
ILLNESS_KEYWORDS = (
    "raffreddore", "febbre", "influenza", "malattia", "malato", "ammalat", "sintom",
    "tosse", "mal di gola", "virus", "covid", "gastro", "nausea", "vomit",
    "antibiotic", "decongestionant", "antistaminic", "ibuprofen", "paracetamol",
    "tachipirina", "cortison", "farmac",
)

ALERT_CODE = "RECOVERY_LOW"
ALERT_TEXT = "recupero basso: oggi niente dita-hard né limit; proponi tecnica leggera o riposo"

_DAY_HEADING = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\b")
_NOTE_HEADING = re.compile(r"^###\s+.*?Completamento\s*[—–-]\s*(.+?)\s*$")


def _day(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value).strip()[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        text = str(value).strip()
        return float(text) if text else None
    except (TypeError, ValueError):
        return None


def _fmt(value: Optional[float]) -> str:
    if value is None:
        return "—"
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def hrv_position(hrv: Optional[float], low: Optional[float], high: Optional[float]) -> Optional[str]:
    """``below`` / ``in`` / ``above`` the personal band; None when it can't be said.

    A night without an HRV reading is None, never ``below``: a missing
    measurement is not a low one."""
    if hrv is None or low is None:
        return None
    if hrv < low:
        return "below"
    if high is not None and hrv > high:
        return "above"
    return "in"


def hrv_zone(hrv: Optional[float]) -> Optional[str]:
    """``intense`` / ``volume`` / ``easy`` by the working thresholds (see above)."""
    if hrv is None:
        return None
    if hrv >= HRV_INTENSE_MIN_MS:
        return "intense"
    if hrv >= HRV_VOLUME_MIN_MS:
        return "volume"
    return "easy"


def is_illness_title(title: str) -> bool:
    low = (title or "").lower()
    return any(k in low for k in ILLNESS_KEYWORDS)


def completion_titles(markdown: str, today: Any, *, lookback_d: int = LOG_LOOKBACK_D) -> List[Dict[str, Any]]:
    """TITLES of the completion notes in the last ``lookback_d`` days of the log.

    A note belongs to the day section (``## YYYY-MM-DD``) it sits under. Only
    the heading line is kept — the text under it is never returned."""
    td = _day(today)
    if td is None or not isinstance(markdown, str):
        return []
    floor = td - timedelta(days=lookback_d)
    out: List[Dict[str, Any]] = []
    current: Optional[date] = None
    for line in markdown.splitlines():
        m = _DAY_HEADING.match(line)
        if m:
            current = _day(m.group(1))
            continue
        if current is None or not (floor <= current <= td):
            continue
        n = _NOTE_HEADING.match(line)
        if n:
            title = n.group(1)
            out.append({"date": current.isoformat(), "title": title, "illness": is_illness_title(title)})
    return out[-LOG_TITLES_MAX:]


def _night(row: Mapping[str, Any], d: date) -> Dict[str, Any]:
    hrv = _num(row.get("hrv_overnight"))
    low = _num(row.get("hrv_baseline_low"))
    high = _num(row.get("hrv_baseline_high"))
    seconds = _num(row.get("sleep_seconds"))
    level = str(row.get("readiness_level") or "").strip().upper() or None
    return {
        "date": d.isoformat(),
        "sleep_score": _num(row.get("sleep_score")),
        "sleep_minutes": int(round(seconds / 60.0)) if seconds else None,
        "hrv_overnight": hrv,
        "hrv_baseline_low": low,
        "hrv_baseline_high": high,
        "hrv_position": hrv_position(hrv, low, high),
        "hrv_zone": hrv_zone(hrv),
        "rhr": _num(row.get("rhr")),
        "readiness_level": level,
    }


def _below_streak(nights: Sequence[Mapping[str, Any]]) -> bool:
    """The last ``NIGHTS`` nights are consecutive days and all below the band."""
    if len(nights) < NIGHTS:
        return False
    last = list(nights)[-NIGHTS:]
    days = [_day(n["date"]) for n in last]
    consecutive = all(days[i + 1] - days[i] == timedelta(days=1) for i in range(NIGHTS - 1))  # type: ignore[operator]
    return consecutive and all(n.get("hrv_position") == "below" for n in last)


def build_recovery(
    rows: Optional[Iterable[Mapping[str, Any]]],
    today: Any,
    *,
    log_titles: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """The recovery section on ``today``, or None when the data is not usable.

    ``rows``: daily rows keyed by ``date`` (the row of day D is the night
    D-1 → D). Rows after ``today`` are ignored, so a context asked for a past
    day never reads the future. None when there is no row, or the newest one
    is more than ``MAX_AGE_D`` days old."""
    td = _day(today)
    if td is None:
        return None
    dated = []
    for r in rows or []:
        if not isinstance(r, Mapping):
            continue
        d = _day(r.get("date"))
        if d is not None and d <= td:
            dated.append((d, r))
    if not dated:
        return None
    dated.sort(key=lambda x: x[0])
    last_day = dated[-1][0]
    age = (td - last_day).days
    if age > MAX_AGE_D:
        return None

    nights = [_night(r, d) for d, r in dated[-NIGHTS:]]
    latest = nights[-1]
    titles = [dict(t) for t in (log_titles or [])]

    reasons: List[str] = []
    if latest["hrv_position"] == "below" and latest["readiness_level"] in LOW_READINESS:
        reasons.append("hrv_below_band_and_low_readiness")
    if any(t.get("illness") for t in titles):
        reasons.append("illness_reported")
    streak = _below_streak(nights)
    if streak:
        reasons.append("hrv_below_band_streak")

    alerts: List[Dict[str, Any]] = []
    if reasons:
        why = []
        if "hrv_below_band_and_low_readiness" in reasons:
            why.append(f"HRV sotto la banda e readiness {latest['readiness_level']} ({latest['date']})")
        if "illness_reported" in reasons:
            why.append("malattia o farmaci riferiti nelle ultime 48 h")
        message = ALERT_TEXT + " — " + "; ".join(why) if why else ALERT_TEXT
        if streak:
            message += f" — pattern {NIGHTS}+ giorni (HRV sotto la banda {NIGHTS} notti di fila)"
        alerts.append({"code": ALERT_CODE, "message": message, "reasons": reasons})

    return {
        "source": "garmin_daily.csv",
        "as_of": td.isoformat(),
        "last_date": last_day.isoformat(),
        "age_days": age,
        "nights": nights,
        "log_titles": titles,
        "alerts": alerts,
        "constants": {
            "max_age_d": MAX_AGE_D,
            "hrv_intense_min_ms": HRV_INTENSE_MIN_MS,
            "hrv_volume_min_ms": HRV_VOLUME_MIN_MS,
            "low_readiness": sorted(LOW_READINESS),
        },
    }


_POSITION_IT = {"below": "SOTTO la banda", "in": "in banda", "above": "sopra la banda"}
_ZONE_IT = {"intense": "seduta intensa ok", "volume": "solo volume o tecnica", "easy": "facile o riposo"}


def _night_line(n: Mapping[str, Any]) -> str:
    minutes = n.get("sleep_minutes")
    dur = f"{minutes // 60}h{minutes % 60:02d}" if isinstance(minutes, int) else "—"
    if n.get("hrv_overnight") is None:
        hrv = "HRV —"
    else:
        band = f"banda {_fmt(n.get('hrv_baseline_low'))}–{_fmt(n.get('hrv_baseline_high'))}"
        bits = [b for b in (_POSITION_IT.get(n.get("hrv_position") or ""),
                            _ZONE_IT.get(n.get("hrv_zone") or "")) if b]
        hrv = f"HRV {_fmt(n['hrv_overnight'])} ms ({band}: {', '.join(bits)})"
    return (f"  {n['date']}: sonno {_fmt(n.get('sleep_score'))} ({dur}) · {hrv} · "
            f"RHR {_fmt(n.get('rhr'))} · readiness {n.get('readiness_level') or '—'}")


def render_recovery(recovery: Optional[Mapping[str, Any]]) -> List[str]:
    """Italian lines of the «Recupero (Garmin)» section (None → not available)."""
    L = ["## Recupero (Garmin) — solo informazione, il motore non lo usa"]
    if not recovery:
        L.append("  dato non disponibile")
        return L
    age = recovery.get("age_days") or 0
    if age:
        L.append(f"  ultimo dato: {recovery.get('last_date')} ({age} gg fa)")
    for n in recovery.get("nights") or []:
        L.append(_night_line(n))
    L.append(f"  Soglie HRV (ENGINEERING CONSTANT): ≥{_fmt(HRV_INTENSE_MIN_MS)} ms intensa · "
             f"{_fmt(HRV_VOLUME_MIN_MS)}–{_fmt(HRV_INTENSE_MIN_MS - 1)} volume/tecnica · "
             f"<{_fmt(HRV_VOLUME_MIN_MS)} facile o riposo")
    for t in recovery.get("log_titles") or []:
        mark = " [sintomi/farmaci]" if t.get("illness") else ""
        L.append(f"  Nota {t.get('date')}: «{t.get('title')}»{mark}")
    for a in recovery.get("alerts") or []:
        L.append(f"  AVVISO: {a.get('message')}")
    return L

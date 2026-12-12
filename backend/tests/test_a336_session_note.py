"""A336 (D289-4) — the row's own note of a custom session reaches the player apart.

A custom row's ``notes`` is either the coach's / athlete's text (the measurable
target of a technique or try-hard block, A293) or the catalog default that the
read fills in when the row has none (``_enrich_exercise_display``). The player
could not tell them apart, so the target sat in grey italic inside "How to".
The read now adds ``session_note`` — only for a note that is not the catalog
default — on GET /api/week (unplayed custom slots) and GET custom ``?date=``.
Read-time only: nothing stored changes, done / skipped slots are untouched.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.api.routers.custom_session import (
    _load_exercises_catalog,
    attach_session_notes,
    own_note_texts,
    session_note_of,
)

client = TestClient(app)

CATALOG = _load_exercises_catalog()
TAC = "three_attempt_comp"
TAC_DEFAULT = CATALOG[TAC]["prescription_defaults"]["notes"]
TARGET = "6 blocchi un grado sopra il flash (7B/7B+), max 3 tentativi"


def _no_default_notes_id() -> str:
    return next(
        ex_id for ex_id, ex in CATALOG.items()
        if not (ex.get("prescription_defaults") or {}).get("notes")
    )


def _own(*texts, ex_id=TAC):
    """D289-fix: the stored template rows that hold *texts* for *ex_id*."""
    return own_note_texts([{"exercise_id": ex_id, "notes": t} for t in texts])


def test_catalog_default_is_not_a_session_note():
    # Even when a (pre-B387) template row stored the default itself.
    own = _own(TAC_DEFAULT)
    assert session_note_of({"exercise_id": TAC, "notes": TAC_DEFAULT}, CATALOG, own) is None
    # Whitespace around the default does not make it the coach's text.
    assert session_note_of({"exercise_id": TAC, "notes": f"  {TAC_DEFAULT}\n"}, CATALOG, own) is None


def test_coach_note_is_the_session_note_trimmed():
    assert session_note_of({"exercise_id": TAC, "notes": f"  {TARGET}  "}, CATALOG, _own(TARGET)) == TARGET
    # D289-fix: no source (no template) → never a session note.
    assert session_note_of({"exercise_id": TAC, "notes": TARGET}, CATALOG) is None


def test_empty_or_missing_notes_give_none():
    for notes in (None, "", "   ", 12):
        assert session_note_of({"exercise_id": TAC, "notes": notes}, CATALOG, _own(TARGET)) is None
    assert session_note_of({"exercise_id": TAC}, CATALOG, _own(TARGET)) is None


def test_note_on_exercise_without_catalog_default_or_unknown_id():
    no_default = _no_default_notes_id()
    assert session_note_of({"exercise_id": no_default, "notes": "x"}, CATALOG, _own("x", ex_id=no_default)) == "x"
    assert session_note_of({"exercise_id": "not_in_catalog", "notes": "y"}, CATALOG,
                           _own("y", ex_id="not_in_catalog")) == "y"


def test_attach_drops_stale_value_and_does_not_mutate_input():
    rows = [
        {"exercise_id": TAC, "notes": TARGET},
        {"exercise_id": TAC, "notes": TAC_DEFAULT, "session_note": "stale"},
        {"exercise_id": TAC, "notes": ""},
    ]
    out = attach_session_notes(rows, CATALOG, [{"exercise_id": TAC, "notes": TARGET}, {"exercise_id": TAC}])
    assert out[0]["session_note"] == TARGET
    assert "session_note" not in out[1]
    assert "session_note" not in out[2]
    # The input rows are not touched (read-time only).
    assert "session_note" not in rows[0]
    assert rows[1]["session_note"] == "stale"
    # `notes` itself is unchanged: other screens keep showing it as before.
    assert [r["notes"] for r in out] == [TARGET, TAC_DEFAULT, ""]


def test_week_read_adds_session_note_to_unplayed_custom_slots_only():
    from backend.api.routers.week import _with_custom_anchored_loads

    noted = {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TARGET}
    default = {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TAC_DEFAULT}
    plan = {"weeks": [{"days": [
        {"date": "2026-12-13", "sessions": [
            {"session_id": "custom_cs_a", "custom_session_id": "cs_a", "is_custom": True, "status": "planned",
             "exercises": [dict(noted), dict(default)]},
            {"session_id": "custom_cs_b", "is_custom": True, "status": "done",
             "exercises": [dict(noted)]},
            {"session_id": "custom_cs_c", "is_custom": True, "status": "skipped",
             "exercises": [dict(noted)]},
        ]},
    ]}]}
    # D289-fix: the template the slot was added from (stored lean, B387).
    state = {"custom_sessions": [{"id": "cs_a", "exercises": [
        {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TARGET},
        {"exercise_id": TAC, "sets": 1, "reps": 6},
    ]}]}
    out = _with_custom_anchored_loads(plan, state)
    sessions = out["weeks"][0]["days"][0]["sessions"]
    assert sessions[0]["exercises"][0]["session_note"] == TARGET
    assert "session_note" not in sessions[0]["exercises"][1]
    # Past sessions are immutable: done / skipped slots come back as stored.
    assert sessions[1]["exercises"] == [noted]
    assert sessions[2]["exercises"] == [noted]
    # The stored plan is untouched.
    assert "session_note" not in plan["weeks"][0]["days"][0]["sessions"][0]["exercises"][0]


def test_get_custom_with_date_carries_session_note():
    client.delete("/api/state")
    r = client.post("/api/custom-session", json={"name": "Try-hard", "exercises": [
        {"exercise_id": TAC, "sets": 1, "reps": 6, "rest_between_reps_seconds": 180, "notes": TARGET},
        {"exercise_id": TAC, "sets": 1, "reps": 6},
    ]})
    assert r.status_code == 201
    sid = r.json()["id"]

    played = client.get(f"/api/custom-session/{sid}?date=2026-12-13").json()["exercises"]
    assert played[0]["session_note"] == TARGET
    assert played[0]["notes"] == TARGET
    # No note of its own: the catalog default fills `notes`, no session note.
    assert "session_note" not in played[1]
    assert played[1]["notes"] == TAC_DEFAULT

    # Without a date (what the builder edits) nothing is added.
    edited = client.get(f"/api/custom-session/{sid}").json()["exercises"]
    assert all("session_note" not in ex for ex in edited)


def test_session_note_is_never_stored():
    client.delete("/api/state")
    r = client.post("/api/custom-session", json={"name": "Try-hard", "exercises": [
        {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TARGET},
    ]})
    sid = r.json()["id"]
    client.get(f"/api/custom-session/{sid}?date=2026-12-13")
    from backend.api import deps

    stored = next(s for s in deps.load_state(None)["custom_sessions"] if s["id"] == sid)
    assert all("session_note" not in ex for ex in stored["exercises"])

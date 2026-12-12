"""D289-fix (review of A336, F1) — a custom row's «Target» comes from a source
that holds only the coach's / athlete's text, never from the row alone.

A week-plan slot of a custom session copies the rows when it is added, with
the catalog default of THAT day filled into ``notes``
(``enrich_custom_sessions_for_play`` → ``add_custom_session``). A336 called a
note the session's own when it differed from the CURRENT catalog default: after
any catalog edit the old default was promoted to the player's emphasised
«Target» box, and the current How-to text went away. Now:

- own text = the same exercise's ``notes`` in the stored template
  (``state.custom_sessions``, lean since B387), and no catalog default,
  current or past (``default_notes_history.json``);
- a note pinned by hand (A334 ``overrides.notes``) is always the session's;
- no template (deleted, a generated body-part session) → no session note.

Read-time only; done / skipped slots are untouched (immutability).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from backend.api.routers import custom_session as cs
from backend.api.routers.custom_session import (
    _load_exercises_catalog,
    attach_session_notes,
    is_catalog_default_note,
    session_note_of,
    template_rows_for_slot,
)
from backend.api.routers.week import _with_custom_anchored_loads

CATALOG = _load_exercises_catalog()
TAC = "three_attempt_comp"
TAC_DEFAULT = CATALOG[TAC]["prescription_defaults"]["notes"]
TARGET = "6 blocchi un grado sopra il flash (7B/7B+), max 3 tentativi"
#: A real default the catalog shipped and later changed (threshold_climbing,
#: before A292 reworded it around the PE anchor).
RETIRED = "Just below onsight grade. Sustained effort. Moderate pump acceptable."
REPO_ROOT = Path(__file__).resolve().parents[2]


def _week(slot: dict, day: str = "2026-12-14") -> dict:
    return {"weeks": [{"days": [{"date": day, "sessions": [slot]}]}]}


def _slot(rows: list, cs_id: str = "cs_a", **over) -> dict:
    slot = {"session_id": f"custom_{cs_id}", "custom_session_id": cs_id, "is_custom": True,
            "status": "planned", "exercises": [dict(r) for r in rows]}
    slot.update(over)
    return slot


def _rows_out(plan: dict, state: dict) -> list:
    return _with_custom_anchored_loads(plan, state)["weeks"][0]["days"][0]["sessions"][0]["exercises"]


# ---------------------------------------------------------------------------
# The bug: a slot holding an older catalog default
# ---------------------------------------------------------------------------


def test_slot_with_an_older_catalog_default_has_no_session_note():
    # The slot copied the default of the day it was added; the catalog has
    # changed the text since. The template (lean) holds no note for the row.
    old_default = "Three attempts per problem, then move on. (catalog text of last month)"
    assert old_default != TAC_DEFAULT
    state = {"custom_sessions": [{"id": "cs_a", "exercises": [{"exercise_id": TAC, "sets": 1, "reps": 6}]}]}
    out = _rows_out(_week(_slot([{"exercise_id": TAC, "sets": 1, "reps": 6, "notes": old_default}])), state)
    assert "session_note" not in out[0]
    # The text itself still reaches the player (under "How to"): notes unchanged.
    assert out[0]["notes"] == old_default


def test_real_retired_default_is_known_even_when_a_template_stored_it():
    # A row saved before B387 kept the default of its save day; the catalog
    # changed that text before the migration, so the template still holds it.
    assert CATALOG["threshold_climbing"]["prescription_defaults"]["notes"] != RETIRED
    assert is_catalog_default_note(RETIRED, "threshold_climbing", CATALOG)
    row = {"exercise_id": "threshold_climbing", "sets": 1, "reps": 4, "notes": RETIRED}
    state = {"custom_sessions": [{"id": "cs_a", "exercises": [dict(row)]}]}
    out = _rows_out(_week(_slot([row])), state)
    assert "session_note" not in out[0]


def test_history_file_matches_the_script_fingerprint():
    spec = importlib.util.spec_from_file_location("dnh", REPO_ROOT / "scripts" / "default_notes_history.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.note_hash(f"  {RETIRED}\n") == cs._note_hash(RETIRED)
    hashes = json.loads(cs.DEFAULT_NOTES_HISTORY_PATH.read_text(encoding="utf-8"))["sha256_16"]
    assert cs._note_hash(RETIRED) in hashes
    assert cs._note_hash(TAC_DEFAULT) in hashes
    assert hashes == sorted(set(hashes))


def test_missing_history_file_still_drops_the_current_default(monkeypatch, tmp_path):
    monkeypatch.setattr(cs, "DEFAULT_NOTES_HISTORY_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(cs, "_DEFAULT_NOTES_HISTORY", None)
    own = cs.own_note_texts([{"exercise_id": TAC, "notes": TAC_DEFAULT}, {"exercise_id": TAC, "notes": TARGET}])
    assert session_note_of({"exercise_id": TAC, "notes": TAC_DEFAULT}, CATALOG, own) is None
    assert session_note_of({"exercise_id": TAC, "notes": TARGET}, CATALOG, own) == TARGET


# ---------------------------------------------------------------------------
# What stays a session note
# ---------------------------------------------------------------------------


def test_template_with_own_note_gives_session_note():
    row = {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TARGET}
    state = {"custom_sessions": [{"id": "cs_a", "exercises": [dict(row), {"exercise_id": TAC, "sets": 1, "reps": 6}]}]}
    # Slot rows as add_custom_session copied them (second row: default filled).
    plan = _week(_slot([row, {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TAC_DEFAULT}]))
    out = _rows_out(plan, state)
    assert out[0]["session_note"] == TARGET
    assert "session_note" not in out[1]
    # Slot id without custom_session_id (older slot): found through custom_<id>.
    plan = _week(_slot([row], custom_session_id=None))
    assert _rows_out(plan, state)[0]["session_note"] == TARGET


def test_note_changed_in_the_template_after_the_add_is_not_guessed():
    # The slot plays its own copy; a text the template no longer holds is not
    # known to be the coach's — it stays under "How to".
    state = {"custom_sessions": [{"id": "cs_a", "exercises": [{"exercise_id": TAC, "notes": "new target"}]}]}
    out = _rows_out(_week(_slot([{"exercise_id": TAC, "notes": "old target"}])), state)
    assert "session_note" not in out[0]


def test_a334_pinned_note_is_a_session_note():
    pinned = {"exercise_id": TAC, "notes": TAC_DEFAULT,
              "overrides": {"notes": {"value": f"  {TARGET} ", "was": TAC_DEFAULT}}}
    # The explicit marker wins, with or without a template.
    assert session_note_of(pinned, CATALOG) == TARGET
    assert attach_session_notes([pinned], CATALOG, [])[0]["session_note"] == TARGET
    # A taken-back pin (no value) is no note.
    unpinned = {"exercise_id": TAC, "notes": TAC_DEFAULT, "overrides": {"notes": {"value": None}}}
    assert session_note_of(unpinned, CATALOG) is None


# ---------------------------------------------------------------------------
# No source → no session note
# ---------------------------------------------------------------------------


def test_deleted_template_or_generated_session_has_no_session_note():
    row = {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TARGET}
    assert template_rows_for_slot({"custom_sessions": []}, _slot([row])) is None
    assert "session_note" not in _rows_out(_week(_slot([row])), {"custom_sessions": []})[0]
    generated = {"session_id": "generated_body_parts_2026-12-14_evening", "build_kind": "body_parts",
                 "is_custom": True, "status": "planned", "exercises": [dict(row)]}
    assert template_rows_for_slot({}, generated) is None
    assert "session_note" not in _rows_out(_week(generated), {"custom_sessions": []})[0]


def test_done_and_skipped_slots_are_returned_as_stored():
    row = {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TARGET}
    state = {"custom_sessions": [{"id": "cs_a", "exercises": [dict(row)]}]}
    for status in ("done", "skipped"):
        plan = _week(_slot([row], status=status))
        assert _rows_out(plan, state) == [row]


@pytest.mark.parametrize("stored_notes", [None, TAC_DEFAULT])
def test_get_custom_with_date_uses_the_stored_rows(stored_notes):
    from fastapi.testclient import TestClient

    from backend.api import deps
    from backend.api.main import app

    client = TestClient(app)
    client.delete("/api/state")
    r = client.post("/api/custom-session", json={"name": "Try-hard", "exercises": [
        {"exercise_id": TAC, "sets": 1, "reps": 6, "notes": TARGET},
        {"exercise_id": TAC, "sets": 1, "reps": 6},
    ]})
    sid = r.json()["id"]
    if stored_notes is not None:
        # A pre-B387 row that kept the default of its save day.
        state = deps.load_state(None)
        for s in state["custom_sessions"]:
            if s["id"] == sid:
                s["exercises"][1]["notes"] = stored_notes
        deps.save_state(state, None)
    played = client.get(f"/api/custom-session/{sid}?date=2026-12-14").json()["exercises"]
    assert played[0]["session_note"] == TARGET
    assert "session_note" not in played[1]


def test_every_current_catalog_default_is_in_the_history():
    # D289-fix review: a commit that adds or changes a catalog default must
    # regenerate the history (`python scripts/default_notes_history.py`) in the
    # same commit, so the default it replaces is already covered.
    hashes = set(json.loads(cs.DEFAULT_NOTES_HISTORY_PATH.read_text(encoding="utf-8"))["sha256_16"])
    missing = sorted(
        ex_id for ex_id, ex in CATALOG.items()
        if ((ex.get("prescription_defaults") or {}).get("notes") or "").strip()
        and cs._note_hash(ex["prescription_defaults"]["notes"]) not in hashes
    )
    assert not missing, f"run scripts/default_notes_history.py — missing defaults: {missing}"

"""Custom session router — CRUD, exercise listing, warmup/cooldown blocks (A205)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.api.deps import (
    REPO_ROOT,
    current_phase_and_week,
    get_user_id,
    load_state,
    require_active_subscription,
    save_state,
)
from backend.api.models import CustomSessionCreateRequest, CustomSessionUpdateRequest
from backend.engine import cardio_log as _cardio_log
from backend.engine.load_units import load_unit_of
from backend.engine.adhoc_prescription import propose_exercise_prescription
from backend.engine.progression_v1 import limit_grade_target
from backend.engine.anchored_load import resolve_custom_exercises
from backend.engine.bw_ladders import family_of
from backend.engine.bw_progression import attach_technique_measures, resolve_custom_ladder_rows
from backend.engine.measured_feedback import attach_measure_fields, measure_kind
from backend.engine.custom_session import compute_custom_session_load, estimate_custom_session_duration


def _current_phase_id(state: dict) -> Optional[str]:
    """Canonical phase_id of the user's current macrocycle week, or None."""
    mc = state.get("macrocycle") or {}
    phases = mc.get("phases") or []
    if not phases:
        return None
    pi, _ = current_phase_and_week(mc)
    if 0 <= pi < len(phases):
        return phases[pi].get("phase_id") or phases[pi].get("id")
    return None

router = APIRouter(prefix="/api/custom-session", tags=["custom-session"])

EXERCISES_PATH = REPO_ROOT / "backend" / "catalog" / "exercises" / "v1" / "exercises.json"
TEMPLATES_DIR = REPO_ROOT / "backend" / "catalog" / "templates" / "v1"

# ── Catalog cache ────────────────────────────────────────────────────────

_EXERCISES_CACHE: Optional[Dict[str, Any]] = None


def _load_exercises_catalog() -> Dict[str, Any]:
    """Load {id: exercise_dict} from catalog. Cached after first load."""
    global _EXERCISES_CACHE
    if _EXERCISES_CACHE is None:
        with open(EXERCISES_PATH, encoding="utf-8") as f:
            data = json.load(f)
        _EXERCISES_CACHE = {e["id"]: e for e in data.get("exercises", [])}
    return _EXERCISES_CACHE


def _get_custom_sessions(state: dict) -> list:
    """Get custom_sessions list from state, defaulting to []."""
    return state.get("custom_sessions", [])


def _validate_exercise_ids(exercises: list, catalog: dict) -> None:
    """Raise 422 if any exercise_id not in catalog."""
    invalid = [ex.exercise_id for ex in exercises if ex.exercise_id not in catalog]
    if invalid:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown exercise_id(s): {', '.join(invalid)}",
        )


def _validate_tags(tags: list) -> None:
    """Raise 422 if tags exceed limits."""
    if len(tags) > 5:
        raise HTTPException(status_code=422, detail="Maximum 5 tags allowed")
    for tag in tags:
        if len(tag) > 30:
            raise HTTPException(status_code=422, detail=f"Tag too long (max 30 chars): {tag!r}")


def _fill_rest_default(ex: dict, catalog: dict) -> dict:
    """B370: a multi-set exercise saved without a rest between sets takes the
    catalog's. The player reads a missing rest as 0 and shows no rest timer
    (a 3x10 calf raise ran back to back). An explicit value, 0 included, wins;
    a single set has no rest between sets to fill."""
    if ex.get("rest_between_sets_seconds") is not None:
        return ex
    if (ex.get("sets") or 0) <= 1:
        return ex
    cat_ex = catalog.get(ex.get("exercise_id") or "") or {}
    rest = (cat_ex.get("prescription_defaults") or {}).get("rest_between_sets_seconds")
    if rest:
        ex["rest_between_sets_seconds"] = rest
    return ex


def _enrich_exercise_display(ex: dict, catalog: dict) -> dict:
    """B283: attach catalog display data (name, cues, video, load_model,
    category, technique notes) to a stored custom exercise so the REAL guided
    player can render it like any planned session — the minimal A211 player is
    retired. User-entered ``notes`` win; the catalog's prescription notes fill
    the gap otherwise (that's the technique text real sessions show)."""
    cat_ex = catalog.get(ex.get("exercise_id") or "") or {}
    defaults = cat_ex.get("prescription_defaults") or {}
    ex["name"] = cat_ex.get("name") or str(ex.get("exercise_id") or "").replace("_", " ").title()
    ex["cues"] = cat_ex.get("cues") or []
    ex["load_model"] = cat_ex.get("load_model") or ""
    # B380: what the kg counts — "per_dumbbell" / "implement" / "total".
    ex["load_unit"] = load_unit_of(cat_ex)
    ex["category"] = cat_ex.get("category") or ""
    # B324: laterality. Without it the custom player ran a Copenhagen plank or a
    # Pallof press as if it had one side, and the same gap reached the week plan
    # (add_custom_session copies these dicts verbatim into the slot).
    # `unilateral` is deliberately NOT copied: it drives per-hand load logging
    # for loading-pin exercises, which the custom path has no suggested loads for.
    ex["alt_sides"] = bool(cat_ex.get("alt_sides"))
    if cat_ex.get("video_url"):
        ex["video_url"] = cat_ex["video_url"]
    if not ex.get("notes") and defaults.get("notes"):
        ex["notes"] = defaults["notes"]
    _fill_rest_default(ex, catalog)
    return ex


def _dump_exercise(ex) -> dict:
    """Stored shape of a custom exercise. B364: ``load_mode`` is stored only when
    set (missing = 'anchored' for the anchored exercises, see anchored_load)."""
    d = ex.model_dump()
    if d.get("load_mode") is None:
        d.pop("load_mode", None)
    # A298: progress_mode stored only when set (missing = 'fixed').
    if d.get("progress_mode") is None:
        d.pop("progress_mode", None)
    return d


def _parse_date_param(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise HTTPException(status_code=422, detail=f"Invalid date: {value!r} — expected YYYY-MM-DD")


def _build_session(
    session_id: str,
    name: str,
    tags: list,
    exercises: list,
    catalog: dict,
    created_at: str,
) -> dict:
    """Build a full custom session dict with computed fields."""
    now = datetime.now(timezone.utc).isoformat()
    ex_dicts = [_enrich_exercise_display(_dump_exercise(ex), catalog) for ex in exercises]
    exercise_ids = [ex.exercise_id for ex in exercises]
    return {
        "id": session_id,
        "name": name.strip(),
        "created_at": created_at,
        "updated_at": now,
        "tags": tags,
        "exercises": ex_dicts,
        "estimated_load_score": compute_custom_session_load(exercise_ids, catalog),
        "estimated_duration_minutes": estimate_custom_session_duration(ex_dicts),
    }


def _summary(s: dict) -> dict:
    """Return summary view (no exercises)."""
    return {
        "id": s["id"],
        "name": s["name"],
        "tags": s.get("tags", []),
        "exercise_count": len(s.get("exercises", [])),
        "estimated_load_score": s.get("estimated_load_score", 0),
        "estimated_duration_minutes": s.get("estimated_duration_minutes", 0),
        "created_at": s.get("created_at", ""),
        "updated_at": s.get("updated_at", ""),
    }


# ── CRUD endpoints ──────────────────────────────────────────────────────


@router.get("/list", dependencies=[Depends(require_active_subscription)])
def list_sessions(user_id: Optional[str] = Depends(get_user_id)):
    """List all custom sessions (summary view)."""
    state = load_state(user_id)
    sessions = _get_custom_sessions(state)
    return {"sessions": [_summary(s) for s in sessions], "count": len(sessions)}


@router.get("/exercises", dependencies=[Depends(require_active_subscription)])
def list_exercises(
    q: Optional[str] = Query(None, description="Search name/description"),
    domain: Optional[str] = Query(None, description="Filter by domain"),
    equipment: Optional[bool] = Query(None, description="Filter by user equipment"),
    date: Optional[str] = Query(None, description="B364: day the proposal is for (YYYY-MM-DD); default server today"),
    user_id: Optional[str] = Depends(get_user_id),
):
    """Exercise catalog for the builder picker."""
    catalog = _load_exercises_catalog()
    exercises = list(catalog.values())
    proposal_day = _parse_date_param(date)

    # A242: always load state (read-only) — the per-exercise proposal reads
    # working_loads (last logged load) and the current macrocycle phase.
    state = load_state(user_id)
    phase = _current_phase_id(state)

    # Equipment filter: load user equipment and filter
    user_equipment: Optional[set] = None
    if equipment:
        eq = state.get("equipment", {})
        user_equipment = set(eq.get("available", []))

    results: List[Dict[str, Any]] = []
    for ex in exercises:
        # Search filter
        if q:
            q_lower = q.lower()
            name_match = q_lower in (ex.get("name") or "").lower()
            desc_match = q_lower in (ex.get("description") or "").lower()
            if not name_match and not desc_match:
                continue

        # Domain filter
        if domain:
            ex_domains = ex.get("domain", [])
            if isinstance(ex_domains, str):
                ex_domains = [ex_domains]
            if domain not in ex_domains:
                continue

        # Equipment filter
        if user_equipment is not None:
            req = ex.get("equipment_required", [])
            req_any = ex.get("equipment_required_any", [])
            # Hard filter: all required must be available
            if req and not set(req).issubset(user_equipment):
                continue
            # Any filter: at least one must be available
            if req_any and not any(e in user_equipment for e in req_any):
                continue

        results.append({
            "id": ex["id"],
            "name": ex.get("name", ex["id"]),
            "description": ex.get("description", ""),
            "domain": ex.get("domain", []),
            "equipment_required": ex.get("equipment_required", []),
            "prescription_defaults": ex.get("prescription_defaults", {}),
            "fatigue_cost": ex.get("fatigue_cost", 0),
            "load_model": ex.get("load_model"),
            "load_unit": load_unit_of(ex),  # B380
            # B324: laterality, so the builder can label a picked exercise
            # "per side" before the session is ever saved.
            "alt_sides": bool(ex.get("alt_sides")),
            # A242: deterministic starting proposal + last-logged memory (C.2/C.3).
            "proposal": propose_exercise_prescription(ex["id"], catalog, state, phase, today=proposal_day),
        })
        # A298: a level of a bodyweight ladder — the builder offers the
        # Progress / Fixed toggle (progress_mode) on it.
        _lad = family_of(ex["id"])
        if _lad:
            results[-1]["ladder"] = {"family": _lad[0], "level_idx": _lad[1]}

    # Sort by domain (first entry), then name
    results.sort(key=lambda r: (
        r["domain"][0] if isinstance(r["domain"], list) and r["domain"] else "",
        r["name"],
    ))

    return {"exercises": results, "count": len(results)}


@router.get("/blocks", dependencies=[Depends(require_active_subscription)])
def get_blocks(user_id: Optional[str] = Depends(get_user_id)):
    """Resolved warmup/cooldown blocks as concrete exercise lists."""
    catalog = _load_exercises_catalog()
    result: Dict[str, List[Dict[str, Any]]] = {"warmup": [], "cooldown": []}

    # Scan templates directory for warmup/cooldown templates
    if not TEMPLATES_DIR.exists():
        return result

    for template_path in sorted(TEMPLATES_DIR.glob("*.json")):
        with open(template_path, encoding="utf-8") as f:
            template = json.load(f)

        template_id = template_path.stem
        label = template.get("name", template_id)
        category = template.get("category", "")

        # Classify as warmup or cooldown
        if "warmup" in template_id.lower() or "warmup" in category.lower():
            block_type = "warmup"
        elif "cooldown" in template_id.lower() or "cooldown" in category.lower():
            block_type = "cooldown"
        else:
            continue

        # Resolve template exercises to builder format.
        # Template blocks have exercise_id at block level (not nested array).
        # Blocks with mode=select_one or no exercise_id are dynamic — skip them.
        exercises: List[Dict[str, Any]] = []
        for block in template.get("blocks", []):
            ex_id = block.get("exercise_id", "")
            if not ex_id or ex_id not in catalog:
                continue
            ex_cat = catalog[ex_id]
            defaults = ex_cat.get("prescription_defaults", {})
            block_prescription = block.get("prescription", {})
            prescription = {**defaults, **(block_prescription if isinstance(block_prescription, dict) else {})}
            exercises.append({
                "exercise_id": ex_id,
                "name": ex_cat.get("name", ex_id),
                "sets": prescription.get("sets", 1),
                "reps": prescription.get("reps"),
                "work_seconds": prescription.get("work_seconds"),
                "rest_between_sets_seconds": prescription.get("rest_between_sets_seconds", 0),
                "rest_between_reps_seconds": prescription.get("rest_between_reps_seconds"),
                "load_kg": 0,
                "alt_sides": bool(ex_cat.get("alt_sides")),   # B324
                "notes": "",
            })

        if exercises:
            result[block_type].append({
                "template_id": template_id,
                "label": label,
                "exercises": exercises,
            })

    return result


# "reentry": B413 removed the limit re-entry; the key stays here only so a
# custom row stored with it before B413 gets it stripped on the next read.
_LIMIT_TARGET_FIELDS = ("target_grade", "target_grade_low", "target_source", "surface_selected", "surface_options", "surface_targets", "log_problems", "reentry")


def attach_limit_targets(state: dict, exercises: list, day: str) -> list:
    """A296: add the limit target of ``day`` to limit-family exercises (read-only).

    A custom session has no gym: ``surface_selected`` is only the first surface
    by priority across all gyms, so ``surface_targets`` carries the target of
    every option and the player asks which wall the athlete is on.
    """
    out = []
    for ex in exercises:
        ex = dict(ex)
        for k in _LIMIT_TARGET_FIELDS:
            ex.pop(k, None)
        target = limit_grade_target(state, str(ex.get("exercise_id") or ""), day)
        if target is not None:
            for k in _LIMIT_TARGET_FIELDS:
                if k in target:
                    ex[k] = target[k]
        out.append(ex)
    return out


#: D289-fix: fingerprints of every catalog default note ever shipped
#: (``scripts/default_notes_history.py``).
DEFAULT_NOTES_HISTORY_PATH = EXERCISES_PATH.parent / "default_notes_history.json"
_DEFAULT_NOTES_HISTORY: Optional[frozenset] = None


def _note_hash(text: str) -> str:
    """Same fingerprint as ``scripts/default_notes_history.note_hash``."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:16]


def _default_notes_history() -> frozenset:
    global _DEFAULT_NOTES_HISTORY
    if _DEFAULT_NOTES_HISTORY is None:
        try:
            with open(DEFAULT_NOTES_HISTORY_PATH, encoding="utf-8") as f:
                _DEFAULT_NOTES_HISTORY = frozenset(json.load(f).get("sha256_16") or [])
        except (OSError, ValueError):
            _DEFAULT_NOTES_HISTORY = frozenset()
    return _DEFAULT_NOTES_HISTORY


def is_catalog_default_note(text: str, exercise_id: Any, catalog: dict) -> bool:
    """D289-fix: *text* is a catalog default note — the exercise's current one,
    or any default ever shipped (a past one a row copied before the catalog
    changed it)."""
    t = text.strip()
    cat_ex = catalog.get(str(exercise_id or "")) or {}
    default = (cat_ex.get("prescription_defaults") or {}).get("notes")
    if isinstance(default, str) and t == default.strip():
        return True
    return _note_hash(t) in _default_notes_history()


def own_note_texts(source_rows: Optional[list]) -> Dict[str, frozenset]:
    """D289-fix: ``exercise_id → the notes the stored rows hold``.

    *source_rows* are the rows of the custom session as stored in
    ``state.custom_sessions`` (the template): since B387 a stored row keeps
    ``notes`` only when it is not the catalog default (``storage_form``), so
    what is there is the coach's / athlete's text — or, on a row saved before
    B387, the default of that day (:func:`is_catalog_default_note` drops it).
    """
    out: Dict[str, set] = {}
    for row in source_rows or []:
        if not isinstance(row, dict):
            continue
        notes = row.get("notes")
        if isinstance(notes, str) and notes.strip():
            out.setdefault(str(row.get("exercise_id") or ""), set()).add(notes.strip())
    return {k: frozenset(v) for k, v in out.items()}


def _pinned_note(ex: dict) -> Optional[str]:
    """A note pinned by hand (A334 ``overrides.notes = {value, was}``)."""
    entry = (ex.get("overrides") or {}).get("notes") if isinstance(ex.get("overrides"), dict) else None
    value = entry.get("value") if isinstance(entry, dict) else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def session_note_of(ex: dict, catalog: dict, own: Optional[Dict[str, frozenset]] = None) -> Optional[str]:
    """A336: the row's own note — the coach's target, the athlete's text — or
    None. The player shows it above the fold; the catalog text stays under
    "How to".

    D289-fix: decided from a source that holds only user / coach text, never
    from the row's ``notes`` alone. A week-plan slot of a custom session copies
    the rows when it is added, with the catalog default of THAT day filled in
    (``enrich_custom_sessions_for_play`` → ``add_custom_session``): once the
    catalog changes the text, comparing with the CURRENT default promoted the
    old one to «Target». Now a note is the session's own when:

    - it is pinned by hand (A334 ``overrides.notes``: the explicit marker —
      A334 itself refuses custom sessions, so such rows come only from planned
      sessions, which the app reads through ``overrides`` already), or
    - *own* (:func:`own_note_texts` of the stored template) holds the same text
      for the same exercise, and it is no catalog default, current or past.

    *own* None (no template: a deleted one, a generated body-part session) →
    no own note: everything stays under "How to", as before A336.
    """
    pinned = _pinned_note(ex)
    if pinned:
        return pinned
    notes = ex.get("notes")
    if not isinstance(notes, str) or not notes.strip():
        return None
    text = notes.strip()
    ex_id = str(ex.get("exercise_id") or "")
    if own is None or text not in own.get(ex_id, ()):
        return None
    if is_catalog_default_note(text, ex_id, catalog):
        return None
    return text


def attach_session_notes(exercises: list, catalog: dict, source_rows: Optional[list] = None) -> list:
    """A336: ``session_note`` on every row that has one (:func:`session_note_of`).
    Read-time only, never stored: a stale value on the row is dropped first.

    *source_rows*: the stored rows of the custom session the exercises come
    from (``state.custom_sessions[...]["exercises"]``); None = unknown."""
    own = own_note_texts(source_rows) if source_rows is not None else None
    out = []
    for ex in exercises or []:
        ex = dict(ex)
        ex.pop("session_note", None)
        note = session_note_of(ex, catalog, own)
        if note:
            ex["session_note"] = note
        out.append(ex)
    return out


def template_rows_for_slot(state: dict, slot: dict) -> Optional[list]:
    """D289-fix: the stored rows of the custom session a week-plan slot was
    added from (``custom_session_id``, else ``custom_<id>``), or None (a
    generated session, a template deleted since)."""
    cs_id = slot.get("custom_session_id")
    sid = str(slot.get("session_id") or "")
    if not cs_id and sid.startswith("custom_"):
        cs_id = sid[len("custom_"):]
    if not cs_id:
        return None
    for s in _get_custom_sessions(state):
        if isinstance(s, dict) and s.get("id") == cs_id:
            return list(s.get("exercises") or [])
    return None


def enrich_custom_sessions_for_play(sessions: list) -> list:
    """B283: backfill catalog display fields on stored custom sessions that
    predate the enrichment (older saves lack name/cues/video). Read-path only —
    does not persist. Used by GET detail and by the replanner-events router
    before add_custom_session copies exercises into a week-plan slot."""
    catalog = _load_exercises_catalog()
    out = []
    for s in sessions:
        s = dict(s)
        exercises = []
        for ex in s.get("exercises") or []:
            ex = _enrich_exercise_display(dict(ex), catalog) if not ex.get("cues") else dict(ex)
            # B352: laterality is re-derived even when the display fields are
            # already stored. Sessions saved between B283 and B324 carry cues but
            # no alt_sides, so the skip above left them one-sided forever.
            ex["alt_sides"] = bool((catalog.get(ex.get("exercise_id") or "") or {}).get("alt_sides"))
            # A316: heart-rate band from the catalog, derived at read like alt_sides.
            _hr = (catalog.get(ex.get("exercise_id") or "") or {}).get("hr_target")
            if _hr:
                ex["hr_target"] = dict(_hr)
            else:
                ex.pop("hr_target", None)
            # A332: the treadmill settings the row asks for, derived at read too.
            _cardio = _cardio_log.log_fields(catalog.get(ex.get("exercise_id") or ""))
            if _cardio:
                ex[_cardio_log.CATALOG_KEY] = _cardio
            else:
                ex.pop(_cardio_log.CATALOG_KEY, None)
            # B370: sessions saved before the rest default existed get it at read.
            _fill_rest_default(ex, catalog)
            # A295: the measure the player may ask for (last-set reps, hang
            # margin, double progression) — derived at read, never stored.
            ex.pop("measure", None)
            kind = measure_kind(str(ex.get("exercise_id") or ""))
            if kind:
                ex["measure"] = kind
            exercises.append(ex)
        s["exercises"] = exercises
        out.append(s)
    return out


#: B387: the catalog display data `_enrich_exercise_display` attaches. None of
#: it is user input (CustomSessionExerciseEntry has no such field) and the read
#: path re-derives it, so storing it only duplicated the catalog — 62 % of
#: Daniele's custom_sessions bytes — and froze cues that the catalog later fixed.
STORED_DISPLAY_KEYS = ("name", "cues", "video_url", "category", "load_model", "load_unit", "alt_sides")


def _play_exercise(ex: dict) -> dict:
    """One exercise exactly as GET detail / the replanner hand it to the player."""
    return enrich_custom_sessions_for_play([{"exercises": [ex]}])[0]["exercises"][0]


def storage_form(ex: dict, catalog: Optional[dict] = None) -> dict:
    """B387: the stored shape of a custom exercise — the display fields dropped,
    and ``notes`` too when it is just the catalog default the enrichment fills.

    Lossless by construction: the lean entry is kept only when it plays exactly
    like the original through the real read path (:func:`_play_exercise`).
    Otherwise — a cue the catalog changed since the save, a pre-B283 entry with
    a partial set of fields — the entry is returned unchanged, so what the
    athlete sees never moves."""
    catalog = catalog if catalog is not None else _load_exercises_catalog()
    lean = {k: v for k, v in ex.items() if k not in STORED_DISPLAY_KEYS}
    cat_ex = catalog.get(ex.get("exercise_id") or "") or {}
    default_notes = (cat_ex.get("prescription_defaults") or {}).get("notes")
    if default_notes and lean.get("notes") == default_notes:
        lean.pop("notes")
    if lean == ex:
        return dict(ex)
    return lean if _play_exercise(lean) == _play_exercise(dict(ex)) else dict(ex)


def stored_session(session: dict, catalog: Optional[dict] = None) -> dict:
    """B387: a custom session with every exercise in :func:`storage_form`."""
    out = dict(session)
    out["exercises"] = [storage_form(dict(ex), catalog) for ex in session.get("exercises") or []]
    return out


@router.get("/{session_id}", dependencies=[Depends(require_active_subscription)])
def get_session(
    session_id: str,
    date: Optional[str] = Query(None, description="B364: resolve anchored loads for this day (YYYY-MM-DD)"),
    user_id: Optional[str] = Depends(get_user_id),
):
    """Get full custom session detail.

    B364: with ``?date=`` the anchored exercises (weighted pull-up / chin-up,
    max hangs) in mode 'anchored' carry the load of ``anchored_load`` on that
    day in ``load_kg`` (stored value in ``stored_load_kg``) — what the player
    prefills. Without a date the stored values are returned untouched (the
    builder edits what was saved). Read-only: nothing is persisted.
    """
    day = _parse_date_param(date)
    state = load_state(user_id)
    sessions = _get_custom_sessions(state)
    for s in sessions:
        if s.get("id") == session_id:
            # B283: backfill display fields for pre-enrichment saves.
            out = enrich_custom_sessions_for_play([s])[0]
            if day:
                out["exercises"] = resolve_custom_exercises(state, out.get("exercises") or [], day)
                # A298: ladder rows get the dose of the athlete's level that
                # day (+ badge / promotion proposal); technique drills their
                # one-number measure. Tested athletes only.
                # B413 (D1): with the ladders' archived weeks (read-only: a
                # failed read falls back to the recent weeks).
                from backend.api.ladder_archive import load as _ladder_load

                out["exercises"] = resolve_custom_ladder_rows(
                    state, out.get("exercises") or [], day, _ladder_load(state, user_id, [day]).weeks,
                )
                out["exercises"] = attach_technique_measures(state, out.get("exercises") or [], day)
                out["resolved_for_date"] = day
            # A295: measure kind (+ double-progression target with a date).
            out["exercises"] = attach_measure_fields(state, out.get("exercises") or [], day)
            if day:
                # A296: limit-family exercises get the plan's limit target for
                # that day, computed at read (never stored — the saved entry
                # model would drop it anyway) and are logged problem by problem.
                out["exercises"] = attach_limit_targets(state, out.get("exercises") or [], day)
                # A336: the row's own note (target) apart from the catalog text.
                out["exercises"] = attach_session_notes(
                    out.get("exercises") or [], _load_exercises_catalog(), s.get("exercises") or [],
                )
            return out
    raise HTTPException(status_code=404, detail=f"Custom session not found: {session_id}")


@router.post("", dependencies=[Depends(require_active_subscription)], status_code=201)
def create_session(req: CustomSessionCreateRequest, user_id: Optional[str] = Depends(get_user_id)):
    """Create a new custom session."""
    catalog = _load_exercises_catalog()
    _validate_exercise_ids(req.exercises, catalog)
    _validate_tags(req.tags)

    state = load_state(user_id)
    sessions = _get_custom_sessions(state)

    session_id = f"cs_{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()

    session = _build_session(
        session_id=session_id,
        name=req.name,
        tags=req.tags,
        exercises=req.exercises,
        catalog=catalog,
        created_at=now,
    )

    # B387: stored lean, returned enriched (the response shape is unchanged).
    sessions.append(stored_session(session, catalog))
    state["custom_sessions"] = sessions
    save_state(state, user_id)

    return session


@router.put("/{session_id}", dependencies=[Depends(require_active_subscription)])
def update_session(session_id: str, req: CustomSessionUpdateRequest, user_id: Optional[str] = Depends(get_user_id)):
    """Update an existing custom session."""
    catalog = _load_exercises_catalog()
    _validate_exercise_ids(req.exercises, catalog)
    _validate_tags(req.tags)

    state = load_state(user_id)
    sessions = _get_custom_sessions(state)

    for i, s in enumerate(sessions):
        if s.get("id") == session_id:
            updated = _build_session(
                session_id=session_id,
                name=req.name,
                tags=req.tags,
                exercises=req.exercises,
                catalog=catalog,
                created_at=s.get("created_at", ""),
            )
            sessions[i] = stored_session(updated, catalog)  # B387
            state["custom_sessions"] = sessions
            save_state(state, user_id)
            return updated

    raise HTTPException(status_code=404, detail=f"Custom session not found: {session_id}")


@router.delete("/{session_id}", dependencies=[Depends(require_active_subscription)])
def delete_session(session_id: str, user_id: Optional[str] = Depends(get_user_id)):
    """Delete a custom session."""
    state = load_state(user_id)
    sessions = _get_custom_sessions(state)

    for i, s in enumerate(sessions):
        if s.get("id") == session_id:
            sessions.pop(i)
            state["custom_sessions"] = sessions
            save_state(state, user_id)
            return {"deleted": session_id}

    raise HTTPException(status_code=404, detail=f"Custom session not found: {session_id}")

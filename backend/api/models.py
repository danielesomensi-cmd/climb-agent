"""Pydantic request/response models for the climb-agent API."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


# --------------------------------------------------------------------------- #
# State
# --------------------------------------------------------------------------- #

class StatePatch(BaseModel):
    """Body for PUT /api/state — deep-merged into existing state."""
    model_config = {"extra": "allow"}


# --------------------------------------------------------------------------- #
# Assessment
# --------------------------------------------------------------------------- #

class AssessmentRequest(BaseModel):
    """Body for POST /api/assessment/compute."""
    assessment: Dict[str, Any] = Field(default_factory=dict)
    goal: Dict[str, Any] = Field(default_factory=dict)


class GradeEvidenceRouteAnswer(BaseModel):
    """A292: the athlete's answer for one evidence route on the onsight card."""
    key: str = Field(..., min_length=1, max_length=400)
    style: Literal["onsight", "flash", "worked"]


class ConfirmGradeRequest(BaseModel):
    """Body for POST /api/assessment/confirm-grade (A292, R6b).

    ``decision="confirm"`` writes the grade the confirmed routes support (or
    ``grade`` when given, if they support it); ``"dismiss"`` declines the current
    proposal so it is not asked again (a harder one still can be). Routes marked
    ``worked`` leave the evidence for good either way.
    """
    field: Literal["lead_max_os"] = "lead_max_os"
    decision: Literal["confirm", "dismiss"]
    grade: Optional[str] = None
    routes: List[GradeEvidenceRouteAnswer] = Field(default_factory=list, max_length=50)


# --------------------------------------------------------------------------- #
# Macrocycle
# --------------------------------------------------------------------------- #

class MacrocycleRequest(BaseModel):
    """Body for POST /api/macrocycle/generate."""
    start_date: Optional[str] = None
    # A245 E-2 (B15): bounded at the edge. Unbounded, an absurd total_weeks made
    # it all the way into generate_macrocycle() and came back as a 422 carrying
    # the engine's own ValueError text. 8 is the boulder floor and 16 the KB
    # consensus cap (A218); the per-discipline floor (lead 11) still belongs to
    # the engine, which knows the discipline.
    total_weeks: int = Field(12, ge=8, le=16)
    from_phase: Optional[str] = None  # "current" or a phase_id for incremental regen


class StartNewCycleGoal(BaseModel):
    """Goal payload for POST /api/macrocycle/start-new-cycle.

    Mirrors the subset of ``state["goal"]`` the user can edit during the
    "Plan Next Cycle" flow. Other goal fields (e.g. ``current_grade``,
    ``goal_type``) are derived server-side.
    """
    discipline: Literal["lead", "boulder", "both", "all_round"]
    target_grade: str
    target_style: Optional[Literal["redpoint", "onsight"]] = "redpoint"
    deadline: str  # YYYY-MM-DD


class StartNewCycleRequest(BaseModel):
    """Body for POST /api/macrocycle/start-new-cycle (A-NEW-MACRO)."""
    goal: StartNewCycleGoal
    total_weeks: Optional[int] = None  # falls back to discipline default


# --------------------------------------------------------------------------- #
# Session
# --------------------------------------------------------------------------- #

class SessionResolveRequest(BaseModel):
    """Body for POST /api/session/resolve."""
    session_id: str
    context: Optional[Dict[str, Any]] = None
    # A210: ephemeral equipment override for "Boulder only" toggle.
    # When set, replaces the user's available equipment for this resolve only.
    # Used for sessions whose core block is gym_routes-optional (e.g. power_endurance_gym
    # re-resolved with equipment_override = user_eq - {"gym_routes"}).
    equipment_override: Optional[List[str]] = None


class AddExerciseRequest(BaseModel):
    """Body for POST /api/session/add-exercise."""
    date: str
    session_index: int = 0
    exercise_id: str
    prescription_override: Optional[Dict[str, Any]] = None
    # A325: where the exercise lands. None / "end" (default, as before) or
    # "after_warmup": right after the last warm-up exercise — a technique
    # top-up is done fresh, before the main work.
    # A334: or an index — the new exercise's place in the session (0 = first,
    # len = last), e.g. before the cool-down.
    position: Optional[Union[Literal["end", "after_warmup"], StrictInt]] = None
    # A334: with an index, the exercise expected AT that index now (the new
    # one goes right before it); a mismatch → 409, nothing written. Omit it
    # (or null) to insert at the end by index.
    before_exercise_id: Optional[str] = None
    # A325: client-local date, for the key status the response carries.
    today: Optional[str] = None
    week_plan: Optional[Dict[str, Any]] = None
    # B371: the plan_revision of the week_plan the client is editing. A
    # mismatch with the stored week → 409 {detail, current_revision}. None
    # (an installed PWA from before B371) → accepted and logged.
    base_revision: Optional[int] = None


class RemoveExerciseRequest(BaseModel):
    """Body for POST /api/session/remove-exercise."""
    date: str
    session_index: int = 0
    exercise_index: int
    # A325: client-local date, for the key status the response carries.
    today: Optional[str] = None
    week_plan: Optional[Dict[str, Any]] = None
    # B371: the plan_revision of the week_plan the client is editing. A
    # mismatch with the stored week → 409 {detail, current_revision}. None
    # (an installed PWA from before B371) → accepted and logged.
    base_revision: Optional[int] = None


class EditExerciseRequest(BaseModel):
    """Body for POST /api/session/edit-exercise (A334): fix the grade and/or
    the note of one exercise of a pending session. The fix survives every
    target refresh and regeneration (the session becomes ``_user_edited``)."""
    date: str
    session_index: int = 0
    exercise_index: int
    # The exercise expected at ``exercise_index`` — a mismatch → 409.
    exercise_id: str
    # A grade on the exercise's scale (french for routes, font for boulders),
    # stored canonical uppercase. ``grade_scale`` is needed only when the
    # exercise carries no grade target yet (e.g. a hand-added one).
    suggested_grade: Optional[str] = None
    grade_scale: Optional[Literal["french", "font"]] = None
    notes: Optional[str] = Field(default=None, max_length=1000)
    # Take back earlier fixes (the previous value returns).
    clear: Optional[List[Literal["suggested_grade", "notes"]]] = None
    today: Optional[str] = None
    week_plan: Optional[Dict[str, Any]] = None
    base_revision: Optional[int] = None
    # A340: validate, compute and return the same response — and save nothing.
    dry_run: bool = False


class SurfaceOverrideRequest(BaseModel):
    """Body for POST /api/session/surface-override (B313).

    `surface: "boulder"` adapts a rope-dependent session to the boulder wall for
    this day only; `surface: null` reverts it to the planned session.
    """
    date: str
    session_index: int = 0
    surface: Optional[Literal["boulder"]] = None
    week_plan: Optional[Dict[str, Any]] = None
    # B371: the plan_revision of the week_plan the client is editing. A
    # mismatch with the stored week → 409 {detail, current_revision}. None
    # (an installed PWA from before B371) → accepted and logged.
    base_revision: Optional[int] = None



# --------------------------------------------------------------------------- #
# Replanner
# --------------------------------------------------------------------------- #

class OverrideRequest(BaseModel):
    """Body for POST /api/replanner/override."""
    intent: str
    location: str
    reference_date: str
    # B369 review: None → the engine uses the replaced session's slot for a
    # partial override (session_index), the evening for a whole day.
    slot: Optional[Literal["morning", "lunch", "evening"]] = None
    phase_id: Optional[str] = None
    week_plan: Optional[Dict[str, Any]] = None
    target_date: Optional[str] = None
    gym_id: Optional[str] = None
    session_index: Optional[int] = None
    # A301 review: replace every engine session of the day ("Skip day").
    # None ⇒ the engine decides: True for intent "rest" with no index/slot.
    whole_day: Optional[bool] = None
    # B360 — dove si va, quando l'override è outdoor. Opzionali: un client
    # vecchio che non li invia ottiene il placeholder, non un 422.
    spot_id: Optional[str] = None
    spot_name: Optional[str] = None
    # A294 review: client-local date (YYYY-MM-DD) for the key-session status
    # returned with the override; the server's UTC clock otherwise.
    today: Optional[str] = None
    # B371: the plan_revision of the week_plan the client is editing. A
    # mismatch with the stored week → 409 {detail, current_revision}. None
    # (an installed PWA from before B371) → accepted and logged.
    base_revision: Optional[int] = None


class EventsRequest(BaseModel):
    """Body for POST /api/replanner/events."""
    events: List[Dict[str, Any]]
    week_plan: Optional[Dict[str, Any]] = None
    # A294: apply the events on a copy and return {week_plan, adjustments,
    # key_status, key_conflicts} without writing anything (plan, outdoor log,
    # closed loop, completion log). Used to warn before a custom session
    # removes a key session.
    dry_run: bool = False
    # A294 + dry_run: a custom session that does not exist yet (the builder /
    # coach preview), injected into the copy of custom_sessions so the check
    # runs BEFORE POST /api/custom-session (no orphan customs).
    custom_session_payload: Optional[Dict[str, Any]] = None
    # A294: client-local date (YYYY-MM-DD) for the key-session status; the
    # server's UTC clock otherwise.
    today: Optional[str] = None
    # B371: the plan_revision of the week_plan the client is editing. A
    # mismatch with the stored week → 409 {detail, current_revision}. None
    # (an installed PWA from before B371) → accepted and logged.
    base_revision: Optional[int] = None


class QuickAddRequest(BaseModel):
    """Body for POST /api/replanner/quick-add."""
    session_id: str
    target_date: str
    slot: Literal["morning", "lunch", "evening"] = "evening"
    location: str = "gym"
    phase_id: Optional[str] = None
    week_plan: Optional[Dict[str, Any]] = None
    gym_id: Optional[str] = None
    # A254 → A301: compatibility no-op. Every quick-add is applied as asked and
    # nothing is downshifted (guards are alerts, returned as guard_warnings).
    force: bool = False
    # A294 review: client-local date (YYYY-MM-DD) for the key-session status.
    today: Optional[str] = None
    # B371: the plan_revision of the week_plan the client is editing. A
    # mismatch with the stored week → 409 {detail, current_revision}. None
    # (an installed PWA from before B371) → accepted and logged.
    base_revision: Optional[int] = None
    # A340: validate, compute and return the same response — and save nothing.
    dry_run: bool = False


# --------------------------------------------------------------------------- #
# Feedback
# --------------------------------------------------------------------------- #

class FeedbackRequest(BaseModel):
    """Body for POST /api/feedback — session log entry."""
    log_entry: Dict[str, Any]
    resolved_day: Optional[Dict[str, Any]] = None
    status: str = "done"


# --------------------------------------------------------------------------- #
# Onboarding
# --------------------------------------------------------------------------- #

class StartWeekRequest(BaseModel):
    """Body for POST /api/onboarding/start-week."""
    offset_weeks: int = Field(ge=0)


class OnboardingData(BaseModel):
    """Body for POST /api/onboarding/complete."""
    profile: Dict[str, Any] = Field(default_factory=dict)
    experience: Dict[str, Any] = Field(default_factory=dict)
    grades: Dict[str, Any] = Field(default_factory=dict)
    goal: Dict[str, Any] = Field(default_factory=dict)
    self_eval: Dict[str, Any] = Field(default_factory=dict)
    tests: Dict[str, Any] = Field(default_factory=dict)
    limitations: List[Dict[str, Any]] = Field(default_factory=list)
    equipment: Dict[str, Any] = Field(default_factory=dict)
    availability: Dict[str, Any] = Field(default_factory=dict)
    planning_prefs: Dict[str, Any] = Field(default_factory=dict)
    preferences: Dict[str, Any] = Field(default_factory=dict)
    trips: List[Dict[str, Any]] = Field(default_factory=list)
    outdoor_spots: List[Dict[str, Any]] = Field(default_factory=list)
    test_week_requested: bool = False
    # A233: first-touch attribution captured client-side (utm_*, referrer,
    # landing_page, first_touch_at). Sanitized server-side before persisting.
    attribution: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def _a300_slot_structure(self):
        """A300: slot ``role`` / ``max_minutes`` / ``focus`` and the
        complementary rotation are optional, but a wrong value is refused
        (422) instead of being silently ignored by the planner."""
        from backend.engine.complementary_v1 import validate_structure

        errors = validate_structure(self.availability, self.planning_prefs)
        if errors:
            raise ValueError("; ".join(errors))
        return self


class OnboardingDraftEnvelope(BaseModel):
    """Body for PUT /api/onboarding/draft (B293).

    Server-side copy of the wizard draft, keyed to the authenticated user, so
    a forced re-auth mid-wizard cannot lose entered data. ``saved_at`` is the
    client epoch-ms timestamp — newer-wins when reconciling with the local
    draft on the client.
    """
    data: Dict[str, Any]
    deepest_step: int = Field(default=0, ge=0)
    saved_at: Optional[float] = None


class TestReminderResponse(BaseModel):
    """Body for POST /api/week/test-reminder-response."""
    option: str  # "confirm" | "postpone_1_week" | "skip_cycle"


# --------------------------------------------------------------------------- #
# Outdoor
# --------------------------------------------------------------------------- #

class OutdoorSpotCreate(BaseModel):
    """Body for POST /api/outdoor/spots."""
    id: Optional[str] = None
    name: str
    discipline: Literal["lead", "boulder", "both"]
    typical_days: Optional[List[str]] = None
    notes: Optional[str] = None


class OutdoorAttempt(BaseModel):
    """Single attempt on a route.

    A324: ``result`` gains ``aid`` (A0: to the top pulling on the gear) and the
    attempt gains ``rope_role`` (``lead`` | ``second`` | ``toprope``; absent =
    lead, the backend stores lead as absent). Only ``sent`` on lead is a send —
    see ``backend/engine/outdoor_attempt.py``. A boulder with a rope role or
    ``aid`` is normalised server-side (role dropped, aid → fell), never a 422:
    the offline outbox drops 4xx and would lose the whole day.
    """
    result: Literal["sent", "fell", "topped_out", "aid"]
    rope_role: Optional[Literal["lead", "second", "toprope"]] = None
    notes: Optional[str] = None
    # B279 — per-attempt timing (optional, backward-compatible). On multi-attempt
    # (project) routes each burn carries its own rest/climb; route-level fields
    # keep describing the first burn only (A227 legacy).
    rest_seconds: Optional[int] = None
    climb_seconds: Optional[int] = None
    # A241 — client-stamped end-of-burn timestamp (ISO 8601 UTC). Rest between
    # tries is DERIVED at render from the chronological chain (any route), never
    # stored: new attempts carry logged_at (+climb_seconds when timed) and omit
    # rest_seconds. Absent on legacy tries → no breakdown, old display.
    logged_at: Optional[str] = None


class OutdoorRoute(BaseModel):
    """A route/problem attempted in an outdoor session."""
    name: str
    grade: str
    discipline: Optional[Literal["lead", "boulder", "both"]] = None
    style: Optional[Literal["onsight", "flash", "redpoint", "project", "repeat"]] = None
    attempts: List[OutdoorAttempt] = Field(default_factory=list)
    # A227 — additive timing (optional, backward-compatible). rest_seconds = rest
    # taken before the burn; climb_seconds = on-the-wall time when the optional
    # climb timer was used. Absent on legacy logs → no timing shown.
    rest_seconds: Optional[int] = None
    climb_seconds: Optional[int] = None


class OutdoorRouteProfile(BaseModel):
    """A225 (outdoor.v2): optional project/route characteristics.

    All fields optional — progressive disclosure / graceful degradation. They key
    the deterministic strategy catalog patches (C241). Absent fields → catalog
    base defaults. Values mirror the catalog ``dimensions`` block exactly.
    """
    wall_angle: Optional[Literal["slab", "vertical", "overhang", "roof"]] = None
    route_length: Optional[Literal["short_power", "medium", "long_endurance"]] = None
    hold_style: Optional[Literal["crimp", "sloper_pinch", "mixed"]] = None
    target_grade_relative: Optional[Literal["within_limit", "at_or_above_limit"]] = None


class OutdoorTechniqueTarget(BaseModel):
    """A329 (D288 R8): the measurable technique target of an outdoor day.

    The day counts for the weekly technique key only with one
    (``key_sessions_v1``). ``metric``: ``foot_slips_per_go`` (foot slips per
    go on the project) | ``sample_readjust`` (foot readjustments on one sample
    pitch, the A298 FEET ladder measure); ``value`` 0-30; ``sample`` the
    route / pitch measured. Same rules as ``outdoor_log.technique_target_of``.
    """
    model_config = ConfigDict(extra="forbid")

    metric: Literal["foot_slips_per_go", "sample_readjust"]
    value: float = Field(ge=0, le=30)
    sample: Optional[str] = Field(default=None, max_length=80)


class OutdoorSessionLog(BaseModel):
    """Body for POST /api/outdoor/log.

    A225: ``outdoor.v2`` adds optional ``day_type`` + ``route_profile``, and
    ``conditions.temperature`` / ``conditions.condition_band``. All additive —
    ``outdoor.v1`` logs (without these) stay valid, no migration.
    """
    date: str
    spot_id: Optional[str] = None
    spot_name: str
    discipline: Literal["lead", "boulder", "both"]
    duration_minutes: int
    conditions: Optional[Dict[str, Any]] = None
    routes: List[OutdoorRoute] = Field(default_factory=list)
    notes: Optional[str] = None
    energy_level: Optional[str] = None
    overall_feeling: Optional[str] = None
    # outdoor.v2 (A225) — all optional
    day_type: Optional[Literal["project", "onsight_flash", "volume", "scout_easy"]] = None
    route_profile: Optional[OutdoorRouteProfile] = None
    # A329 (D288 R8) — optional; PUT: absent keeps the stored one (A324), null clears it.
    technique_target: Optional[OutdoorTechniqueTarget] = None


class OutdoorSessionUpdate(OutdoorSessionLog):
    """Body for PUT /api/outdoor/log — the log entry plus which crag it edits.

    B401: a day can hold several crags (B341). ``original_spot_name`` names the
    crag being edited when the edit renames it; it is request-only, never
    stored. Absent: the edit replaces the crag named ``spot_name`` — on a
    single-crag day too — and a name not logged that date is a 409, nothing
    written (a rename needs ``original_spot_name``).

    A324 (B401 residual): a top-level key the request does not send keeps the
    replaced entry's value (``day_type``, ``conditions``, ``spot_id``…); a key
    sent as ``null`` clears it. ``routes`` and ``notes`` are the request's,
    always: absent means empty. See ``outdoor_log.carry_over_unsent_keys``.
    """
    original_spot_name: Optional[str] = None


class OutdoorSessionStartRequest(BaseModel):
    """Body for POST /api/outdoor/session/start (A225 active-session lifecycle)."""
    date: str
    spot_id: Optional[str] = None
    spot_name: Optional[str] = None
    discipline: Optional[Literal["lead", "boulder", "both"]] = None
    day_type: Optional[Literal["project", "onsight_flash", "volume", "scout_easy"]] = None


class OutdoorSessionFinishRequest(BaseModel):
    """Body for POST /api/outdoor/session/{id}/finish (A225).

    Mirrors OutdoorSessionLog but ``duration_minutes`` is OPTIONAL: when omitted
    the backend derives it from the timer (started_at→now, capped). When present
    it is treated as an explicit manual override that always wins.
    """
    spot_name: str
    discipline: Literal["lead", "boulder", "both"]
    duration_minutes: Optional[int] = None  # manual override; None → derive from timer
    spot_id: Optional[str] = None
    conditions: Optional[Dict[str, Any]] = None
    routes: List[OutdoorRoute] = Field(default_factory=list)
    notes: Optional[str] = None
    energy_level: Optional[str] = None
    overall_feeling: Optional[str] = None
    day_type: Optional[Literal["project", "onsight_flash", "volume", "scout_easy"]] = None
    route_profile: Optional[OutdoorRouteProfile] = None
    technique_target: Optional[OutdoorTechniqueTarget] = None  # A329


class OutdoorClimbLogRequest(BaseModel):
    """Body for POST /api/outdoor/session/{id}/log-climb (A226 live logging)."""
    name: str
    grade: str
    attempts: List[OutdoorAttempt] = Field(default_factory=list)
    style: Optional[Literal["onsight", "flash", "redpoint", "project", "repeat"]] = None
    discipline: Optional[Literal["lead", "boulder", "both"]] = None
    at_min: Optional[int] = None
    rest_seconds: Optional[int] = None  # A227
    climb_seconds: Optional[int] = None  # A227


class OutdoorActiveRoute(BaseModel):
    """A route on an active session (allows the live ``at_min`` marker)."""
    name: str
    grade: str
    attempts: List[OutdoorAttempt] = Field(default_factory=list)
    style: Optional[Literal["onsight", "flash", "redpoint", "project", "repeat"]] = None
    discipline: Optional[Literal["lead", "boulder", "both"]] = None
    at_min: Optional[int] = None
    rest_seconds: Optional[int] = None  # A227
    climb_seconds: Optional[int] = None  # A227


class OutdoorRoutesReplaceRequest(BaseModel):
    """Body for PUT /api/outdoor/session/{id}/routes (A226 live route sync)."""
    routes: List[OutdoorActiveRoute] = Field(default_factory=list)


class ConvertSlotRequest(BaseModel):
    """Body for POST /api/outdoor/convert-slot."""
    date: str
    new_location: str  # gym | home
    gym_id: Optional[str] = None


# --------------------------------------------------------------------------- #
# Reports
# --------------------------------------------------------------------------- #

class WeeklyReportRequest(BaseModel):
    """Query params for GET /api/reports/weekly."""
    week_start: str


class MonthlyReportRequest(BaseModel):
    """Query params for GET /api/reports/monthly."""
    month: str  # YYYY-MM


# --------------------------------------------------------------------------- #
# Free Session
# --------------------------------------------------------------------------- #

class FreeSessionStartRequest(BaseModel):
    """Body for POST /api/free-session/start.

    Gym fields (B201): ``gym_id`` identifies a saved gym from the user's
    ``equipment.gyms`` list — validated server-side, 422 if not found.
    ``gym_name`` is reserved for a free-text custom gym that the user has
    NOT saved. When both are provided, ``gym_id`` wins and ``gym_name`` is
    overwritten by the canonical name resolved from the lookup.
    """
    date: str
    surface: str  # gym_boulder | board_kilter | board_moonboard | board_other | gym_routes
    gym_id: Optional[str] = None
    gym_name: Optional[str] = None
    session_mode: str  # template | free
    preset_id: Optional[str] = None
    context: str  # standalone | add_on | replacement


class FreeSessionLogClimbRequest(BaseModel):
    """Body for POST /api/free-session/{session_id}/log-climb."""
    grade: str
    status: Literal["flash", "sent", "attempted"]
    attempts: int = 1
    style: Optional[Literal["onsight", "flash", "redpoint", "project"]] = None  # lead only
    topped: Optional[bool] = None  # lead only
    notes: Optional[str] = None


class FreeSessionFinishRequest(BaseModel):
    """Body for POST /api/free-session/{session_id}/finish."""
    overall_feel: Optional[str] = None  # easy | good | hard
    notes: Optional[str] = None
    circuit: Optional[Dict[str, Any]] = None  # circuit session data
    mobility: Optional[Dict[str, Any]] = None  # mobility session data (A230)
    # A296: "it was a limit session" toggle (boulder surfaces). Without it the
    # session counts as limit only with ≥ 2 climbs at or above the target.
    is_limit_session: Optional[bool] = None


# --------------------------------------------------------------------------- #
# Custom Session (A205)
# --------------------------------------------------------------------------- #

class CustomSessionExerciseEntry(BaseModel):
    """Single exercise inside a custom session."""
    exercise_id: str
    sets: int = Field(ge=1, le=20)
    reps: Optional[int] = Field(default=None, ge=1, le=100)
    work_seconds: Optional[int] = Field(default=None, ge=1, le=3600)
    rest_between_sets_seconds: Optional[int] = Field(default=None, ge=0, le=600)
    rest_between_reps_seconds: Optional[int] = Field(default=None, ge=0, le=300)
    load_kg: Optional[float] = Field(default=0, ge=0, le=200)
    notes: Optional[str] = Field(default=None, max_length=1000)
    # B364: for the anchored exercises (weighted pull-up / chin-up, max hangs)
    # 'anchored' (default when missing) recomputes the load on the day the
    # session is played; 'fixed' keeps the user's kg. Ignored elsewhere.
    load_mode: Optional[Literal["anchored", "fixed"]] = None
    # A298: for an exercise that is a level of a bodyweight ladder, 'ladder'
    # gets the dose of the athlete's level when the session is played (and a
    # promotion proposal to confirm with a tap); 'fixed' (or missing — every
    # row saved before A298) keeps the user's sets/reps. Ignored elsewhere.
    progress_mode: Optional[Literal["ladder", "fixed"]] = None


class CustomSessionCreateRequest(BaseModel):
    """Body for POST /api/custom-session."""
    name: str = Field(min_length=1, max_length=100)
    tags: List[str] = Field(default_factory=list, max_length=5)
    exercises: List[CustomSessionExerciseEntry] = Field(min_length=1, max_length=30)


class CustomSessionUpdateRequest(BaseModel):
    """Body for PUT /api/custom-session/{session_id}."""
    name: str = Field(min_length=1, max_length=100)
    tags: List[str] = Field(default_factory=list, max_length=5)
    exercises: List[CustomSessionExerciseEntry] = Field(min_length=1, max_length=30)

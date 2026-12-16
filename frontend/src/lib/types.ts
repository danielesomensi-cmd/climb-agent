import type { CardioField, CardioValues } from "@/lib/cardio-log";
import type { TargetResultDraft } from "@/lib/target-result";
import type { HrTarget } from "@/lib/hr-zones";
import type { LoadUnit } from "@/lib/load-units";
// -----------------------------------------------------------------------
// API response types
// -----------------------------------------------------------------------

export interface AssessmentProfile {
  finger_strength: number;
  pulling_strength: number;
  power_endurance: number;
  technique: number;
  endurance: number;
}

export interface Phase {
  phase_id: string;
  phase_name: string;
  duration_weeks: number;
  energy_system: string;
  domain_weights: Record<string, number>;
  session_pool: string[];
  intensity_cap: string;
}

// A223: plan pause/resume state (lives inside the macrocycle object).
export interface MacrocyclePause {
  active_since: string | null; // ISO date while paused, null otherwise
  offset_days: number; // cumulative, multiple of 7
  log: { from: string; to: string }[]; // closed intervals
}

export interface Macrocycle {
  start_date: string;
  total_weeks: number;
  phases: Phase[];
  goal_snapshot: Record<string, unknown>;
  profile_snapshot: Record<string, unknown>;
  end_date?: string;
  pause?: MacrocyclePause; // A223
}

// A-NEW-MACRO: types for POST /api/macrocycle/start-new-cycle
export interface StartNewCycleGoal {
  discipline: "lead" | "boulder" | "both" | "all_round";
  target_grade: string;
  target_style?: "redpoint" | "onsight";
  deadline: string; // YYYY-MM-DD
}

export interface StartNewCycleRequest {
  goal: StartNewCycleGoal;
  total_weeks?: number;
}

export interface StartNewCycleResponse {
  macrocycle: Macrocycle;
  archived_count: number;
  start_date: string;
}

export interface MacrocycleHistoryEntry {
  archived_at: string;
  macrocycle: Macrocycle;
  goal_at_archive: Record<string, unknown>;
  weeks_completed: number;
  total_weeks: number;
  completion_summary: {
    sessions_done: number;
    sessions_skipped: number;
    sessions_planned: number;
    tests_completed: Array<{ session_id: string; date: string }>;
    phases_completed: string[];
  };
}

/** A139: Raw actual exercise data persisted after feedback submission. */
export interface ActualExercise {
  exercise_id: string;
  feedback_label?: string;
  completed?: boolean;
  used_external_load_kg?: number;
  used_total_load_kg?: number;
  used_grade?: string;
  completed_sets?: number;
  completed_reps?: number;
  hand?: string;
  surface_selected?: string;
  notes?: string;
  [key: string]: unknown;
}

export interface SessionSlot {
  session_id: string;
  location: string;
  gym_id?: string;
  slot: string;
  status?: "planned" | "done" | "skipped";
  tags?: Record<string, boolean>;
  resolved?: Record<string, unknown> | null;
  // A245 E-3 (B17) / B293: set by the backend when resolution threw — lets the
  // client tell a transient failure apart from a legitimately empty session.
  resolve_error?: boolean;
  estimated_load_score?: number;
  session_load_score?: number;
  intensity?: string;
  feedback_summary?: string;
  exercise_feedback?: Record<string, string>;
  session_duration_seconds?: number;
  session_load_actual?: number;
  actual_exercises?: ActualExercise[];
  // B313: "Boulder only (today)" — persisted on the slot, so the guided player
  // and the feedback payload see the adapted session, not the planned one.
  surface_override?: "boulder" | null;
  surface_override_from?: string | null;
  process_cue?: { id: string; text: string } | null;
  // A207: custom (user-built) session fields — inline-resolved, no catalog lookup.
  is_custom?: boolean;
  name?: string;
  custom_session_id?: string;
  session_mode?: string;
  exercises?: CustomSessionExercise[];
  target_duration_min?: number;
  // A300 — set by the planner on a session it placed in a complementary slot.
  slot_role?: SlotRole;
  focus?: FocusFamily;
  // B369 / A301 — markers of the sessions the user put, forced, moved or edited.
  forced?: boolean;
  _user_edited?: boolean;
  constraints_applied?: string[];
  // B367 — on a skip stub (regeneration_easy, status "skipped"): the session
  // that was skipped, which Undo restores. B407: the card shows this one.
  skipped_original?: SessionSlot | null;
}

export interface OtherActivity {
  slot?: "morning" | "lunch" | "evening";
  name?: string;
  status?: "completed";
  feedback?: "easy" | "ok" | "hard";
  load?: number;
  duration_minutes?: number;
}

export interface DayPlan {
  date: string;
  weekday: string;
  sessions: SessionSlot[];
  status?: "planned" | "done" | "skipped";
  outdoor_slot?: boolean;
  outdoor_spot_name?: string;
  outdoor_discipline?: "lead" | "boulder" | "both";
  outdoor_spot_id?: string;
  outdoor_session_status?: "planned" | "done";
  pretrip_deload?: boolean;
  // B276: multiple other activities per day (one per slot).
  other_activities?: OtherActivity[];
  // Legacy scalar fields (pre-B276) — kept for reading preserved past days.
  other_activity?: boolean;
  other_activity_name?: string;
  other_activity_slot?: "morning" | "lunch" | "evening";
  other_activity_status?: "completed";
  other_activity_feedback?: "easy" | "ok" | "hard";
  other_activity_load?: number;
  other_activity_duration_minutes?: number;
  prev_other_activity_reduce?: boolean;
  outdoor_load_score?: number;
  // A265: the day's pitch ladder — generated from the athlete's grades, then
  // freely hand-editable. Absent means "no plan written for this day yet".
  outdoor_plan?: OutdoorPitchLadder;
}

// ── Pitch ladder (A265) ──────────────────────────────────────────────────
export type PitchRole =
  | "warmup"
  | "build"
  | "main"
  | "power_endurance"
  | "cooldown";

export interface PitchLadderRow {
  index: number;
  role: PitchRole;
  grade: string;
  attempts: number;
  rest_after_min: number;
  note?: string;
}

export interface OutdoorPitchLadder {
  discipline?: string;
  day_type?: OutdoorDayType;
  onsight_grade?: string;
  redpoint_grade?: string;
  pitches: PitchLadderRow[];
  summary?: {
    pitch_count: number;
    total_attempts: number;
    estimated_hours: number;
  };
  /** false once the user has edited the generated ladder by hand. */
  generated?: boolean;
}

export interface SkippedTest {
  test_id: string;
  axis: string | null;
  reason: string;  // "no_placement_slot" (B297) | phase/freshness gating reasons
  required?: boolean;
  weeks_since_last?: number | null;
}

export interface WeekPlan {
  weeks: Array<{ days: DayPlan[] }>;
  profile_snapshot?: Record<string, unknown>;
  skipped_tests?: SkippedTest[];
  weekly_load_summary?: {
    planned_load?: number;
    total_load?: number;  // deprecated — use planned_load
    hard_days_count?: number;
    recovery_days_count?: number;
  };
  /**
   * B361 — stimoli che il planner NON è riuscito a piazzare.
   * [[B308]] l'ha aggiunto proprio contro il silenzio («silence is what let D263
   * hide for months») e [[B346]] ha aggiunto un `logger.warning` come minimo
   * sindacale, ma nessun componente lo leggeva: la settimana usciva senza la
   * garanzia di frequenza sulla tirata e sembrava semplicemente una settimana.
   */
  unmet_stimulus?: Array<{
    stimulus: string;
    phase_id?: string;
    reason: string;
  }>;
  /** A300 — complementary slots the engine could not fill (never dropped silently). */
  unmet_secondary?: UnmetSecondary[];
  /** A300 — lunch placement rules the week breaks (alerts only, nothing moved). */
  secondary_warnings?: SecondaryWarning[];
  /** Monday of the week (YYYY-MM-DD). */
  start_date?: string;
  /**
   * B371 — monotonic revision of the stored week. Every write sends it back as
   * `base_revision`; a stale one gets a 409 (`StalePlanError`).
   */
  plan_revision?: number;
}

// ── A300 — adaptive structure (slot roles + complementary rotation) ─────────
export type SlotRole = "primary" | "complementary" | "any";
/** A318 — `arms_shoulders` (shoulders, triceps, biceps + handstand) is opt-in: in no default rotation. */
export type FocusFamily = "legs" | "hiit" | "z2" | "upper_push_arms" | "arms_shoulders";

export interface AvailabilitySlot {
  available: boolean;
  preferred_location: string;
  gym_id?: string;
  /** A300 — absent / "any" = the slot behaves as before. */
  role?: SlotRole | null;
  /** A300 — 10..240; sessions longer than this never land on the slot. */
  max_minutes?: number | null;
  /** A300 — a complementary slot may pin its own family. */
  focus?: FocusFamily | null;
}

export type UnmetSecondaryReason =
  | "rotation_overflow"
  | "no_focus"
  | "rotation_exhausted"
  | "no_session_fits";

export interface UnmetSecondary {
  date: string | null;
  slot: string | null;
  focus: FocusFamily | null;
  reason: UnmetSecondaryReason | string;
  candidates?: string[];
}

export interface SecondaryWarning {
  date: string;
  slot: string;
  session_id: string | null;
  focus?: FocusFamily | null;
  code: "hiit_near_max" | "biceps_before_heavy_pull" | "legs_before_limit" | "pretrip_no_hard" | "hiit_weekly_cap" | string;
  /** "YYYY-MM-DD session_id" of the sessions the rule looks at. */
  with: string[];
}

// ── A301 — recovery guards as alerts (sibling of week_plan, never persisted) ─
export type GuardCode =
  | "finger_gap"
  | "finger_test_72h"
  | "heavy_pull_7d"
  | "hiit_near_max"
  | "hard_cap"
  | "pre_trip"
  | "post_outdoor"
  | "hard_back_to_back"
  // A327 (D288 R1 / R2) — titled and worded by the app since A330.
  | "finger_low_gap"
  | "finger_hard_cap"
  | "max_hang_cap"
  | "crag_block";

export interface GuardRef {
  date: string;
  slot: string | null;
  session_id: string | null;
}

export interface GuardWarning {
  code: GuardCode | string;
  severity: "warning";
  date: string;
  slot: string | null;
  session_id: string | null;
  name?: string | null;
  user_owned: boolean;
  with: GuardRef[];
  message: string;
  /**
   * A327 — extra fields of the new codes (mirror of `backend/engine/guards_v1.py`):
   * `finger_hard_cap` / `max_hang_cap` (and `hard_cap`): `count`, `cap`;
   * `crag_block`: `detail` (`rest_day` | `no_hard` | `finger_72h`), `crag_days`,
   * `finger_ok_from` ("YYYY-MM-DDTHH:00"); `finger_low_gap`: `detail`
   * (`gap` | `per_day`), `gap_h`, `low_count`. Absent on the other codes.
   */
  detail?: string;
  count?: number;
  cap?: number;
  crag_days?: string[];
  finger_ok_from?: string;
  gap_h?: number;
  low_count?: number;
}

/**
 * A328 (b) — D288 R3-b: the reduced-week suggestion, a sibling of `week_plan`
 * on `GET /api/week` for the CURRENT week only, and only when suggested.
 * Mirror of `backend/engine/reduced_week.suggestion()` + `message`. Never
 * applied: the athlete decides.
 */
export type ReducedWeekReason = "very_hard_7d" | "pain_block" | "athlete_request";

export interface ReducedWeekSuggestion {
  suggested: boolean;
  /** The first Monday on or after today (YYYY-MM-DD). */
  week_start: string;
  reasons: Array<ReducedWeekReason | string>;
  skipped?: "recent_taper" | "deload_soon" | string | null;
  as_of?: string;
  /** The backend's own sentence (English). */
  message?: string | null;
}

/**
 * B422 (D289 U3) — the load done in the week, a sibling of `week_plan` on
 * `GET /api/week`. Mirror of `report_engine.week_done_load()`: `total` is the
 * weekly report's «Total Load» (`load.actual_total`). Computed at read, never
 * stored. Absent when the server could not read the outdoor log.
 */
export interface LoadDone {
  total: number;
  /** Done sessions, B312 cascade (actual → prescribed → estimate). */
  sessions: number;
  other_activities: number;
  /** Every outdoor log entry of the week. */
  outdoor: number;
  /** Finished free sessions. */
  free_sessions: number;
  /** B371 revision of the plan it was computed on. */
  plan_revision: number;
}

/** B369 — POST /api/feedback after a very_hard / fail: a suggestion, never a plan change. */
export interface AdaptiveSuggestion {
  kind: "lighten_next_hard" | "recovery_day";
  target_date?: string;
  reason?: string;
  plan_changed: false;
  session_id?: string;
  session_name?: string;
  user_owned?: boolean;
  message: string;
}

export interface Exercise {
  id: string;
  exercise_id: string;
  name: string;
  domain: string[];
  category?: string;
  description?: string | null;
  role: string;
  equipment_required: string[];
  equipment_required_any?: string[];
  prescription_defaults: Record<string, unknown>;
  /** B380: what the kg counts ("per_dumbbell" | "implement" | "total"; missing = total). */
  load_unit?: LoadUnit;
}

export interface SessionMeta {
  id: string;
  name: string;
  type: string;
  location: string;
  tags: Record<string, boolean>;
  required_equipment?: string[];
}

/**
 * A245 G-6 (F23) — the REAL shape of a resolved session.
 *
 * The previous declaration was fiction: it claimed a top-level
 * `blocks: [{ block_name, exercises }]`. The payload
 * (`resolve_session.py`, `session_instance`) actually nests everything under
 * `resolved_session` and names the fields `block_uid` / `selected_exercises`.
 * The only consumer did `resolved.blocks.map(...)` — a guaranteed TypeError
 * that never fired only because nothing links to `/session/[id]`.
 *
 * A type that lies is worse than no type: it makes 220 `as X` casts elsewhere
 * (finding F24) look safe while the compiler validates nothing real.
 */
export interface ResolvedExerciseInstance {
  exercise_id: string;
  name?: string;
  block_uid?: string;
  prescription?: Record<string, unknown>;
  suggested?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface ResolvedBlock {
  block_uid: string;
  block_id?: string;
  type?: string;
  status?: string;
  message?: string | null;
  selected_exercises: ResolvedExerciseInstance[];
}

export interface ResolvedSession {
  session_instance_version?: string;
  context?: Record<string, unknown>;
  session: {
    session_id: string;
    session_name: string;
    session_version?: string;
    target_duration_min?: number | null;
  };
  resolved_session: {
    resolver_version?: string;
    modules?: unknown[];
    blocks: ResolvedBlock[];
    exercise_instances: ResolvedExerciseInstance[];
  };
}

export interface WeaknessOption {
  id: string;
  label: string;
  description: string;
}

export interface EquipmentOption {
  id: string;
  label: string;
  description: string;
}

export interface TestDescription {
  label: string;
  description: string;
  unit: string;
  example: string;
}

export interface OnboardingDefaults {
  grades: string[];
  boulder_grades: string[];
  disciplines: string[];
  weakness_options: WeaknessOption[];
  weakness_options_grouped?: {
    universal: WeaknessOption[];
    lead: WeaknessOption[];
    boulder: WeaknessOption[];
  };
  equipment_home: EquipmentOption[];
  equipment_gym: EquipmentOption[];
  limitation_areas: string[];
  test_descriptions: Record<string, TestDescription>;
  slots: string[];
  weekdays: string[];
}

// -----------------------------------------------------------------------
// Onboarding form state
// -----------------------------------------------------------------------

export interface OnboardingData {
  profile: {
    name: string;
    preferred_name?: string;
    age: number;
    weight_kg: number;
    height_cm: number;
    // D64: body_fat_pct removed — RED-S guardrail, never display body composition metrics
  };
  experience: {
    climbing_years: number;
    structured_training_years: number;
  };
  grades: {
    lead_max_rp: string;
    lead_max_os: string;
    boulder_max_rp?: string;
    boulder_max_os?: string;
  };
  goal: {
    goal_type: string;
    discipline: string;
    target_grade: string;
    target_boulder_grade?: string;
    target_style: string;
    current_grade: string;
    deadline: string;
    total_weeks?: number;
  };
  self_eval: {
    primary_weakness: string;
    secondary_weakness: string;
  };
  tests: {
    max_hang_20mm_7s_total_kg?: number;
    max_hang_20mm_5s_total_kg?: number;  // legacy compat
    weighted_pullup_1rm_total_kg?: number;
    repeater_7_3_max_sets_20mm?: number;
    max_hang_duration_20mm_seconds?: number;
    l_sit_hold_seconds?: number;
    hip_flexibility_cm?: number;
    lp_max_lift_5s_right_kg?: number;
    lp_max_lift_5s_left_kg?: number;
    lp_repeater_7_3_right_reps?: number;
    lp_repeater_7_3_left_reps?: number;
    lp_duration_20mm_right_seconds?: number;
    lp_duration_20mm_left_seconds?: number;
    last_test_date?: string;
  };
  limitations: Array<{
    area: string;
    side: string;
    severity: string;
    notes?: string;
  }>;
  equipment: {
    home_enabled: boolean;
    home: string[];
    equipment_other?: string;
    gyms: Array<{ gym_id?: string; name: string; equipment: string[]; equipment_other?: string }>;
  };
  availability: Record<string, Record<string, AvailabilitySlot>>;
  planning_prefs: {
    target_training_days_per_week: number;
    hard_day_cap_per_week: number;
    /** A300 — focus families of the complementary slots, in rotation order. */
    complementary_rotation?: FocusFamily[] | null;
    complementary_rotation_by_phase?: Record<string, FocusFamily[]> | null;
    /**
     * A283 — quante SESSIONI a settimana, che non è quanti giorni: chi si allena
     * spezzato (complementari a pranzo, arrampicata la sera) ne fa più dei
     * giorni. Assente = una al giorno, cioè il comportamento di sempre.
     */
    target_sessions_per_week?: number;
  };
  preferences: {
    finger_training_device: "hangboard" | "loading_pin";
    grade_system_boulder?: "font" | "v_scale";
  };
  trips: Array<{
    name: string;
    start_date: string;
    end_date: string;
    discipline: string;
    priority: string;
  }>;
  outdoor_spots: Array<{
    name: string;
    discipline: "lead" | "boulder" | "both";
  }>;
  test_week_requested?: boolean;
  /** A233: first-touch attribution (utm_*, referrer, landing_page, first_touch_at) */
  attribution?: Record<string, string>;
}

// -----------------------------------------------------------------------
// Outdoor
// -----------------------------------------------------------------------

export interface OutdoorSpot {
  id: string;
  name: string;
  discipline: "lead" | "boulder" | "both";
  typical_days?: string[];
  notes?: string;
}

export interface OutdoorAttempt {
  /** A324: `aid` = A0 (to the top pulling on the gear), rope only. Read it
   *  through `outdoor-result.ts`: only `sent` on lead is a send. */
  result: "sent" | "fell" | "topped_out" | "aid";
  /** A324: who was on the sharp end. Absent = lead (every older log); the app
   *  never writes `lead` (`withRopeRole`). Not on a boulder. */
  rope_role?: "lead" | "second" | "toprope";
  notes?: string;
  // B279 — per-attempt timing (optional). On multi-attempt (project) routes each
  // burn carries its own rest/climb; route-level fields stay = first burn (A227).
  rest_seconds?: number;
  climb_seconds?: number;
  // A241 — end-of-burn timestamp (ISO 8601 UTC, client-stamped). Rest between
  // tries is derived at render from the chronological chain (any route) —
  // new tries carry logged_at and omit rest_seconds. Absent on legacy tries.
  logged_at?: string;
}

export interface OutdoorRoute {
  name: string;
  grade: string;
  discipline?: "lead" | "boulder";
  style?: "onsight" | "flash" | "redpoint" | "project" | "repeat";
  attempts: OutdoorAttempt[];
  // A227 — additive timing (optional). rest_seconds = rest before the burn;
  // climb_seconds = on-the-wall time when the optional climb timer was used.
  rest_seconds?: number;
  climb_seconds?: number;
}

// A225/A226 — outdoor.v2 vocabulary
export type OutdoorDayType = "project" | "onsight_flash" | "volume" | "scout_easy";

// 4-value catalog band (distinct from the 3-value weather `ConditionBand`).
export type CatalogConditionBand = "prime" | "ok" | "poor_hot_humid" | "poor_cold_dry";

export interface OutdoorRouteProfile {
  wall_angle?: "slab" | "vertical" | "overhang" | "roof";
  route_length?: "short_power" | "medium" | "long_endurance";
  hold_style?: "crimp" | "sloper_pinch" | "mixed";
  target_grade_relative?: "within_limit" | "at_or_above_limit";
}

// outdoor.v2 conditions written to / read from the log.
export interface OutdoorConditions {
  temperature?: number;
  feels_like?: number; // A227
  humidity?: number;
  dew_point?: number; // A227
  wind?: number;
  wind_label?: string;
  wind_deg?: number; // A227
  cloud_cover?: number; // A227 (%)
  precip_prob?: number; // A227 (%, forecast only)
  condition_band?: CatalogConditionBand;
  weather_band_raw?: string;
  // A238 — additive friction verdict from the weather layer (same as Weather).
  band?: ConditionBand;
  friction_score?: number;
  dew_spread?: number;
  headline?: string;
  qualifiers?: WeatherQualifiers;
}

/**
 * A329 (D288 R8) — the measurable technique target of a crag day: the day
 * counts for the weekly technique key only with one. Schema
 * `backend/data/schemas/outdoor_session_entry.v1.json` (additionalProperties
 * false): `metric` foot slips per go on the project | foot readjustments on
 * one sample pitch; `value` 0-30 (a per-go mean may be decimal); `sample` the
 * route / pitch measured (≤ 80 chars, optional).
 */
export type OutdoorTechniqueMetric = "foot_slips_per_go" | "sample_readjust";

export interface OutdoorTechniqueTarget {
  metric: OutdoorTechniqueMetric;
  value: number;
  sample?: string;
}

export interface OutdoorSession {
  log_version: string;
  date: string;
  spot_id?: string;
  spot_name: string;
  discipline: "lead" | "boulder" | "both";
  duration_minutes: number;
  conditions?: OutdoorConditions;
  routes: OutdoorRoute[];
  notes?: string;
  energy_level?: string;
  overall_feeling?: string;
  day_type?: OutdoorDayType;
  route_profile?: OutdoorRouteProfile;
  /** A329 — PUT: absent keeps the stored one, `null` clears it (A324). */
  technique_target?: OutdoorTechniqueTarget | null;
  load_score?: number;
}

// ── Quaderno (GET /api/quaderno, A321) ──────────────────────────────────
/** The athlete's own route report, hosted read-only (see backend quaderno.py). */
export type QuadernoInfo =
  | { available: false }
  | {
      available: true;
      /** When the report was last built (ISO). */
      generated: string;
      /** Days the report has a page for, newest first (YYYY-MM-DD). */
      days: string[];
      /** Signed page path on the API origin; expires at `expires_at`. */
      page_path: string;
      /** Epoch seconds. */
      expires_at: number;
    };

// ── Resolver (GET /api/outdoor/strategy) ────────────────────────────────
export interface OutdoorStrategyBase {
  warmup_protocol: string;
  target_burns: string;
  rest_between_attempts_min: string;
  stop_criteria: string[];
  skin_tips: string[];
  time_of_day_advice: string;
  hours_plan: string;
  downgrade_rule: string;
}

export interface OutdoorModifier {
  dimension: string;
  value: string;
  key: string;
  text: string;
}

export interface OutdoorNutrition {
  pre_day: string;
  during_by_duration: { short: string; long: string };
  hydration_by_climate: string;
  caffeine_timing: string;
  post_day: string;
  climate_addons: { precool: string };
  day_type_nuances: Record<string, string>;
  day_type_nuance: string | null;
}

export interface OutdoorStrategyResponse {
  strategy: {
    discipline: string;
    day_type: OutdoorDayType;
    base: OutdoorStrategyBase;
    modifiers: OutdoorModifier[];
    applied_dimensions: string[];
    skipped_dimensions: string[];
  };
  nutrition: OutdoorNutrition;
  safety: Record<string, string>;
  conditions: OutdoorConditions | null;
  /**
   * A287 — la scala di tiri assoluta, derivata dai gradi dell'atleta.
   * `/api/outdoor/strategy` la allega dal 2026-08 (A265, `outdoor.py:479`) ma il
   * tipo non la dichiarava, quindi nessun componente la leggeva: la scala viveva
   * solo su `/today` e `/week`, cioè sullo schermo che hai lasciato a casa.
   * `null` quando l'atleta non ha gradi utilizzabili.
   */
  pitch_ladder?: OutdoorPitchLadder | null;
}

// ── Active session lifecycle ────────────────────────────────────────────
export interface OutdoorSessionStartResponse {
  session_id: string;
  started_at: string;
  status: "active";
}

export interface OutdoorSessionFinishResponse {
  status: "done";
  date: string;
  duration_minutes: number;
  duration_capped: boolean;
  duration_raw_minutes: number | null;
  duration_source: "timer" | "timer_capped" | "manual" | "none";
  load_score: number;
}

export interface OutdoorStats {
  total_sessions: number;
  total_routes: number;
  grade_histogram: Record<string, number>;
  onsight_pct: number;
  flash_pct: number;
  sent_pct: number;
  top_grade_sent: string | null;
  total_load: number;
  avg_load_per_session: number;
}

// -----------------------------------------------------------------------
// Reports
// -----------------------------------------------------------------------

export interface WeeklyReportContext {
  phase_id: string | null;
  phase_week: number | null;
  phase_total_weeks: number | null;
  macrocycle_week: number | null;
  macrocycle_total_weeks: number | null;
  goal: Record<string, unknown> | null;
  assessment_profile: Record<string, number> | null;
}

export interface WeeklyReportAdherence {
  planned: number;
  completed: number;
  skipped: number;
  added: number;
  pct: number;
  skipped_sessions: Array<{ date: string; session_id: string }>;
}

export interface WeeklyReportLoad {
  planned_total: number;
  actual_total: number;
  outdoor_load: number;
  free_session_load: number;
  load_ratio: number;
  hard_days: number;
  recovery_days: number;
  indoor_minutes: number;
  outdoor_minutes: number;
}

export interface WeeklyReportDifficulty {
  distribution: Record<string, number>;
  avg_label: string | null;   // A295: null when no session was rated
  unrated_count?: number;     // A295: sessions closed without a rating
  hardest_session: { date: string; session_id: string; difficulty: string } | null;
  easiest_session: { date: string; session_id: string; difficulty: string } | null;
}

export interface WeeklyReportStimulusEntry {
  sessions_this_week: number;
  days_since_last: number | null;
}

export interface WeeklyReportProgression {
  exercise_id: string;
  /** B421: the catalog name (absent from an older backend → the id made readable). */
  exercise_name?: string;
  previous_load: number | string;
  current_load: number | string;
  change_pct: number | null;
  direction: "up" | "down" | "same" | "grade_change";
  /** B421: "kg" for a load row, "grade" for a grade row. */
  unit?: "kg" | "grade";
  /** B421 (kg rows): "added" = weight added to the body, "load" = the implement / bar, "total" = body + added. */
  load_kind?: "added" | "load" | "total" | null;
  /** B421 (kg rows of an external-load exercise): what the kg counts (B380). */
  load_unit?: LoadUnit | null;
  /**
   * D289-fix (grade rows): the scale of the two grades — "font" (boulder, shown
   * in the athlete's Font / V preference) or "french" (routes, lower case).
   * Absent from an older backend → the grades are shown as sent.
   */
  grade_scale?: "font" | "french" | null;
}

export interface WeeklyReportOutdoor {
  sessions: number;
  routes_attempted: number;
  /** A324: routes sent on lead only. */
  routes_sent: number;
  /** A324: routes with no lead send but a clean ascent on second / top-rope
   *  (absent from a backend older than A324). */
  routes_clean_non_lead?: number;
  send_pct: number;
  top_grade_sent: string | null;
  top_grade_attempted: string | null;
  onsight_pct: number;
  spots: string[];
  // Backward compat aliases
  total_routes: number;
  sends: number;
}

/** A299 (R6c §7): hardest boulder sent per surface in the week (grades in Font). */
export interface WeeklyReportLimitSend {
  surface: string;
  max_grade_sent: string;
  sends: number;
  sources: Array<"planned" | "custom" | "adhoc" | "free">;
  target_grade: string | null;
}

export interface WeeklyReportSession {
  /** B421: for a skipped slot, the id of the session that was skipped (not the recovery stub's). */
  session_id: string;
  /** B421: the week card's title (custom name, else catalog name); absent from an older backend. */
  name?: string;
  status: "planned" | "done" | "skipped";
  slot: string;
  estimated_load_score: number | null;
  intensity: string | null;
  feedback_summary: string | null;
}

export interface WeeklyReportFreeSession {
  id: string;
  surface: string;
  preset_name: string;
  context: string;
  total_climbs: number;
  max_grade_sent: string | null;
  send_rate: number;
  duration_minutes: number | null;
  load_score: number;
  climb_type: string;
}

export interface WeeklyReportDay {
  date: string;
  weekday: string;
  sessions: WeeklyReportSession[];
  outdoor: { spot_name: string; discipline: string; status: string; route_count?: number } | null;
  // B276: per-slot list of other activities (was a single object).
  other_activities: { slot?: string; name: string; status: string; feedback: string; load?: number }[];
  free_sessions?: WeeklyReportFreeSession[];
  is_rest_day: boolean;
}

export interface WeeklyReportTrainingTime {
  total_minutes: number;
  total_seconds: number;
  estimated_minutes: number;
  has_estimates: boolean;
  formatted: string;
  sources: Record<string, number>;
}

export interface WeeklyReportActiveDays {
  count: number;
  total: number;
  dots: boolean[];
}

export interface WeeklyReportHighlight {
  type: "positive" | "progress" | "warning" | "info";
  key: string;
  text: string;
}

export interface WeeklyReport {
  report_type: "weekly";
  week_start: string;
  week_end: string;
  context: WeeklyReportContext;
  adherence: WeeklyReportAdherence;
  load: WeeklyReportLoad;
  training_time: WeeklyReportTrainingTime;
  active_days: WeeklyReportActiveDays;
  difficulty: WeeklyReportDifficulty;
  stimulus_balance: Record<string, WeeklyReportStimulusEntry>;
  progression: WeeklyReportProgression[];
  outdoor: WeeklyReportOutdoor;
  /** A299 — absent on reports from a backend older than A299. */
  limit_sends?: WeeklyReportLimitSend[];
  days: WeeklyReportDay[];
  highlights: WeeklyReportHighlight[];
}

export interface MonthlyReport {
  report_type: "monthly";
  month: string;
  period_start: string;
  period_end: string;
  total_indoor_sessions: number;
  total_outdoor_sessions: number;
  avg_sessions_per_week: number;
  weekly_session_counts: number[];
  total_indoor_minutes: number;
  total_outdoor_minutes: number;
  feedback_summary: Record<string, number>;
  suggestions: string[];
}

// A236 (A-GAMIFY-03): monthly heatmap — rest-positive day cells.
export type HeatmapDayStatus =
  | "done"
  | "planned"
  | "skipped"
  | "rest"
  | "rest_planned"
  | "none";

export interface HeatmapDay {
  date: string;
  status: HeatmapDayStatus;
  load: number;
}

export interface MonthlyHeatmapData {
  month: string;
  today: string;
  days: HeatmapDay[];
}

// A239 (A-GAMIFY-02): milestone system.
export interface MilestoneItem {
  id: string;
  name: string;
  description: string;
  category: "session" | "outdoor" | "grade" | "exercise" | "process";
  tier: "activation" | "medium" | "career";
  icon: string;
  dynamic?: boolean;
  unlocked: boolean;
  unlocked_at?: string | null;
  seen?: boolean;
  context?: { rule?: string; discipline?: string; grade?: string } | null;
}

export interface MilestonesResponse {
  milestones: MilestoneItem[];
  unlocked_count: number;
  newly_unlocked: Array<{ id: string; unlocked_at: string }>;
}

// -----------------------------------------------------------------------
// Quotes
// -----------------------------------------------------------------------

export interface Quote {
  id: string;
  text: string;
  author: string;
  source_type: string;
  context: string;
}

// -----------------------------------------------------------------------
// Daily tips (A234)
// -----------------------------------------------------------------------

export interface DailyTip {
  id: string;
  category: string;
  text: string;
  cta_label?: string | null;
  cta_url?: string | null;
  tags?: string[];
}

export interface DailyTipResponse {
  tip: DailyTip | null;
  dismissed_today: boolean;
}

// -----------------------------------------------------------------------
// Weekly Check-in (B42)
// -----------------------------------------------------------------------

export interface SlotEntry {
  slot: "morning" | "lunch" | "evening";
  available: boolean;
  location: "gym" | "outdoor" | "home";
  gym_id: string | null;
}

export interface DayOverviewEntry {
  day: string;
  available: boolean;
  slots: SlotEntry[];
  default_slots: SlotEntry[];
  summary: string;
  is_overridden: boolean;
}

export interface WeeklyOverrideResponse {
  week_start: string;
  has_override: boolean;
  days: DayOverviewEntry[];
}

// -----------------------------------------------------------------------
// Guided Session Mode
// -----------------------------------------------------------------------

export interface GuidedExercise {
  exerciseId: string;
  name: string;
  category: string;
  blockUid: string;
  loadModel: string;
  /** B380: what the kg counts — "per_dumbbell" (one of a pair), "implement", "total" (missing = total). */
  loadUnit?: LoadUnit;
  unilateral?: boolean;    // true for loading-pin LP exercises (per-hand load tracking)
  altSides?: boolean;      // true for timer side-alternation exercises (RIGHT/LEFT badge)
  allowLoadLogging?: boolean;  // A228: opt a bodyweight/band exercise into the optional "weight used" field (record-only, e.g. Pallof Press)

  // Instruction-only blocks (warmup, mobility) — no exercise selection
  isInstructionOnly?: boolean;
  instructionNotes?: string[];
  instructionOptions?: string[];
  instructionFocus?: string[];
  instructionDuration?: [number, number];

  prescription: {
    sets?: number;
    reps?: string | number;
    workSeconds?: number;
    restBetweenRepsSeconds?: number;
    restSeconds?: number;
    loadKg?: number;
    tempo?: string;
    notes?: string;
    intensityPct?: number;
  };

  suggested: {
    externalLoadKg?: number;
    totalLoadKg?: number;
    grade?: string;
    gradeLow?: string;         // A-B7: lower bound of target grade range
    gradeScale?: string;       // B344: "french" | "font" — render-only casing hint
    repScheme?: string;
    surface?: string;
    attemptGuidance?: string;  // A-B7: e.g. "1 serious attempt per problem"
    logProblems?: boolean;     // A296: limit family — log problem by problem
    /** A299: custom/adhoc limit rows — surfaces the athlete may be on, each with its target. */
    surfaceOptions?: string[];
    surfaceTargets?: Record<string, { target_grade?: string; target_grade_low?: string }>;
    restGuidance?: string;     // A-B7: e.g. "3-5 min between problems"
    loadSource?: string;   // "estimated" if derived from grade/pullup (no real test)
    loadWarning?: string;  // "counterweight_required..." if external < 0
    loadNotes?: string[];  // B364: anchored-load notes (ceiling, fatigue, pain, re-entry)
    // A295: which measure the athlete may record, and the double-progression target.
    measure?: FeedbackMeasure;
    targetReps?: number;
    painFlag?: boolean;    // a pain block is active on this exercise's zone
    /** A298: bodyweight ladder level of this row (engine bw_ladder or custom 'ladder'). */
    ladder?: LadderInfo;
    /** A298: the custom session the row comes from (the promotion tap rewrites it). */
    customSessionId?: string;
    /**
     * A298: where the dose came from — "engine" (resolver ladder stage,
     * prescription.source "bw_ladder") or "ladder" (custom ladder row). Sent
     * back as `bw_ladder` on the feedback item: a planned session that was
     * never played is not cached server-side, so this is how the server knows.
     */
    ladderSource?: "engine" | "ladder";
    rightHand?: { externalLoadKg?: number };
    leftHand?: { externalLoadKg?: number };
  };

  videoUrl?: string;
  cues?: string[];
  /**
   * A336: the note of THIS session (a technique / try-hard target, the coach's
   * pinned note) — shown under the prescription. `prescription.notes` keeps
   * only the generic catalog text, under "How to" (lib/session-note.ts).
   */
  sessionNote?: string;
  /** A316: heart-rate band of a cardio row (% of HRmax, from the catalog). */
  hrTarget?: HrTarget;
  /** A332: treadmill settings this row asks for (incline / speed), from the catalog. */
  cardioLog?: CardioField[];

  // Limitation system (B38)
  limitationWarning?: "monitor" | "active" | "severe";
  limitationZone?: string;
  limitationLoadModifier?: number;
  limitationPrehabFor?: string;

  status: "pending" | "done" | "skipped";
  /** A295: null = not rated (nothing pre-selected; the server holds the load). */
  feedbackLabel: string | null;
  // A295 measured feedback (all optional, one tap each)
  lastSetReps?: number;
  hangMargin?: HangMargin;
  hangHeldS?: number;
  /** A332: treadmill settings the athlete logged (record-only). */
  cardio?: CardioValues;
  /**
   * A337: the result of the row's target («sent 4 of 6»), as the athlete set
   * it — kept on the row as typed, like the notes. Sent as `target_result` only
   * on a row with a `sessionNote` that was played (Done, or at least one set
   * counted), and only once «done» is set.
   */
  targetResult?: TargetResultDraft;
  usedLoadKg?: number;
  usedLoadKgRight?: number;
  usedLoadKgLeft?: number;
  completedRepsRight?: number;  // B134: per-hand reps (e.g. LP repeater test to failure)
  completedRepsLeft?: number;
  usedTotalLoadKg?: number;
  usedGrade?: string;
  problems?: LimitProblem[];  // A296: limit problem log
  /** A299: the surface the athlete picked in the logger (custom/adhoc rows). */
  chosenSurface?: string;
  completedSets?: number;  // sets completed within this exercise (for timer resume)

  // Test measurement exercises (category=test_measurement): single value input
  testField?: string;   // e.g. "max_hang_duration_20mm_seconds"
  testUnit?: string;    // e.g. "seconds" or "cm"
  testMeasurement?: number;
  testMeasurementRight?: number;  // per-hand measurement (e.g. seconds for lp_duration_test)
  testMeasurementLeft?: number;

  // B156: per-exercise notes (free text, max 500 chars)
  notes?: string;
}

export interface GuidedSessionState {
  version: 1;
  date: string;
  sessionId: string;
  sessionName: string;
  startedAt: string;
  currentIndex: number;
  exercises: GuidedExercise[];
  isTestSession?: boolean;
  /** B414: built from a flat custom / generated exercises[] (is_custom slot). */
  isCustom?: boolean;
  bodyweightKg?: number;
  submitStatus?: "in_progress" | "feedback_pending" | "completed";
  processCue?: { id: string; text: string };
  /** A295: session pain 0-3 (+ zone from 2). Travels with the offline retry. */
  pain?: SessionPain;
  /**
   * B425: fingerprint of the plan's version of this session the athlete
   * already answered («Update» or «Keep going») — not asked again for it.
   */
  driftAck?: string;
}

/** A296 — one problem of a limit session (grade always Font). */
export type LimitProblemOutcome = "sent" | "high_point" | "no_progress";
export interface LimitProblem {
  grade: string;
  attempts: number;
  outcome: LimitProblemOutcome;
  crux_moves?: number;
  name?: string;
}
/** A296 (review): a row being edited — `outcome` null until the athlete picks
 *  one. Rows without an outcome are never sent: nothing is rated by default. */
export type LimitProblemDraft = Omit<LimitProblem, "outcome"> & { outcome: LimitProblemOutcome | null };

/** A295 — measured feedback (feedback_contract 2). */
export type FeedbackMeasure =
  | "last_set_reps"
  | "hang_margin"
  | "dp_reps"
  // A298: bodyweight ladder rows (weakest set) and the technique ladders.
  | "bw_reps"
  | "bw_hold"
  | "feet_readjust"
  | "fear_max";

/** A298 — where the athlete stands on a bodyweight ladder (read-time, never stored). */
export interface LadderProposal {
  kind: "promotion" | "switch";
  to_level_idx: number;
  to_exercise_id: string;
  to_name: string;
}
export interface LadderInfo {
  family: string;
  family_label?: string;
  level_idx: number;
  n_levels: number;
  level_name: string;
  band: string;
  dose: string;
  next_exercise_id?: string | null;
  next_name?: string | null;
  frozen?: boolean;
  manual_only_next?: boolean;
  gate?: string | null;
  proposal?: LadderProposal | null;
  entry_level_idx?: number;
  above_level?: boolean;
  source?: string;
}
export type HangMargin = "failed" | "0-2" | "3-5" | ">5";
export type PainSite = "fingers" | "elbow" | "shoulder" | "other";
export interface SessionPain {
  score: 0 | 1 | 2 | 3;
  site: PainSite | null;
}

// -----------------------------------------------------------------------
// Session Builder (A206)
// -----------------------------------------------------------------------

export interface CustomSessionExercise {
  exercise_id: string;
  sets: number;
  reps: number | null;
  work_seconds: number | null;
  rest_between_sets_seconds: number | null;
  rest_between_reps_seconds: number | null;
  load_kg: number;
  notes: string;
  /**
   * A336: read-time (`?date=`, never stored) — `notes` when it is the row's own
   * text and not the catalog default the read fills in. Shown prominently.
   */
  session_note?: string;
  /** B283: catalog category, stamped at read ("technique", "core", …). */
  category?: string;
  cues?: string[];
  /** B380: catalog unit of load_kg ("per_dumbbell" | "implement" | "total"), stamped at read. */
  load_unit?: LoadUnit;
  alt_sides?: boolean;   // B324: run once per side (RIGHT/LEFT badge, doubled sets)
  // B364: anchored exercises (weighted pull-up / chin-up, max hangs).
  // "anchored" (default when missing) = the engine computes the load on the
  // day played; "fixed" = the user's kg. Read-time fields from ?date=:
  load_mode?: "anchored" | "fixed";
  load_source?: "anchored" | "user_fixed";
  stored_load_kg?: number;
  stored_sets?: number;          // re-entry capped the sets (max hangs, 5)
  suggested_external_load_kg?: number;
  suggested_total_load_kg?: number;
  anchored?: Record<string, unknown>;
  ceiling_note?: string;
  // A295: read-time measure metadata (never stored)
  measure?: FeedbackMeasure;
  target_reps?: number;
  dp_range?: [number, number];
  // A296: read-time limit target for limit-family exercises (?date=, never stored)
  target_grade?: string;
  target_grade_low?: string;
  surface_selected?: string;
  /** A296 (review): every surface the athlete may be on, with its own target
   *  (a custom session has no gym — the player asks which wall). */
  surface_options?: string[];
  surface_targets?: Record<string, { target_grade?: string; target_grade_low?: string }>;
  log_problems?: boolean;
  // A298: bodyweight ladder rows. "ladder" = dose of the athlete's level read
  // on the day played (+ promotion proposal); "fixed"/missing = the saved dose.
  progress_mode?: "ladder" | "fixed";
  progress_source?: "bw_ladder";
  ladder?: LadderInfo;
  stored_reps?: number | null;
  stored_work_seconds?: number | null;
}

export interface CustomSession {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
  tags: string[];
  exercises: CustomSessionExercise[];
  estimated_load_score: number;
  estimated_duration_minutes: number;
}

export interface CustomSessionSummary {
  id: string;
  name: string;
  tags: string[];
  exercise_count: number;
  estimated_load_score: number;
  estimated_duration_minutes: number;
  created_at: string;
  updated_at: string;
}

export interface BuilderExercise {
  id: string;
  name: string;
  description: string;
  domain: string[];
  equipment_required: string[];
  prescription_defaults: {
    sets?: number;
    reps?: number;
    work_seconds?: number;
    rest_between_sets_seconds?: number;
    rest_between_reps_seconds?: number;
    notes?: string;
  };
  fatigue_cost: number;
  load_model: string;
  /** B380: what the kg counts (missing = total). */
  load_unit?: LoadUnit;
  alt_sides?: boolean;   // B324: run once per side
  // A242: deterministic starting proposal + last-logged memory (custom-only).
  proposal?: ExerciseProposal;
  /** A298: the exercise is a level of a bodyweight ladder (Progress / Fixed toggle). */
  ladder?: { family: string; level_idx: number };
}

export interface ExerciseProposal {
  sets?: number | null;
  reps?: number | null;
  work_seconds?: number | null;
  rest_between_sets_seconds?: number | null;
  rest_between_reps_seconds?: number | null;
  load_kg: number; // remembered value or 0 — never an invented absolute
  effort_band: string | null; // display-only phase cue (no RPE number)
  last_logged: {
    load_kg: number | null;
    feedback_label: string | null;
    date: string | null;
  } | null;
}

export interface WarmupCooldownBlock {
  template_id: string;
  label: string;
  exercises: Array<{
    exercise_id: string;
    name: string;
    sets: number;
    reps: number | null;
    work_seconds: number | null;
    rest_between_sets_seconds: number | null;
    rest_between_reps_seconds: number | null;
    load_kg: number;
    notes: string;
  }>;
}

// -----------------------------------------------------------------------
// User state (simplified — backend may have more keys)
// -----------------------------------------------------------------------

export interface UserState {
  schema_version: string;
  user: Record<string, unknown>;
  assessment: {
    profile?: AssessmentProfile | null;
    /**
     * A269 — per-axis provenance. A missing key means `"estimated"`: silence is
     * never a measurement. `"partial"` = at least one measured input plus
     * derived or self-reported terms.
     */
    profile_source?: Partial<
      Record<keyof AssessmentProfile, "measured" | "partial" | "estimated">
    >;
    /** A269 — which scoring rules produced `profile`. `"profile_v1"` today. */
    profile_scoring_version?: string;
    grades?: Record<string, string>;
    tests?: Record<string, unknown>;
    self_eval?: Record<string, string>;
    experience?: Record<string, number>;
    body?: Record<string, number>;
    [key: string]: unknown;
  };
  goal: Record<string, unknown>;
  macrocycle: Macrocycle | null;
  equipment: Record<string, unknown>;
  availability: Record<string, unknown>;
  planning_prefs: Record<string, unknown>;
  limitations: Record<string, unknown>;
  trips: Array<Record<string, unknown>>;
  // B272: engine-facing top-level fields the app reads/writes — previously
  // absent, forcing `as Record<string, unknown>` casts that hid exactly the
  // fields prone to drift (see D251 C2/W1).
  body?: { age?: number; weight_kg?: number; height_cm?: number };
  bodyweight_kg?: number;
  // A264: hand-written note from the founder to one athlete, rendered on
  // /today until dismissed. Absent for everyone who has not been written to.
  founder_note?: {
    id: string;
    title: string;
    body: string[];
    cta_label?: string;
    cta_href?: string;
    signature?: string;
    dismissed_at?: string | null;
  };
  performance?: {
    current_level?: Record<string, unknown>;
    [key: string]: unknown;
  };
  preferences?: {
    finger_training_device?: "hangboard" | "loading_pin";
    grade_system_boulder?: "font" | "v_scale";
    /** A235: celebration keys `${macrocycle.start_date}:${phase_id}` already shown. */
    phase_celebrations_seen?: string[];
    [key: string]: unknown;
  };
  baselines?: Record<string, unknown>;
  working_loads?: Record<string, unknown>;
  fatigue_proxy?: Record<string, unknown>;
  stimulus_recency?: Record<string, unknown>;
  outdoor_spots?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

// A224 — weather conditions (live + forecast). A238: 4-value friction band.
export type ConditionBand = "prime" | "good" | "ok" | "poor";

// A238 — per-metric plain-English chips (backend-owned copy).
export interface WeatherQualifiers {
  temp: string;
  humidity: string;
  dew_spread: string;
  wind: string;
  precip: string;
}

// A238 — best later window of the local day (null when now is already best).
export interface BestWindow {
  from: string; // local "HH:MM"
  to: string;
  score: number;
  band: ConditionBand;
  reason: string;
}

export interface Weather {
  temp: number;
  feels_like?: number | null; // A227
  humidity: number;
  dew_point: number;
  wind: number;
  wind_label: string;
  wind_deg?: number | null; // A227
  cloud_cover?: number | null; // A227 (%)
  precip_prob?: number | null; // A227 (%, forecast only)
  condition_text: string;
  condition_code: number;
  condition_band: ConditionBand;
  // A238 — composite friction verdict (additive)
  friction_score?: number;
  band?: ConditionBand;
  dew_spread?: number;
  headline?: string;
  qualifiers?: WeatherQualifiers;
  best_window?: BestWindow | null;
  recent_rain_mm?: number;
  is_forecast: boolean;
  date: string | null;
  source: string;
}

/**
 * A245 G-4 (F52) — periodic retest reminder emitted by `GET /api/week/{n}`.
 *
 * Shape mirrors `should_show_test_reminder()` in `backend/engine/planner_v2.py`.
 */
export type TestReminderOption = "confirm" | "postpone_1_week" | "skip_cycle";

export interface TestReminder {
  type: "test_week_reminder";
  message: string;
  options: TestReminderOption[];
}

/**
 * A289 — live retest status attached to `GET /api/week/{n}` as `retest_status`.
 *
 * Shape mirrors `retest_policy.retest_status()` in `backend/engine/retest_policy.py`.
 * Computed on every GET from the state (never cached with the week), so it is
 * right for cached weeks too. Absent when the athlete has no test at all.
 */
export type RetestAxis = "finger" | "pulling";

export interface RetestBlocker {
  code: "very_hard" | "trip" | "recent_finger" | "heavy_pull" | "pain" | string;
  date?: string;
  session_id?: string | null;
  detail?: string | null;
}

export interface RetestNextTest {
  date: string;
  session_id: string;
  /** planned = already in a week plan; projected = earliest day the policy allows. */
  source: "planned" | "projected";
  trigger: string | null;
  reason: string | null;
  week_start?: string;
  blockers: RetestBlocker[];
}

/** A320 — what retest_status shows of a stored decline / postpone (codes and dates only). */
export interface RetestDeclineView {
  axis: RetestAxis | null;
  kind: "decline" | "postpone" | null;
  trigger: string | null;
  reason: string;
  declined_at: string | null;
  until: string | null;
  source: "app" | "coach" | "cli" | null;
  /** B414: a repeated postpone — the day it replaced. */
  previous_until?: string | null;
}

export interface RetestAxisStatus {
  axis: RetestAxis;
  /**
   * B414 (model A): true for a real test at any age — its max keeps counting
   * after `valid_until`. false only for an axis the policy does not schedule
   * (a loading pin): the legacy planner rules / the 6-week reminder do.
   */
  covered: boolean;
  /** B414: last day of validity (test + 89; a postpone moves it — `extended`). Informational. */
  valid_until?: string | null;
  /** B414: today is after `valid_until` (nothing switches off). */
  expired?: boolean;
  /** B414: within 14 days of `valid_until` (the Today card proposes the test). */
  expiring?: boolean;
  /** B414-2: `valid_until` moved by a postpone of the expiry. */
  extended?: boolean;
  /** B400: = `valid_until` for a covered axis (kept for old clients). */
  tested_until?: string | null;
  /** A320 (covered axes): the active stored declines / postpones. */
  declines?: RetestDeclineView[];
  /** B414-3 (covered axes): the active "Do the test" request. */
  request?: { requested_at: string | null; source: string | null } | null;
  /** A320 (covered axes): weeks the athlete took the policy's test out of. */
  plan_edit_declines?: Array<{ week_start: string; declined_at?: string | null; session_id?: string | null; source?: string }>;
  protocol: string;
  official_total_kg: number;
  test_date: string;
  age_days: number;
  confidence: "low" | "high";
  confidence_exposures: number | null;
  confidence_min_exposures: number | null;
  trend: "stable" | "up" | "down" | null;
  delta_pct: number | null;
  previous_date: string | null;
  earliest_retest: string;
  signals: { count: number; needed: number };
  fatigue: { axis: string; hard_days: string[]; since: string } | null;
  next_test: RetestNextTest | null;
  next_test_reason: string | null;
}

export interface RetestStatus {
  as_of: string;
  stable_band_pct: number;
  axes: Partial<Record<RetestAxis, RetestAxisStatus>>;
  covered_axes: RetestAxis[];
}

/**
 * A294 — key-session status of a week, attached to `GET /api/week/{n}` and to
 * the replanner responses as `key_status` — a SIBLING of `week_plan`, never
 * inside it (derived at read, never persisted).
 *
 * Shape mirrors `compute_key_status()` in `backend/engine/key_sessions_v1.py`.
 */
export type KeyStimulus =
  | "finger_max"
  | "finger_maintenance"
  | "limit_power"
  | "pulling_max"
  | "power_endurance"
  | "project"
  | "technique"
  | "try_hard"
  | string;

export type KeyRequirementStatus = "done" | "planned" | "partial" | "missing" | "not_due" | "unplaceable";
export type KeyResolution = "proposal" | "topup" | "deferred_next" | "deferred_fatigue" | "let_go" | "missed" | null;
export type KeySeverity = "none" | "info" | "warning" | "critical";

export interface KeySessionRef {
  date: string;
  slot: string | null;
  session_id: string | null;
  name?: string | null;
  status?: string;
  dose?: "full" | "partial";
  dose_reason?: string | null;
  unmarked?: boolean;
  evidence?: string;
  /** A325 — technique: the feet / positioning drills this session counted, and the listed ones not done. */
  drills_done?: KeyDrill[];
  drills_missed?: KeyDrill[];
  drills?: KeyDrill[];
  /** A325 — a planned session that carries the missing drill, added by hand. */
  topup?: boolean;
  /**
   * A329 — technique done at the crag: the logged target that ticked the key
   * (a `done` row with no session, `name` "outdoor <crag>").
   */
  technique_target?: OutdoorTechniqueTarget;
}

/** A325 — a technique drill of the week (catalog id + display name). */
export interface KeyDrill {
  exercise_id: string;
  name: string;
  sets?: number;
  reps?: number;
}

export interface KeyRequirement {
  key: KeyStimulus;
  label: string;
  why?: string;
  priority?: number;
  target: number;
  status: KeyRequirementStatus;
  resolution: KeyResolution;
  severity: KeySeverity;
  debt: number;
  done: KeySessionRef[];
  partial: KeySessionRef[];
  planned: KeySessionRef[];
  skipped: KeySessionRef[];
  next_key?: KeySessionRef | null;
  due_by?: string | null;
  last_full_date?: string | null;
  hint?: string;
  exposures_21d?: number;
  /** A325 — technique only: drills done across the week's sessions, short of the dose. */
  progress?: { done: number; needed: number; drills_done: KeyDrill[]; drills_missed: KeyDrill[] };
}

export interface KeyProposalSideEffect {
  date: string;
  slot: string;
  from: string | null;
  to: string | null;
  reason?: string | null;
}

export interface KeyProposal {
  keys: KeyStimulus[];
  date: string;
  slot: string;
  session_id: string;
  session_name: string;
  location: string;
  gym_id: string | null;
  reduced_reentry_dose: boolean;
  side_effects: KeyProposalSideEffect[];
  apply: { endpoint: string; event: Record<string, unknown> };
}

/**
 * A325 — one drill short of the technique key: add the listed-but-not-done
 * drill to a planned climbing session (POST `apply.endpoint` with `apply.body`
 * + the week plan) instead of re-scheduling a whole session.
 */
export interface KeyTopup {
  key: KeyStimulus;
  kind: "add_exercise";
  date: string;
  slot: string;
  session_index: number;
  session_id: string;
  session_name: string;
  location?: string | null;
  gym_id?: string | null;
  exercise_id: string;
  exercise_name: string;
  from: { date: string; slot: string | null; session_id: string | null; name?: string | null };
  drills_done: KeyDrill[];
  apply: {
    endpoint: string;
    body: {
      date: string;
      session_index: number;
      exercise_id: string;
      position?: "end" | "after_warmup";
      prescription_override?: Record<string, unknown>;
    };
  };
}

export interface KeyConflict {
  code: "key_downgraded" | "pre_test_fatigue" | "finger_gap" | "pulling_overlap"
    | "key_removed" | "key_replaced" | "test_downgraded" | string;
  severity: "high" | "medium" | string;
  message: string;
  date?: string;
  slot?: string;
  key?: KeyStimulus;
  label?: string;
  replace_key?: boolean;
  partial_replacement?: boolean;
}

export type KeyRole = "key" | "supporting" | "optional" | "skipped" | "downgraded";

export interface KeySessionRole {
  date: string;
  slot: string | null;
  session_id: string | null;
  status: string;
  role: KeyRole;
  keys: KeyStimulus[];
  supporting: KeyStimulus[];
  downgraded_from?: string;
}

export interface KeyStatus {
  version: string;
  source: "a294";
  as_of: string;
  week_start: string;
  week_end: string;
  phase_id: string | null;
  is_current_week: boolean;
  is_past_week: boolean;
  requirements: KeyRequirement[];
  sessions: KeySessionRole[];
  proposals: KeyProposal[];
  /** A325 — absent on a backend from before A325. */
  topups?: KeyTopup[];
  conflicts: KeyConflict[];
  summary: { required: number; covered: number; done: number; missing: string[]; debt: number; max_severity: KeySeverity };
}

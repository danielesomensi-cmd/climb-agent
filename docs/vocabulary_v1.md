# climb-agent — Vocabulary v1 (Canonical)

This document defines the canonical vocabulary and schema constraints for the climb-agent repository.
No new values may be introduced outside of this vocabulary without updating this document.

Last updated: 2026-03-28

---

## 1) Core enums (closed sets)

### 1.1 Location

Canonical `location` values:

- `home`
- `gym`
- `outdoor`

Notes:
- `gym` is a generic location class. A specific gym must be provided via `context.gym_id` (see §2.3).
- **Location vs equipment (D1, A225).** The project rule "filter by `required_equipment`, not by `location_type`" governs **session/exercise filtering** — never gate a trainable session on where you are; gate it on the gear available. **Outdoor-day _detection_ is a deliberate, documented exception**: an outdoor day is identified by `availability.*.location == "outdoor"` (see §5.6), because "outdoor" is a venue with no indoor-equipment profile to filter on, not a session that competes for equipment. The planner therefore reads the outdoor flag to *exclude* the day from indoor session assignment (`planner_v2` `day_is_outdoor`), and does **not** apply equipment filtering to it. This is context-based by design and required **no `planner_v2` change** in A225.

---

### 1.2 Equipment (canonical IDs)

Equipment IDs are **singular** and **canonical**. Do not introduce plural variants.
An exercise with no equipment requirement uses `equipment_required: []`.

Allowed `equipment` values:

- `hangboard` *(generic hangboard — any edge depth; A193: implies `pullup_bar` — a hangboard is always mounted on a bar)*
- `hangboard_20mm` *(20mm edge variant used for standardised testing; subset of hangboard; A193: implies `pullup_bar`)*
- `pullup_bar`
- `band`
- `weight` *(canonical generic weight: counterweight, dumbbells, kettlebells, barbells)*
- `dumbbell` *(subtype; prefer `weight` unless strictly required)*
- `kettlebell` *(subtype; prefer `weight` unless strictly required)*
- `campus_board` *(campus board / pangullich — `pangullich` is a legacy alias that maps to this ID)*
- `foam_roller`
- `resistance_band` *(generic elastic band; distinct from `band` which is for pull-up assistance)*
- `ab_wheel`
- `bench` *(flat/incline bench for pressing and rows)*
- `barbell` *(subtype; prefer `weight` unless strictly required)*
- `rings` *(gymnastic rings)*
- `parallel_bars` *(C288: parallel bars, dip bars or parallettes; required by `l_sit_bars`)*
- `pinch_block` *(loadable pinch training block)*
- `spraywall`
- `board_kilter`
- `board_moonboard`
- `board_other` *(any training board not specifically Kilter or MoonBoard — Tension, Grasshopper, custom, etc.)*
- `homewall` *(home climbing wall — any size or board type; implies `gym_boulder` capability at home)*
- `gym_boulder` *(gym has a boulder area with set problems; not board, not spraywall)*
- `gym_routes` *(gym has route walls / rope climbing terrain)*
- `cable_machine` *(cable pulley machine for antagonist and general strength work)*
- `leg_press` *(machine for lower-body pressing; useful for antagonist/conditioning)*
- `treadmill` *(C274: gym treadmill for Zone 2 and interval cardio; required by the lunch cardio sessions `treadmill_hiit_4x4` and `treadmill_zone2_cardio`)*
- `loading_pin` *(alternative to hangboard for finger strength training; unilateral (one hand at a time); treated as hangboard alias in v1)*

Rules:
- Do **not** use `"none"` as an equipment value. Use an empty list: `equipment_required: []`.
- Do **not** use `"floor"` as an equipment value (it is implicit).
- Prefer `weight` for generic loading. Use `dumbbell/kettlebell/barbell` only if the exercise truly requires that implement.
- User inventory may list subtypes; resolver may expose canonical `weight` when any subtype is present.
- User inventory MUST use these canonical IDs (no aliases in v1).

---

### 1.2b Axis provenance (`assessment.profile_source`, A269)

Records, per assessment axis, **what the score was derived from** — not how good it is.

Allowed values:

- `measured` — every input to the axis comes from a test recorded as `measured` in
  `assessment.tests_source`.
- `partial` — at least one measured input, plus derived (grade-based) or self-reported terms.
- `estimated` — no measured input at all; the axis is inferred from declared grades, tenure and
  self-evaluation.

Rules:

- **A missing key means `estimated`.** Same convention as `assessment.tests_source` (D214): a reader
  must never be able to interpret silence as a measurement.
- Provenance is derived from `tests_source`, **never** from the presence of a value in
  `assessment.tests` — an onboarding estimate is present but not measured.
- `technique` is always `estimated`: no test feeds it.
- A loading-pin finger number is `measured` even though it is converted (`LP_ONE_ARM_TO_TWO_HAND`,
  A266); `tests_source` still records which key was the origin.

`assessment.profile_scoring_version` names the rules that produced the profile — `profile_v1` today.
It is never applied retroactively: a stored profile keeps its version and its numbers, and a new
version takes effect from the next assessment or the next explicit regeneration.

---

### 1.3 Finger training device

Allowed `finger_training_device` values:
- `hangboard` (default)
- `loading_pin`

When `loading_pin` is selected:
- Resolver selects `lp_*` exercises instead of hangboard equivalents
- Test scheduling uses `lp_max_test_5s` instead of `max_hang_7s_total_load` (D85: was max_hang_5s_total_load)
- Repeater test uses `lp_repeater_test` (test_lp_repeater session) instead of `repeater_hang_7_3`
- Duration test uses `lp_duration_test` instead of `test_max_hang_duration_20mm`
- Baselines use `baselines.loading_pin` (per-hand)

### 1.4 Boulder grade display system

Allowed `grade_system_boulder` values:
- `font` (default) — Fontainebleau scale (6A, 7B, 8A+)
- `v_scale` — Hueco/V-scale (V4, V8, V11)

Engine always stores grades in Fontainebleau. This preference is render-only — the frontend converts at display time via `displayBoulderGrade()`.

---

## 2) Exercise schema (canonical fields)

In v1, selection semantics must rely on **structured fields**, not free-form tags.

### 2.1 Role (function in the session)

`role` describes the function of an exercise within a session block.

Allowed `role` values:

- `warmup`
- `activation`
- `main`
- `accessory`
- `cooldown`
- `prehab`
- `technique`
- `conditioning`
- `test` *(assessment / benchmark exercises — e.g., critical force test, MED test)*
- `recovery` *(active recovery exercises — regeneration climbing, light mobility)*
- `ladder` *(C272 — a level of a bodyweight ladder in `backend/catalog/progressions/v1/bw_ladders.json`; library-only)*
- `library` *(C272 — technique / positioning / try-hard / pocket drill or protocol; library-only)*

Notes:
- `role` can be an array if an exercise is legitimately reusable across roles (e.g., scapular control).
- **Library-only roles (C272).** `ladder` and `library` are never requested by a template block, so `resolve_session` never selects them; `backend/engine/catalog_roles.is_library_only()` removes them explicitly from the other engine-built pools (body-part picker, ad-hoc builder, coach composer pool). They are visible to the custom-session builder and to Claude Code (`/custom-session`, `scripts/athlete_context.py`). A library-only exercise carries ONLY that role, never mixed with an engine role.

#### Optional descriptive fields (C272)

On library-only exercises (allowed on any exercise, never read by the engine):

- `progression` — how the drill gets harder (one lever at a time).
- `measure` — the one number logged per session (e.g. foot readjustments on a sample problem, hover x/5, FALL vs TAKE + LET_GO).
- `sources` — citations (URLs or bibliographic strings).
- `protocol_refs` — ids of protocols in `bw_ladders.json` → `protocols` that apply to this exercise (set on the four limit exercises → `limit_weak_style`, on `hang_rampup_progressive` → `pocket_warmup`). The resolver does not copy it into a session.

#### Heart-rate target (`hr_target`, A316)

Structured cardio band as a percentage of the athlete's max heart rate. Set on five exercises (`easy_run_zone2`, `treadmill_incline_walk`, `stationary_bike_zone2`, `approach_hike_loaded` → work 60-70; `treadmill_hiit_4x4` → work 90-95, recovery 65-75):

```json
"hr_target": {"basis": "hr_max", "work_pct": [90, 95], "recovery_pct": [65, 75]}
```

- `basis` — always `"hr_max"` in v1.
- `work_pct` — `[low, high]` % of HRmax for the work (or the whole steady effort).
- `recovery_pct` — optional, `[low, high]` % for the active recovery between intervals.

The resolver copies it as-is onto the resolved instance (only when present; nothing is computed and selection is unaffected). Custom sessions get it from the catalog **at read time** (like `alt_sides`; done/skipped sessions are returned as saved). The bpm are computed only at display (`frontend/src/lib/hr-zones.ts`) and in the coach prompt (`backend/engine/hr_zones.py`): low end rounded up, high end rounded down, so the bpm band never leaves the % band. No age formula anywhere — without a recorded HRmax the band stays a percentage.

#### Treadmill settings log (`attributes.cardio_log`, A332)

The settings a cardio row lets the athlete record, in the order they are shown. Set on `treadmill_incline_walk` (`["incline_pct", "speed_kmh"]`) and `treadmill_hiit_4x4` (`["incline_pct", "speed_kmh", "recovery_speed_kmh"]`):

```json
"attributes": {"cardio_log": ["incline_pct", "speed_kmh", "recovery_speed_kmh"]}
```

- `incline_pct` — treadmill incline in % (0..40).
- `speed_kmh` — belt speed of the work (or of the whole steady effort), km/h (0.5..30).
- `recovery_speed_kmh` — belt speed of the easy jog between intervals, km/h (0.5..30).

Record-only: selection, loads and progression never read it. The resolver copies `attributes` as they are, so a resolved instance carries `attributes.cardio_log`; custom rows get a top-level `cardio_log` from the catalog **at read time** (like `hr_target`; done/skipped sessions are returned as saved). Unknown names are ignored (`cardio_log.log_fields`).

**Feedback item field `cardio`** (`exercise_feedback_v1`, optional): `{incline_pct?, speed_kmh?, recovery_speed_kmh?}` — what the treadmill was set to. Cleaned by the router (`cardio_log.sanitize_item`: unknown keys and out-of-range values dropped with a warning, one decimal, never a 4xx) and stored with the item in the session's `actual_exercises`. No working load, ladder or state key is written. "Last time" is `GET /api/cardio-log/last`, a read over those stored rows (`cardio_log.last_settings`: most recent **done** session, rows sent `completed: false` skipped).

#### Heart-rate profile (`body.hr_max_bpm`, `body.hr_rest_bpm`, `body.hr_max_source`, A316)

Optional fields written by Settings → Profile into `assessment.body` and mirrored into top-level `body` (the B270 flow). Readers take `body` first, then `assessment.body`; out-of-range values count as absent.

- `hr_max_bpm` — int, 120-230. The highest heart rate the athlete actually measured.
- `hr_rest_bpm` — int, 30-110.
- `hr_max_source` — `"measured"` | `"estimated"`. Settings always writes `"measured"`.

#### Progressions file (`backend/catalog/progressions/v1/bw_ladders.json`, C272)

- `families[]` — 16 bodyweight families: `family`, `axis_default` (`reps` | `seconds`), `stimulus_ref` (`null` or a `stimulus.py` family), `heavy_pull` / `heavy_pull_from_level`, `hanging` / `hanging_from_level`, `skill_family` (60-day history window instead of 120), `lower_back_risk_from_level` (manual only from that level until a lower-back pain zone exists), `floor_level_advanced`, `entry_seed[]` (`{test, min, max?, level, target | target_from_test{divisor|factor}, ramp?, requires_equipment?}`), `gates[]`, `terminal` (`kind`: `tempo` | `load` | `handoff` | `cap`), `variants[]`, `extras[]`, `levels[]` (`level_idx` from 0, `exercise_id`, `axis`, `sets`, `band{lo,hi,step}`, `advance_sessions`, `rest_s`).
- `technique_ladders[]` — `feet` (P1-P4), `positions` (Q1-Q4), `falls` (F1-F3): levels with drills, `advance`, `regress`, `measure`. The athlete's current technique level lives in the athlete plan notes, not in `user_state`.
- `protocols{}` — `limit_weak_style`, `template_warmup`, `outdoor_technique_day`, `pocket_warmup`.
- `history_aliases[]` — `hanging_leg_raise` counts as `toes_to_bar` for every log (its catalog note says "straight legs to bar"); an alias may carry an optional `before` cut-off date. The to-horizontal level is `hanging_leg_raise_horizontal`.
- `heavy_pull_exercise_ids()` (bw_ladders.py) — the ladder heavy pulls (front lever: every level, variants, raise/row; `pull_bw` from L3). `athlete_context` adds a day carrying one of them to the heavy-pull days of a **tested** athlete; `retest_policy.is_heavy_pulling_session` does not read them.
- `FINGER_HARD_LIBRARY_IDS` (stimulus.py) — library drills that make a session finger-hard without being a stimulus exposure (`three_attempt_comp`). Every library-only exercise with `stress_tags.fingers == "high"` must be finger-hard (test-pinned).
- Read by `backend/engine/bw_ladders.py`: `family_of()` and the read-only `seed_levels()` (sources `state` | `history` | `test` | `none` | `catalog` | `not_applicable`). No `bw_progression` key exists in `user_state` yet (BW-PROGRESSION brief).

---

### 2.2 Domain (capacity / training goal)

`domain` describes *what is being trained*.

Allowed `domain` values (v1.1, backwards-compatible):

- `finger_strength`  *(legacy umbrella; OK to keep)*
- `finger_max_strength`
- `finger_strength_endurance`
- `finger_aerobic_endurance`
- `power`
- `power_endurance`
- `strength_general` *(antagonists + legs + general strength work)*
- `aerobic_capacity`
- `anaerobic_capacity`
- `core`
- `mobility`
- `prehab_elbow`
- `prehab_finger`
- `prehab_shoulder`
- `prehab_wrist`
- `contact_strength` *(rate of force development — campus board exercises)*
- `regeneration` *(ultra-easy climbing for active recovery)*
- `flexibility` *(passive and active stretching, yoga)*
- `handstand_skill` *(inversion skill and overhead stability)*
- `technique_boulder`
- `technique_lead`
- `technique_footwork`
- `technique_body_position` *(hip rotation, flagging, centre of gravity)*
- `technique_constraint` *(constraint drills — hover hands, one-hand climbing, three-limb)*
- `technique_movement` *(movement quality — slow climbing, sloth/monkey)*
- `technique_relaxation` *(breathing awareness, tension management)*
- `endurance` *(general endurance capacity — used in test protocols)*
- `climbing_routes` *(route climbing — lead routes, redpoint attempts)*
- `lock_off_endurance` *(lock-off hold capacity — typewriter, one-arm lock-off)*
- `strength_pulling` *(general pulling strength — rows, pull-up variations)*

Guidelines:
- Use `domain` for the *primary adaptation* (capacity/skill), not for individual muscles.
- Use `pattern` (e.g., `push`, `squat`, `hinge`) to target “chest/shoulders/legs” without exploding the domain vocabulary.
- Technique drills (e.g., silent feet, “use both feet”, no readjust) should use:
  - `domain: technique_footwork`
  - `role: technique`
  - `pattern: technique_drill`

---
### 2.3 Gym specificity (context)

Because `gym` must become a specific gym, gym specificity is expressed in the session context, not in `location`.

Canonical context fields:

- `context.location`: `home | gym | outdoor`
- `context.gym_id`: string (required when `context.location = "gym"`)
  - examples: `"blocx"`, `"bkl"`, `"arlon"`, `"coque"` (IDs are repo-defined)

Rule:
- If `location="gym"`, `gym_id` MUST be present for downstream policies.

---

### 2.4 Pattern (movement / protocol shape)

`pattern` encodes the movement/protocol shape; used for variation control and reporting.

Allowed `pattern` values:

- `isometric_hang`
- `repeater_hang`
- `pull_vertical`
- `pull_horizontal`
- `push`
- `push_up` *(C290, always listed after `push`: the push-up shapes the antagonist block selects — `pushup`, `ring_pushup`, `ring_pushup_rto`, `pike_pushup`, `elevated_pike_pushup`. Not on the incline push-up (a regression, too easy as the antagonist of an athlete without a ladder) nor on the handstand push-up (high intensity, elbows): a template block has no equipment or load filter, and this tag keeps it on unloaded push-ups for every athlete)*
- `hinge`
- `squat`
- `lunge` *(unilateral lunge patterns: reverse lunge, forward lunge, split stance)*
- `calf_raise` *(calf raise patterns: single-leg, bilateral, weighted)*
- `carry`
- `rotation`
- `anti_extension`
- `anti_rotation`
- `anti_lateral_flexion`
- `scapular_control`
- `wrist_extension`
- `wrist_flexion`
- `forearm_pronation`
- `forearm_supination`
- `mobility_shoulders`
- `mobility_flow` *(dynamic mobility sequences)*
- `technique_drill`
- `campus_ladder` *(campus board movement patterns)*
- `isometric_explosive` *(overcoming isometric pulls — max force against fixed resistance; hangboard fallback for campus)*
- `explosive_brief` *(very short explosive pulls targeting RFD; hangboard fallback for campus)*
- `explosive_touch` *(explosive deadpoint/power slap drills on boulder wall)*
- `handstand` *(inversions, overhead push)*
- `compression` *(pike, L-sit to pike, toes-to-bar, hanging leg raise)*
- `flexibility_passive` *(static stretching, yin yoga)*
- `flexibility_active` *(active mobility, CARs, dynamic flow)*
- `locomotion` *(cardio/locomotion patterns: jump rope, bear crawl, running)*
- `elbow_flexion` *(bicep curl / elbow flexion isolation)*
- `elbow_extension` *(C290, always listed after `push`: triceps isolation — `triceps_cable_pushdown`, `overhead_tricep_extension`, `skullcrusher`; the triceps blocks of the push and arms lunches select on it)*
- `shoulder_isolation` *(lateral raise / medial deltoid isolation)*
- `hip_isolation` *(hip abduction/adduction isolation work)*

- `finger_extension` *(finger extensor isolation)*
- `isometric_hold` *(static hold — hollow, plank, L-sit)*
- `isometric_lift` *(static lift — loading pin)*
- `repeater_lift` *(repeater protocol on loading pin)*
- `self_massage` *(foam rolling, lacrosse ball)*
- `static_stretch` *(passive static stretching)*
- `tendon_glide` *(finger tendon glide exercises)*

- `climbing_limit_boulder`
- `climbing_intervals`
- `climbing_continuous`
- `climbing_routes`
- `grip_transition` *(hangboard grip transition protocols)*


---

### 2.5 Intensity level

`intensity_level` is a coarse control to prevent incorrect block selection (e.g., warmup selecting strength).

Allowed values:

- `very_low`
- `low`
- `medium`
- `high`
- `very_high`
- `max`

Guidelines:
- Warmup blocks MUST restrict to `<= low` (except explicitly defined activation micro-dose).
- Max hangs and limit bouldering should be `max`.

---

### 2.5.1 Finger load (A327, D288 R1)

`finger_load` — on every exercise that loads the finger flexors for `session_tags` (a finger pattern or domain, B392
warm-ups included) and on every finger-hard id (`FINGER_FATIGUE_EXTRA_IDS`, `FINGER_HARD_LIBRARY_IDS`,
`FINGER_HARD_CLIMB_IDS`): 57 exercises; absent everywhere else.

Allowed values:

- `high` — max / test hangs, limit / board / campus, `three_attempt_comp`, redpoint attempts, and every hang
  worked to failure or above ~50 % (repeaters, IntHangs, density, 7/3, moving hangs at 3 × 5 min). Needs the 48 h
  finger gap with another `high`.
- `low` — ≤ 50 % of max, no set to failure, ≤ 10 min under load: ramp-ups, warm-up hangs, feet-on / bar dead hangs,
  sub-max capacity and long-duration hangs, finger curls. Rule pinned by `test_a327_finger_load_catalog.py`: only
  with `intensity_level` ≤ medium, `stress_tags.fingers` ≠ high, no `test` role, not a finger-hard id, not in the
  finger_max / limit_power family, `prescription_defaults` sets × reps × work_seconds ≤ 600 s. When in doubt,
  `high` (the conservative side: it keeps today's 48 h gap).

The low list is pinned by the test: a change is deliberate. `long_interval_repeaters` and
`repeater_sub_max_endurance` (45-55 % MVC in their notes) and `hangboard_moving_hangs` (15 min under load) stay
`high`. The template `finger_aerobic_endurance` (only `finger_aerobic_base`) picks its main hang with
`pattern: [hang, isometric_hang]`, so `finger_aerobic_base` never resolves to a hang above 50 %.

---

### 2.6 Fatigue cost

`fatigue_cost` is an integer from 0 to 10 and supports load management and multi-session interaction.

Allowed range: `0..10`

Guidelines (non-binding, recommended):
- 0–2: mobility / light warmup
- 3–5: core / accessories / prehab
- 6–8: main strength / power-endurance
- 9–10: max strength / performance

---

### 2.7 Recency group (family-level anti-repeat)

`recency_group` groups exercises into “families” for recency penalty and non-randomness.

Format:
- lowercase snake_case string
- examples:
  - `finger_max_hang`
  - `finger_repeaters`
  - `core_anti_extension`
  - `prehab_elbow_extensors`
  - `prehab_shoulder_rotator_cuff`
  - `board_limit_boulders`
  - `hip_abduction`
  - `hip_adduction`
  - `hip_flexor`
  - `push_horizontal`
  - `push_tricep`
  - `squat_lateral`
  - `hip_rotation`

Rules:
- Every exercise MUST have exactly one `recency_group`.
- Recency penalty is applied at the group level (not only exercise_id) once implemented.

---

### 2.8 Equipment requirement in exercises

Canonical exercise fields:

- `equipment_required`: array of canonical equipment IDs (may be empty; AND semantics)
- `equipment_required_any`: optional array of canonical equipment IDs (OR semantics)
- `location_allowed`: array of `home|gym|outdoor` (or omit to mean all)

Rules:
- `equipment_required` (if present) must be a subset of available equipment.
- `equipment_required_any` (if present and non-empty) requires at least one listed item to be available.
- If both are present, exercises must satisfy both constraints (`ALL` from `equipment_required` AND `ANY` from `equipment_required_any`).

---

### 2.9 Safety flags and limitation system

#### 2.9.1 Exercise contraindications

`contraindications`: array of canonical values:
- `elbow_sensitive`
- `elbow_injury` *(acute elbow injury — stricter than sensitive)*
- `finger_sensitive`
- `finger_injury` *(acute finger injury — stricter than sensitive)*
- `shoulder_sensitive`
- `wrist_sensitive`
- `knee_injury` *(knee injury — excludes impact/jump exercises)*

Zone-to-contraindication mapping: `elbow` -> `elbow_sensitive`, `finger` -> `finger_sensitive`, `shoulder` -> `shoulder_sensitive`, `wrist` -> `wrist_sensitive`. Injury variants (`*_injury`) map from `severity: severe` limitations.

Note: `knee`, `back`, and `other` are valid limitation zones (tracked in user state). `knee` maps to `knee_injury` when severe; `back` and `other` have no contraindication mapping — they are informational only.

#### 2.9.2 Limitation severity levels

- `monitor` -- warning only + auto-inject prehab for that zone
- `active` -- substitute with non-contraindicated variant if available, else reduce load (-20% multiplier) + prehab
- `severe` -- exclude all contraindicated exercises, replace with zone-specific prehab; if 2+ zones are `severe` simultaneously, flag force-deload

#### 2.9.3 Hangboard experience gate (D35)

Users with `assessment.experience.climbing_years < 2` are blocked from advanced hangboard training exercises: `max_hang_5s`, `max_hang_7s`, `max_hang_10s`, `max_hang_ladder`, `min_edge_hang`, `one_arm_hang_assisted`. The resolver automatically substitutes with lower-level protocols (repeaters, density hangs). Test sessions (`test_max_hang_*`) are NEVER blocked — tests are single measurements, not training load. Gate implemented as Stage 2e in P0 pipeline (`resolve_session.py`).

Severity migration from legacy values: `mild` / `lieve` -> `monitor`, `moderate` / `moderato` -> `active`, `severe` -> `severe`.

#### 2.9.3 Limitation schema (user_state.limitations)

Current format (dict with `active_flags` + `details`):

```json
{
  "limitations": {
    "active_flags": ["elbow_left"],
    "details": [
      {
        "area": "elbow",
        "side": "left",
        "severity": "active",
        "notes": "Optional free text",
        "updated_at": "2026-03-01"
      }
    ]
  }
}
```

Also accepted: list-of-dicts format with `zone`/`severity` keys, or legacy list-of-strings (e.g. `["elbow_sensitive"]`, migrated to `active` severity).

---

### 2.10 Load model

`load_model` describes how external load is prescribed and progressed for an exercise.

Allowed values:

- `total_load` *(body weight + added weight; e.g., max hangs, weighted pull-ups)*
- `external_load` *(only the added weight matters; e.g., dumbbell curls, wrist curls)*
- `grade_relative` *(intensity is expressed as a climbing grade; e.g., limit bouldering, route intervals)*
- `bodyweight_only` *(no external loading; e.g., hollow hold, dead bug)*
- `null` *(load model not applicable or not yet assigned)*

#### `load_unit` (B380)

What the kg of an `external_load` exercise counts. Catalog field, render + barbell↔dumbbell transfer only (progression is percentage-based and never reads it — except B429: on a `total_load` exercise with `implement` / `per_dumbbell` (`suitcase_carry`) the label step applies to the implement, not to body + implement). Constants in `backend/engine/load_units.py`.

- `per_dumbbell` *(a pair of dumbbells, the number is ONE dumbbell; e.g., dumbbell bench press, dumbbell row, overhead press, bicep / hammer curl, lateral raise, farmer's carry)* — shown as "34 kg per dumbbell", input "Load per dumbbell (kg)"
- `implement` *(one dumbbell / kettlebell / plate, the number is that implement; e.g., goblet squat, overhead triceps extension, wrist curls, Turkish get-up)*
- `total` *(barbell, cable, machine — the whole load; e.g., bench press, barbell row, Romanian deadlift)*
- missing → `total` (the pre-B380 reading)

**Weekly report progression row (B421).** `GET /api/reports/weekly` `progression[]` adds `exercise_name` (catalog
name, else the id made readable), `unit` (`kg` | `grade`), `load_kind` for kg rows — `added` (the
`*_external_load_kg` of a non-`external_load` exercise: weight added to the body, shown signed «+18 kg»),
`load` (the `*_external_load_kg` of an `external_load` exercise: the implement / bar), `total` (a
`*_total_load_kg` entry: body + added) — read off the field the current value comes from; `null` on grade rows —
and `load_unit` (this section's value, `external_load` kg rows only, else `null`).

Barbell ↔ dumbbell pairs (`BARBELL_DUMBBELL_PAIRS`: `bench_press` ↔ `dumbbell_bench_press`, `barbell_row` ↔ `dumbbell_row`) convert with per dumbbell = total ÷ 2 and total = per dumbbell × 2, rounded to 0.5 kg. The engine writes `suggested.load_unit` only when it is not `total`; custom / ad-hoc / body-part / user-added rows carry `load_unit` from the catalog.

---

### 2.10.1 Grade prescription fields (`prescription_defaults` extensions)

When `load_model` is `grade_relative`, two optional fields in `prescription_defaults` control how the target grade is computed from the user's assessment grades.

#### `grade_ref`

Reference grade key from `user_state.assessment.grades`. If null or absent, `grade_offset` is not read by the engine.

Canonical values:

- `boulder_max_rp` — `assessment.grades.boulder_max_rp` (max boulder redpoint)
- `boulder_max_os` — `assessment.grades.boulder_max_os` (max boulder onsight)
- `lead_max_os` — `assessment.grades.lead_max_os` (max lead onsight)
- `lead_max_rp` — `assessment.grades.lead_max_rp` (max lead redpoint)
- `lead_pe_anchor` — **derived, not stored** (A292, R6-PE; B405): `lead_max_os` whenever there is one (never
  above the onsight — Daniele, 2026-10-20); `lead_max_rp − 3 half grades` only for an athlete with no onsight
  (`progression_v1.lead_pe_anchor`, constant `PE_ANCHOR_RP_HALF_STEPS = −3`, an engineering constant).
  A292 took `max(OS, RP − 3)`, which put Daniele's PE drills on his onsight limit.
  **Tested athletes only** (`progression_v1.pe_anchor_applies`: tested official max — a real test at any age since B414 — on fingers
  or pulling, the A290 gate); an untested athlete gets `lead_max_os` and the output reports `grade_ref:
  "lead_max_os"`, exactly as before A292.
  Used by the lead power-endurance drills `route_intervals`, `route_linked_laps`, `route_on_the_minute`,
  `threshold_climbing`; aerobic/ARC work stays on `lead_max_os`. A tie goes to the OS, so a climber whose
  onsight is within 3 half grades of the redpoint gets the same grade as with `lead_max_os`. Either grade
  missing or off the ladder → the other one; both → no `suggested_grade`. `inject_targets` also emits
  `suggested.grade_anchor_from` = `lead_max_os` | `lead_max_rp` (dropped when the endurance memory
  overrides the anchor). Example: OS 7a+, RP 8a+ → anchor 7c → route intervals (−1) **7b** (was 6c+).

#### `grade_offset`

Integer offset from the reference grade. Range: **-6 to +1**.

Unit: **one letter** (6a → 6b), i.e. **2 half grades** — the catalog values below
are unchanged. Since A291 (R6a) the arithmetic runs on the **half-grade ladder**,
where the "+" IS a step: `6a, 6a+, 6b, 6b+, …`. The ladder is the anchor's own
scale (`grade_scale_for_ref`): `french` = `assessment_v1.GRADE_ORDER` (5a … 9a+) for
`lead_*`, `font` = `FONT_GRADES` (5A … 8C+) for `boulder_*`. Results clamp to the
ends of the ladder. Helper: `progression_v1.step_grade_scaled(grade, letter_offset,
scale)` (`step_grade_half` for half-grade steps); output canonical uppercase (B344).

Examples:
- `lead_max_os=7c`, offset=-2 → prescribed grade: **7a**
- `lead_max_os=7a+`, offset=-1 → **6c+** (before A291: 6c — the "+" was stripped first)
- `lead_max_os=9a`, offset=-1 → **8c** (before A291: anything off the Font list became 6C-relative)
- `boulder_max_rp=6A`, offset=-2 → prescribed grade: **5B**

A reference grade that is not on its ladder (e.g. `V9`, an empty string) emits **no**
`suggested_grade` (plus a log warning) — it used to fall back silently to 6C.
`step_grade` (whole letters, strips the "+") is kept only as a legacy helper; no
engine path calls it.

**Pencil-edited sessions (A291, DECISIONS "Grades").** `_auto_resolve` never re-resolves a
`_user_edited` session (B153b), so `engine/target_refresh.refresh_edited_session_targets`
re-runs `inject_targets` on its engine-placed instances and copies back **only** the
grade-target keys (`GRADE_TARGET_KEYS`: `suggested_grade`, `grade_ref`, `grade_offset`,
`grade_scale`, `grade_source`, `suggested_boulder_target`; a key the fresh run no longer
emits is removed). Exercises, prescriptions, loads and `user_added` instances do not move.
Only pending sessions dated today or later: done/skipped/past sessions are never touched.

**Fixed by hand (A334): `inst["overrides"]`.** `POST /api/session/edit-exercise` fixes the grade
and/or the note of one instance: `overrides = {"suggested_grade" | "notes": {"value", "was"}}`,
the value written where the app reads it (`suggested.suggested_grade` with
`grade_source: "override"`, `prescription.notes`), `was` put back by `clear`. The session becomes
`_user_edited`; the A291 refresh writes the fixed grade back over the recomputed one
(`target_refresh.set_override` / `apply_overrides`). Lost with a `change_gym` re-resolution, like
every pencil edit. Not for the limit family (`suggested_boulder_target`) nor custom sessions.

**Session note (A336, D289-4): `session_note` / `sessionNote`.** The note of one player row that
belongs to *this* session — the measurable target of a technique / try-hard block (A293), the
coach's pinned note — as opposed to the catalog's generic text. Planned rows: the A334
`overrides.notes.value` (its `was` goes back under "How to"). Custom / ad-hoc rows: the server adds
`session_note` at read (`custom_session.attach_session_notes`, from GET /api/week on unplayed
custom slots and GET custom `?date=`) when the stored custom session (`state.custom_sessions`,
the template the slot was added from) holds that text for the same exercise and it is no catalog
default, current or past (`default_notes_history.json`, D289-fix: a slot's copy carries the
default of the day it was added, so the row alone cannot tell). No template (deleted, generated
body-part session) → no session note; an A334 `overrides.notes` pin always is one. Read-time only,
never stored; `notes` itself is unchanged. Frontend: `lib/session-note.ts` → `GuidedExercise.sessionNote`,
shown by `SessionNote` under the prescription as **Target** (category `technique`) or **Note**.

**Units by module** (they differ on purpose — check before reusing a number):

| where | unit |
|-------|------|
| `prescription_defaults.grade_offset` (exercise catalog) | letters (×2 half grades) |
| limit-family feedback delta (`_grade_delta_for_feedback`) | half grades: very_easy +2, easy +1, ok 0, hard −1, very_hard −2 |
| endurance memory step (B289 group B, 2 concordant feedbacks) | ±1 half grade |
| limit memory (`LIMIT_*` constants, B365) | half grades |
| free-session presets (`free_session.offset_grade`) | half grades, Font ladder |
| outdoor pitch ladder (A265) | half grades |

Reference values (from literature):

| offset | meaning | typical exercises |
|--------|---------|-------------------|
| 0 | at limit | limit bouldering |
| -1 | one grade below | threshold, OTM, route intervals |
| -2 | two grades below | 4x4, technique drills |
| -3 | three grades below | linked circuits, moderate volume |
| -4 | four grades below | continuity, progressive ARC |
| -5 | five grades below | ARC, regeneration — trivially easy |

Semantics for boulder exercises: when `grade_relative` and the exercise uses problems/attempts, `reps` = max attempts per problem. The user may stop earlier if quality drops.

#### Taper fields (A281)

Emitted when a trip is declared, on the two weeks before `trip.start_date`.

| field | where | meaning |
|-------|-------|---------|
| `taper_volume_multiplier` | week-plan **day** | 0.6 (days T-14..T-8) or 0.4 (T-7..T-1). Absent = no taper. |
| `pretrip_deload` | week-plan **day** | day inside the 3-day no-hard window (T-2..T). Pre-existing field, window narrowed from 6 days by A281. |
| `taper_scaled_from` | resolved **prescription** | the catalog set count before scaling, so the reduction is auditable. |

Constants live in `macrocycle_v1`: `TAPER_TOTAL_DAYS` 14, `TAPER_WEEK1_VOLUME`
0.6, `TAPER_WEEK2_VOLUME` 0.4, `TAPER_NO_HARD_DAYS` 3.

**What the taper scales, and what it must not.** Only `sets`, and only for
exercises whose catalog `role` includes one of `main`, `accessory`,
`conditioning`, `technique`. Loads, grades and intensity percentages are never
touched — holding intensity while cutting volume *is* the taper (Bosquet et al.
2007, Med Sci Sports Exerc: −41/−60% volume, intensity and frequency constant,
ES 0.72 ± 0.36). Sets never fall below 1: frequency is the other thing a taper
must hold. A test session is exempt as a whole — its protocol is fixed.

Note the role check is an **allow-list**, deliberately: `max_hang_7s` carries
`role: ["main", "test"]`, so a deny-list on `"test"` would have exempted max
hangs from the taper everywhere — the one kind of work that most needs it.

---

#### `grade_scale` (emitted, render-only — B344)

The whole-grade ladder above is shared by Font and French (`6a/6b/6c/7a` ≡
`6A/6B/6C/7A`), so `step_grade` is correct for both — but it returns the
**canonical uppercase** value, and on a rope drill anchored to `lead_max_os`
that surfaced in the UI as `"6C"`. Uppercase `6C` reads as a Font *boulder*
grade (≈ 7a+ French): the string said something far harder than the `6c` French
actually prescribed.

`inject_targets` therefore also emits `suggested.grade_scale`, derived
deterministically from `grade_ref`:

| grade_ref | grade_scale |
|-----------|-------------|
| `lead_max_os`, `lead_max_rp`, `lead_pe_anchor` | `french` |
| `boulder_max_os`, `boulder_max_rp` | `font` |
| absent | `font` |

Same contract as `displayBoulderGrade`: the engine keeps its convention on the
wire, the client picks the casing (`displayPrescribedGrade` in `gradeUtils.ts`).
Nothing downstream branches on it, and an older cached payload without the field
renders exactly as before.

✅ **Changed in A291 (R6a, decision Daniele 2026-10-04):** the `+` of the
reference grade is no longer stripped before the offset — `lead_max_os = 7a+`
and offset −1 gives `6C+` (rendered `6c+`), not `6C`. Closes
B-LEAD-HALF-GRADE-ROUNDING, which B344 had left open as a methodology decision.

---

### 2.10.2 Working loads schema and feedback fields

The engine stores per-exercise progression state in `user_state.working_loads`.

#### `working_loads.entries[]` schema

Each entry tracks the last feedback and next suggested load for one exercise (optionally scoped by setup):

```json
{
  "exercise_id": "barbell_row",
  "key": "barbell_row",
  "setup": {},
  "last_completed": true,
  "last_feedback_label": "easy",
  "last_external_load_kg": 25.0,
  "next_external_load_kg": 27.0,
  "updated_at": "2026-01-05"
}
```

For `total_load` exercises (hangboard, weighted_pullup), entries also include `last_total_load_kg` and `next_total_load_kg`.

#### Anchored entries (B364)

For the four **anchored** exercises (`weighted_pullup`, `weighted_chinup`, `max_hang_5s`, `max_hang_7s`) of a **tested** athlete the entry is the WORKING load, never a max. `next_total_load_kg = last_total_load_kg + step` (kg label steps, measured fields first), plus the additive fields:

| Field | Meaning |
|---|---|
| `last_reps` | reps per set of the logged session (pulls) |
| `last_set_reps` | measured reps of the last set (AMRAP, stop one before failure), when given |
| `last_work_seconds` | hang duration of the logged session (hangs) |
| `last_hang_held_s` | measured hold of the last hang, when given |
| `phase_id_at_log`, `intensity_at_log` | phase and session intensity of the log — the read normalises the working load to today's phase/intensity |
| `escalation_anchor` | `{date, total_kg}` — start of the rolling 7-day window of the finger rise limit (≤ +5 % of the max) |
| `anchored` | `true` |

**`e2rm_total_kg`** (the B363 training re-base of the 2RM) is no longer written or read for a TESTED athlete (`scripts/migrate_b364.py` pops it there). For an untested athlete it stays the pre-B364 pull-up progression (written by `_apply_weighted_pullup_feedback`, read by `pullup_reference_2rm`), bit for bit. An entry is read only if `updated_at` is strictly after the official test date and ≤ 60 days old.

#### Anchored prescription (`suggested.anchored`, B364)

`inject_targets` (and every other consumer through `anchored_load`) writes `load_source: "anchored"` and `anchored: {source: working_load|phase_target, phase_id, intensity, floor, cap, clamped: cap|floor|fatigue_floor|null, pct_of_official, official: {protocol, total, one_rm?, total_at_duration?, date, source, age_days, confidence, converted}, guards: [{guard: heavy_pull_week|same_session_finger|finger_hard_recent, …}], pain?, fatigue?, no_date, deload?}`, plus `ceiling_note` when an easy label hits the cap. **A328 `deload`** (max hangs in a deload only): `{factor: 0.9, from_phase, from_total, from_clamped}` — the deload hang is `from_total` (the previous phase's prescription at intensity `hard`) × `factor`; `phase_id` reads `deload`, `clamped` is the deload's own (null unless the cut met the cap), never a `ceiling_note`. **Legacy, read as stored (never migrated, never written again):** `ramp: {n, factor, gap_days, source}` (before B413) or `{n, gap_days, in_reentry, source}` (B413 → B414) and the guard `reentry_sets` (B364 → B414: 5 max-hang sets in the first 2 exposures after a 14-day gap) — B414 removed the re-entry count with its last rule. The resolver fields `target_total_load_kg` / `added_weight_kg` / `assistance_kg` are overwritten with the same numbers. A tested athlete's assisted hang (non-anchored, tested < 30 days) gets `load_assist_kg` instead of the "re-test" `load_warning`.

#### `progression_counters` (B364)

- `stimulus_exposures: {finger_max|pulling_max|limit_power|power_endurance: [{date, exercise_id, session_id, total_kg, sets_done, sets_prescribed, is_test, evidence}]}` — the ONE persisted exposure registry, written by `apply_feedback`, one row per (date, exercise_id), pruned to 120 days.
- `retest_signals: {exercise_id: {count, last_date, dates, official_date}}` — measured early-retest evidence since the official test (reset when the test changes). Never enqueues a test.
- `hard_labels: {pulling|finger: [YYYY-MM-DD]}` — hard/very_hard days on anchored exercises (28 days kept); 3 in 14 days = fatigue → load at the phase floor.
- `pain_blocks: {fingers|elbow|shoulder|other: {score, from, until, source?, prev?}}` — read here, written by A295 (`source` = `date|session_id` of the log that wrote it, `prev` = the block it replaced).
- **Removed:** `max_hang_5s_hard_streak`, `max_hang_5s_easy_streak` (labels never schedule tests).

#### Custom session exercise `load_mode` (B364)

`custom_sessions[].exercises[].load_mode`: `anchored` | `fixed`, only meaningful for the anchored exercises; missing = `anchored`. `anchored` → the load is recomputed by `anchored_load` on the day played (`GET /api/custom-session/{id}?date=`, `GET /api/week`), with `stored_load_kg`, `load_source: anchored`, `suggested_external_load_kg`, `suggested_total_load_kg` added at read (plus `anchored`, `ceiling_note`; the stored `sets` are kept — B414 removed the re-entry set cap and its read-time `stored_sets`); `fixed` → the user's kg, `load_source: user_fixed`. The builder exposes the choice as «Auto / Fixed kg» and saves it.

**Tested gate (B364).** `retest_policy.official_max(...).tested` is true only for a `tests.*` entry (written by a test log) or, as fallback, a baseline with `source: test_session` — at any age since B414 (model A: before, also younger than 90 days; the 90 days are now the max's validity, `valid_until` / `expired` / `expiring`, informational). A baseline-only `source: test` is an onboarding/assessment self-report persisted by `estimate_missing_baselines` (`from_baseline: true`) and is NOT tested.

#### Limit-boulder family entries (B365)

Entries of the `climbing_limit_boulder` family (`limit_bouldering`, `board_limit_boulders`, `spray_wall_limit`, `system_board_limit`) are keyed `<exercise_id>|surface=<surface>` and carry `last_used_grade`, `next_target_grade` (Font) and `surface_selected`. The read side (`inject_targets`) treats the family as **one memory per surface**: the newest entry of any family exercise on the selected surface wins.

- **Trust window:** 180 days (the rest of `working_loads` keeps the 60-day gate). An older entry is not read as a grade, but still proves the athlete has climbed limit on that surface.
- **After a gap (B413, A4):** no re-entry discount any more, for everyone — after any gap the target is the memory (`next_target_grade`); past 180 days the LOWER of the anchor and that stale grade, so a longer absence never gives a harder target. The B365 re-entry (`base − 1 half grade` for 2 sessions) is gone.
- **Legacy re-entry fields** `reentry_base_grade`, `reentry_exposures`, `reentry_started_at`, `reentry_last_at`: no longer written or read; an old entry still holds its base in `next_target_grade` (read correctly without a migration), and the next write drops them (`_LIMIT_LEGACY_REENTRY_FIELDS`).
- **Anchor without memory:** `boulder_max_rp + grade_offset` on `gym_boulder`; 2 half grades lower on boards (`board_kilter`, `board_moonboard`, `board_other`, `spraywall`). Not applied to the Kilter benchmark fallback.
- **Floor/ceiling:** ±2 half grades around the best `last_used_grade` (grades actually climbed, never a target not yet sent) on that surface in the last 180 days. It clamps the memory. After a hard/very_hard at grade X the floor is at most X − 1 half grade: one bad session is absorbed, a run of failures walks the target down instead of pinning it.
- **Read-only consumers** (coach prompt, weekly report progression) quote `limit_next_target()` — the grade the card prescribes (after the floor/ceiling clamp) — not the raw `next_target_grade`.
- **Band:** `target_grade_low = target_grade − 2 half grades`, computed from the final target.

`suggested_boulder_target` gains the additive field `target_source` (`anchor` | `memory`; `reentry` and the `reentry` object are no longer emitted since B413). All the thresholds above are engineering constants (`LIMIT_*` in `progression_v1.py`), not literature values. Since A291 the limit feedback delta is in half grades too (easy on 7A → 7A+, it was 7B),  The anchor keeps the "+" of `boulder_max_rp` (7B+ + 0 → 7B+).

#### `working_loads.rules.adjustment_policy`

Default values (used when user has no custom policy):

| label | pct_range | midpoint |
|-------|-----------|----------|
| very_easy | [0.10, 0.20] | +15% |
| easy | [0.05, 0.10] | +7.5% |
| ok | **[0.00, 0.00]** | **0%** |
| hard | [-0.05, 0.00] | -2.5% |
| very_hard | [-0.15, -0.05] | -10% |

**B344 — `ok` is neutral.** It used to be `[0.00, 0.05]`, i.e. +2.5% on every
session. `ok` is not merely the modal answer: it is the value submitted at
**zero user input** (`feedback-dialog.tsx`: "Unrated exercises default to Ok";
`buildDialogFeedbackItems` ships `feedback_label ?? "ok"`), so closing a session
without rating anything signed a load increase on every exercise. With ~2 finger
sessions/week that compounds to ~+5%/week, against a ~2%/week adaptation rate
(Devise et al. 2022). "Giusto così" now means "same load next time".
**B428 (D291-03, 2026-12-17) revises it for the double-progression accessories:**
one `ok` still holds, the second COMPLETE `ok` (or done without a rating) in a
row on the same load and rep scheme takes one step up — a rep inside the range,
then the load (`ok_streak`, below). Hangs, finger work, anchored loads and 0 kg
keep "same load".

A user who has a **stored** `adjustment_policy` keeps their own values — the
change is to the default only, and `_rule_midpoint_pct` prefers the stored rule.

**B344 — minimum step.** `next_external_load_kg` is `base × (1 + pct)` rounded to
0.5 kg, with one guard: when `pct > 0` and the multiplier cannot move the value,
the load advances by `MIN_EXTERNAL_LOAD_STEP_KG` (0.5 kg) instead. Without it
`0.0 kg` was an **absorbing state** (0 × anything = 0, `very_easy` included), and
the whole small-load prehab regime was frozen (1.0 kg + `easy` = 1.075 → 1.0).
Deliberately **asymmetric**: there is no downward floor, because prehab loads are
already minimal. `last_external_load_kg` is unaffected — 0 kg remains a
legitimate recorded answer (B288).

#### `baselines.hangboard[]`

Shared baseline for all hangboard exercises:

```json
{
  "max_total_load_kg": 102.0,
  "edge_mm": 20,
  "grip": "half_crimp",
  "hang_seconds": 5,
  "load_method": "added_weight"
}
```

#### `baselines.pulling`

Shared baseline for pulling exercises (B121). Created from `assessment.tests.weighted_pullup_1rm_total_kg`:

```json
{
  "weighted_pullup_1rm_total_kg": 130.0,
  "bodyweight_kg": 77.0,
  "max_external_load_kg": 53.0,
  "source": "assessment",
  "updated_at": "2026-03-13"
}
```

Fields:
- `weighted_pullup_1rm_total_kg` — from `assessment.tests.weighted_pullup_1rm_total_kg`
- `bodyweight_kg` — from `bodyweight_kg`
- `max_external_load_kg` — derived: `1rm_total - bodyweight`
- `source` — `"assessment"` (estimated), `"test_session"` (from explicit test feedback)
- `updated_at` — ISO date

Affects:
- `weighted_pullup` (total_load): phase × intensity → % of 1RM
- `barbell_row` (external_load): `max_external_load_kg × 0.60`
- `dumbbell_row` (external_load, per dumbbell — B380): `max_external_load_kg × 0.30`
- `face_pull` (external_load): `max_external_load_kg × 0.15`

#### Suggestion fields per load_model

| load_model | suggested fields | source |
|------------|-----------------|--------|
| `total_load` | `suggested_total_load_kg`, `suggested_external_load_kg`, `suggested_rep_scheme` | baselines.hangboard / baselines.pulling → working_loads |
| `external_load` | `suggested_external_load_kg`, `suggested_rep_scheme` | working_loads → transfer → baselines.pulling → BW% fallback |
| `grade_relative` (endurance: `climbing_intervals`/`climbing_continuous`) | `suggested_grade`, `grade_ref`, `grade_offset`, `grade_source` | working_loads memory (B289) → assessment.grades + prescription_defaults |
| `grade_relative` (limit family: pattern `climbing_limit_boulder`) | `suggested_boulder_target` (with surface) | surface-keyed working_loads memory → boulder_max_rp anchor (B289 extends beyond limit_bouldering) |
| `grade_relative` (technique: pattern `technique_drill`) | `suggested_grade` (static only) | assessment.grades + prescription_defaults — no memory by design (B289 group C) |
| `bodyweight_only` | — | no suggestion needed |

#### Feedback fields required per load_model (UI-24)

When submitting `exercise_feedback_v1`, the frontend must include load/grade data for the engine to update working_loads:

| load_model | required feedback fields | notes |
|------------|------------------------|-------|
| `total_load` | `used_total_load_kg` **or** `used_external_load_kg` | engine derives the other from bodyweight |
| `external_load` | `used_external_load_kg` | — |
| `grade_relative` (limit family) | `used_grade`, `surface_selected` | surface-keyed entry, steps ±1/±2 per feedback |
| `grade_relative` (endurance) | `used_grade` | exercise_id-keyed entry; target steps ±1 only after 2 consecutive concordant feedbacks (B289) |
| `grade_relative` (technique drills) | — | `used_grade` accepted but deliberately not stored (B289 group C: the drill grade is comfort terrain, not a progression lever) |
| `bodyweight_only` | — | feedback_label only |

If these fields are missing, `apply_feedback` does a silent skip (no crash, no update).

---

### 2.10.2b Grade provenance and onsight evidence (A292, R6b)

Written **only** by `POST /api/assessment/confirm-grade` (and, for `manual`, by `PUT /api/state`):

| field | shape |
|-------|-------|
| `assessment.grades_source.lead_max_os` | `{source: "outdoor_confirmed" \| "manual", date, previous, evidence?: [{key, date, spot_name, name, grade, style: "onsight" \| "flash"}]}`. Absent = the onboarding value. |
| `assessment.grade_evidence_dismissed.lead_max_os` | the grade the athlete declined (lowercase French). Blocks proposals ≤ it, not harder ones. |
| `assessment.grade_evidence_worked_routes` | route keys (`"<spot name>\|<route name>"`, casefolded, B362 normalisation; a later explicit onsight/flash of an already-seen name gets `"…@<date>"`, `"…@<date>#n"` on the same day) the athlete marked **worked**: never evidence again. Capped at 500. |

Evidence route (`engine/grade_evidence.is_onsight_evidence`): lead (route `discipline`, else the
session's), exactly one attempt with `result: "sent"` **on lead** (A324: `rope_role` absent or `lead`; a
clean second / top-rope is never evidence, even logged `onsight`/`flash`, but its route still counts as
seen — a later lead of it is not a first go), `style` ∈ {absent, `onsight`, `flash`}, grade on
`GRADE_ORDER`, and — only when `style` is absent (inferred) — first appearance of its key in the
date-sorted log; an explicit `onsight`/`flash` is trusted over a name collision. The shared lower-level
predicate `is_first_go_send` also drives `compute_outdoor_stats`' onsight auto-detect.
Proposal: highest G with ≥ `MIN_ROUTES` (2) routes ≥ G on ≥ 2 distinct dates or spot names
(engineering constants); only if G > current OS, ≤ `lead_max_rp`, > dismissed. `all_in_trip` (every
supporting route inside a declared trip) is reported, not enforced. The outdoor log is never rewritten.
Confirm answer per route: `onsight` | `flash` | `worked`.

### 2.10.2c Limit log (A296, R6c)

`user_state.limit_log[]` — top level, append-only, capped at `LIMIT_LOG_CAP` (200, oldest dropped).
Written **only** by `progression_v1.apply_feedback` (limit-boulder family) and by
`POST /api/free-session/{id}/finish`; **not** in the `PUT /api/state` allowlist. A resubmitted
`(date, session_id, exercise_id)` replaces its entry (B197). Module: `backend/engine/limit_log.py`.

| field | shape |
|-------|-------|
| `date`, `session_id`, `exercise_id` | key of the entry (`exercise_id: null` for a free session) |
| `surface` | limit surface (`board_kilter`, `gym_boulder`, …) |
| `target_grade` | Font target prescribed that day (planned instance → this entry on resubmit → `_limit_target_state`) |
| `problems[]` | `{grade (Font), attempts 1-10, outcome: "sent" \| "high_point" \| "no_progress", sent_on_attempt?, crux_moves?, surface?, name?}`, max 8 per item (invalid rows dropped one by one) |
| `source` | `planned` \| `custom` (`custom_*`) \| `adhoc` (`generated_*`) \| `free` |
| `feedback_label`, `used_grade`, `next_target_grade` | what the item carried and the memory written |
| `reference_grade`, `step` (−1/0/+1), `step_reason`, `hard_attempts`, `warning?` | present when problems decided the step |
| `qualifies` | ≥ 2 problems at ≥ target (sent or high point) |
| `rp_proposal?` | `{grade, current}`: a send above `boulder_max_rp` on a non-board surface — proposed, **never written** |
| `qualifying`, `reason` | free entries only (`threshold` \| `toggle`) |

`step_reason` ∈ `sent_above_target` | `two_sends_at_target` | `progress_at_target` |
`first_session_without_progress` | `two_sessions_without_progress` | `hard_attempts_guard` | `reentry` (legacy rows only: B413 removed the limit re-entry).

Feedback item field `problems[]` (`exercise_feedback_v1`, limit family): with at least one valid row
the problems decide the step at reference R (the day's target): +1 half grade with ≥ 1
send at ≥ R+1 half or ≥ 2 sends at ≥ R; hold on any progress (send at ≥ R−1 half, high point at ≥ R,
crux moves at ≥ R); −1 half grade **only** when this session and the previous non-free entry on the
same surface both made no progress; never more than one half grade; more than
`HARD_ATTEMPTS_GUARD` (20) attempts at ≥ R−1 half → never up, `warning: hard_attempts_guard`.
Without problems the label path of §2.10.2 applies unchanged. All thresholds are ENGINEERING
CONSTANTS (no published source).

Free sessions: `free_sessions[].limit_session = {counted, reason: threshold | toggle | below_threshold
| no_target, target_grade, qualifying, toggled}` is stamped at finish on boulder surfaces
(`FreeSessionFinishRequest.is_limit_session` = the toggle). Climbs map to problems as
flash/sent → `sent`, attempted → `high_point`. Counted (≥ 2 climbs at ≥ the limit target of that
surface, or the toggle) → a `source: free` entry. A free entry never moves the target, never writes
`stimulus_recency` (A240/A213). Deleting the free session removes its entry.

Consumers: `stimulus.exposures` (a free entry IS the free `limit_power` exposure for a stamped
session — legacy unstamped sessions keep the RP − 2 threshold rule; a non-free entry with problems
is a fallback `source: "limit_log"` row, dropped when the week plan covers the day);
`stimulus.finger_hard_days` (a stamped free session that did not count is still finger-hard with
≥ 2 climbs at the OUTDOOR-HARD threshold); `key_sessions_v1.session_dose` (`dose: "limit_log"` on
`limit_power`: a custom/adhoc session with problems is full only when it `qualifies`, else partial
`limit_log_below_target`; catalog sessions and unlogged customs stay full on presence).
Read-time target outside the planner: `progression_v1.limit_grade_target` (custom `GET ?date=`,
builder proposal `grade_target`, adhoc/composer previews) and `limit_target_on_surface` (free).
`suggested_boulder_target.log_problems: true` tells the players to show the problem logger.
`limit_grade_target` also returns `surface_targets: {surface: {target_grade, target_grade_low}}`
for every `surface_options` entry (review A296): a custom session has no gym, so the custom player
shows a surface picker and posts the chosen `surface_selected`. In the players a problem row starts
with **no outcome** (`LimitProblemDraft.outcome = null`) and an unrated row is never sent;
`crux_moves` is editable on `high_point` / `no_progress` rows (dropped on a send). In one feedback
the day target is fixed per surface by the first limit-family item, so a second limit exercise on
the same surface is judged against the same target.

A299: the read-time target is attached also by `GET /api/week` to not-yet-played custom / generated
slots (`week._with_custom_anchored_loads` → `custom_session.attach_limit_targets`, same as `GET
custom ?date=`), so every player recomputes it; it is never stored (a value round-tripped by the
client is recomputed). The coach adhoc preview carries `resolved_for_date` (the day its read-time
values were computed for; the client shows a preview target only when it equals its own today).
Weekly report section `limit_sends[]` = `limit_log.sends_by_surface(state, free_sessions, since,
until)`: `{surface, max_grade_sent, sends, sources[], target_grade}` per boulder surface, from
non-free limit-log problems with outcome `sent` + finished free boulder climbs `flash`/`sent` (free
log entries skipped: they copy the same climbs); `target_grade` = target of the last non-free entry
of the week on that surface. The post-session dialog sends `used_grade` / `problems` /
`surface_selected` through the same `limitFeedbackFields` as the guided player.

### 2.10.3 Test source taxonomy (`assessment.tests_source`)

Every scalar in `assessment.tests.*` has a companion entry in `assessment.tests_source` recording whether the value came from a real measurement or an estimate. The sidecar shape is parallel to `assessment.tests`: same keys, one of two string values.

Allowed values:

- `measured` — scalar came from a real test (in-app test session, or user-entered value at onboarding).
- `estimated` — scalar was derived from a grade table, pullup 1RM conversion, or another proxy. Also the silent default when the key is absent.

Default policy: readers MUST treat missing keys as `estimated`. No migration is run — legacy state without `assessment.tests_source` behaves exactly as if every key were `estimated`. Writers only mark the specific key they touch; unrelated keys are left alone.

Example state blob:

```json
"assessment": {
  "tests": {
    "max_hang_20mm_7s_total_kg": 150.0,
    "max_hang_20mm_5s_total_kg": 150.0,
    "repeater_7_3_max_sets_20mm": 20
  },
  "tests_source": {
    "max_hang_20mm_7s_total_kg": "measured",
    "max_hang_20mm_5s_total_kg": "measured",
    "repeater_7_3_max_sets_20mm": "measured"
  }
}
```

Writer sites:

- `onboarding.py::_build_tests_source` — marks every user-entered scalar at onboarding; dual-writes the 7s/5s hang sibling (they share a single input in the form).
- `progression_v1.py::_update_test_from_log` — every branch that writes a scalar to `assessment.tests` calls `_mark_measured(key, ...)` alongside it.

Reader sites that gate on source:

- `progression_v1.py::_estimate_hangboard_baseline` Priority 0 — if `tests_source["max_hang_20mm_7s_total_kg"] == "measured"`, use the scalar as baseline directly (stamping `source="test"` + `updated_at`). Otherwise fall back to grade / pullup estimate (writing `source="estimated_from_*"` + `estimated_at`).
- `week.py::get_week` freshness map — `_recent_test_dates` is populated for finger / repeater / pulling axes only when the corresponding `tests_source` entry is `"measured"`. Estimated scalars never suppress legitimate retests.

Reader sites intentionally source-agnostic:

- `assessment_v1.compute_assessment_profile` (all 5 axes) — radar math stays source-blind. An estimated scalar is better than `None` for UI.
- `resolve_session.suggest_max_hang_load` fallback — builds a baseline-shaped dict when `baselines.hangboard` is empty. Gating would downgrade UX (no suggestion at all); keep source-blind.
- `planner_v2._pick_pulling_test_session` — uses `max_pullups_bw` presence as a routing signal (BW vs weighted pull-up), not a freshness signal.

Origin: D214 / D-TESTUSER-VERIFY §5 (F1 + F3 closure).

---

### 2.11 Category

`category` is a coarse grouping for UI display and reporting. It is NOT used for selection filtering.

Allowed values:

- `warmup_general`
- `warmup_specific`
- `main_strength`
- `strength_accessory`
- `power_endurance`
- `endurance`
- `core`
- `prehab`
- `mobility`
- `flexibility`
- `technique`
- `conditioning`
- `complementary`
- `test`
- `test_measurement` *(specific measurement/benchmark exercises within test sessions)*

---

### 2.12 Focus (technique drills)

`focus` describes the primary technical focus of a technique drill exercise. Only exercises with `role: ["technique"]` use this field.

Allowed values:

- `footwork`
- `body_position`
- `movement`
- `constraint`
- `relaxation`

---

### 2.13 Unilateral flag

`unilateral`: boolean. When true, the exercise is performed one limb at a time.
The resolver must prescribe sets for each hand separately.
Working loads and baselines are tracked per-hand when unilateral is true.

Currently used by: loading pin exercises (`lp_*`).

---

## 3) Templates schema (panoramic, v1)

Session templates define complete training sessions. Module templates define reusable blocks within sessions.

Verify with: `python _archive/scripts/audit_templates.py`

### 3.0 Canonical session template_ids (42)

Sessions live in `backend/catalog/sessions/v1/`. Each produces a full resolved session.

- `arms_shoulders_handstand_lunch` *(strength_general, gym — A318 lunch, family `arms_shoulders`: overhead press right after the warm-up, then floor core, lateral raise, triceps and curl (C290: both `phase_anchor` per phase, see `upper_push_arms_lunch`), and the handstand pair at the end (toe pulls, then the wall hold — B417 `order: last`); RIR 1-2, dumbbell loads per dumbbell; B413: floor core = side plank + hollow, or the tested athlete's ladder levels via `ladder_pin` — lateral, L-sit → rollout)*
- `boulder_circuit_gym` *(volume_climbing, gym — C286: one technique drill right after the warm-up, `sticky_feet`, with one measurable target; C287: the main block picks aerobic drills only — ARC, pyramid, 1-on-1-off, long threshold — and the session is not a power-endurance key session)*
- `complementary_conditioning` *(strength_general, home)*
- `core_training` *(core, home)*
- `deload_finger_touch` *(finger_max_strength, gym or home, hangboard — A328 (D288 R3): the deload's one finger exposure; finger warm-up, `max_hang_7s` 3 × 7 s at the previous phase's working load −10 % with ≥ 3 s in reserve (`anchored_load._deload_hang`), easy climbing pinned with `pin_exhausted: skip` (skipped at home), finger prehab; `finger` but not `hard`, intensity `medium`; placed by the deload form for a tested athlete only)*
- `deload_recovery` *(home)*
- `easy_climbing_deload` *(gym — light climbing for deload weeks)*
- `endurance_aerobic_gym` *(aerobic_capacity, gym)*
- `finger_aerobic_base` *(home)*
- `finger_endurance_short` *(home)*
- `finger_maintenance_gym` *(finger_strength_endurance, gym)*
- `finger_maintenance_home` *(finger_strength_endurance, home)*
- `finger_strength_home` *(finger_max_strength, home)*
- `flexibility_full` *(flexibility, home)*
- `handstand_practice` *(handstand_skill, home)*
- `heavy_conditioning_gym` *(strength_general, gym)*
- `legs_maintenance_lunch` *(strength_general, gym — C274 lunch: goblet squat, RDL, foot-strength block; C275: strength dose 4×6 / 3×6 at RIR 1-2 + A/B core block; B413: hollow block on the rollout ladder via `ladder_pin`, Bulgarian split squat rest 60 s; B414: `squat_main` is the pin chain back_squat → goblet_squat — back squat (`equipment_required: [barbell]`) where there is a barbell, goblet squat with dumbbells only, same dose 5×6, 4 sets in deload; C289: `core_rotation` is no longer an A/B block — pin chain `cable_woodchop` → `pallof_press`, 3×8 per side, `pin_exhausted: skip`; C290 (D291-09): `single_leg` is a `phase_anchor` block — Bulgarian split squat in strength & power, performance and deload, reverse lunge in base and power endurance, `intensity_max: high`)*
- `lead_tryhard_gym` *(technique_lead, gym — C276: falls 8-10' + 2 lead routes with a declared rule, pinned, needs `gym_routes`, not hard / not finger, in no phase pool)*
- `legs_strength` *(strength_general, home)*
- `limit_boulder_gym` *(limit_projecting, gym — C286: finger ramp-up on the hangboard `hang_rampup_progressive` (skipped without a hangboard, `pin_exhausted: skip`) and one technique drill right after the warm-up, `no_readjust_drill`; A333: block `finger_max_maintenance`, `max_hang_7s` 3 × 7 s (180 s rest) at the anchored phase load after the ramp-up, `active_when` power_endurance / performance and a tested finger max, skipped without a hangboard)*
- `lower_body_gym` *(strength_general, gym)*
- `power_contact_gym` *(contact_strength, gym — C286: finger ramp-up `hang_rampup_progressive` (skipped without a hangboard) and the technique drill `tech_hard_target` right after the warm-up)*
- `power_endurance_gym` *(power_endurance, gym — B414: ONE PE block, `pe_boulder` (id kept for the phase-anchor history) with the `gym_routes` preference: route intervals where there are routes, otherwise one PE boulder drill from the phase rotation; `finger_endurance` with `intensity_max: medium` (sub-max hangs, never the 7/3); the PE drills carry a one-technique-rule-per-set cue; C286: the technique drill `tap_and_place` right after the warm-up)*
- `prehab_maintenance` *(prehab_shoulder, home)*
- `pulling_strength_gym` *(pulling_strength, gym)*
- `regeneration_easy` *(regeneration, gym)*
- `route_endurance_gym` *(aerobic_capacity, gym — C286: technique drill `lead_precision_feet_above_bolt` right after the warm-up, skipped without rope routes)*
- `route_projecting_gym` *(route_projecting, gym — C276: opens with a 2-3 fall block right after the warm-up)*
- `strength_long` *(finger_max_strength, gym)*
- `technique_focus_gym` *(technique_footwork, gym)*
- `treadmill_hiit_4x4` *(conditioning, gym — C274 lunch: 4x4 VO2max intervals, `tags.hiit`; B413: floor core via `ladder_pin` — rollout → L-sit, lateral one level below the athlete's (`level_offset: -1`); C289: no lateral block, `core_anti_rotation` pinned on `pallof_press` → `side_plank`)*
- `treadmill_zone2_cardio` *(conditioning, gym — C274 lunch: Zone 2 incline walk + hip mobility; C286: 35-min walk + floor core — hollow hold on the `hollow_plank` ladder, arch hold on the `posterior_chain` ladder — via `ladder_pin`)*
- `test_lp_max_5s` *(finger_max_strength, test)*
- `test_lp_repeater` *(finger_strength_endurance, test)*
- `test_max_hang_5s` *(finger_max_strength, test — legacy 5s)*
- `test_max_hang_7s` *(finger_max_strength, test — MVC-7, D85)*
- `test_max_hang_pullup` *(finger_max_strength + pulling_strength, test — A319: both max tests in ONE session, placed by the retest policy's PASS 3a only when no day has two ordered slots: general warm-up, finger warm-up, max hang 7s, the weighted pullup 2RM after a 5' rest, then hang to failure, L-sit, hip flexibility, wrist curl, cool-down; inline blocks copied from `finger_max_strength_test` / `pulling_strength_test`; needs hangboard + pullup_bar + weight)*
- `test_max_weighted_pullup` *(pulling_strength, test — A319: needs pullup_bar + weight; B414: its 2RM block (`pulling_strength_test.main`) and the one of `test_max_hang_pullup` declare `pin_exhausted: skip` — without weights the 2RM is skipped, never replaced by another pull)*
- `test_pullup_bw` *(pulling_strength, test)*
- `test_repeater_7_3` *(finger_strength_endurance, test)*
- `upper_body_weights` *(strength_general, home)*
- `upper_push_arms_lunch` *(strength_general, gym — C274 lunch: chest press, triceps, biceps; C275: bench 4×6 (B381: dumbbell bench; C286: barbell `bench_press` again, `fallback_exercise_ids: [dumbbell_bench_press]`), pinned dumbbell curl, optional ring push-up on the push ladder, A/B core block; B413: hollow block on the L-sit ladder via `ladder_pin`; C290 (D291-09): `triceps` is a `phase_anchor` block on pattern `elbow_extension` (no equipment preference — a soft preference runs before the rotation and would pin it), one exercise per phase, never the arms lunch's in that phase — push lunch / arms lunch triceps: base and power endurance overhead extension / skull crusher, strength & power skull crusher / cable pushdown, performance and deload cable pushdown / overhead extension (the pre-C290 exercises, so a phase in progress keeps its lift); the push lunch keeps the pinned `bicep_curl` (the only curl with `stress_tags.fingers: none` — C275 guard), the arms lunch's `biceps` rotates hammer curl (strength & power, performance, deload) / reverse curl (base, power endurance); without a tested baseline P0 picks freely in the same pools)*
- `yoga_recovery` *(flexibility, home)*

#### Session-level optional fields

- `supplementary`: `bool` (default `false`). Non-climbing session offered in the Quick-Add "supplementary" list (`_get_supplementary_sessions`), filtered by `_SESSION_META.location`. In no phase pool: the planner never places it on its own.
- `tags`: `object` (default `{}`). Planner-facing flags of the catalog session, copied onto the resolved session: `test` (a test session), `hard`, `finger`, and **`hiit`** (C274) — a systemically hard interval session with no finger load. `hiit` lives **only** in the catalog (not in `_SESSION_META`), so every reader has one source; it does **not** count toward the hard / finger cap. Only `treadmill_hiit_4x4` carries it. **Read it only through `stimulus.is_hiit_session(session)`**: plan slots carry only hard/finger/test, so `session_flag(s, "hiit")` returns False for it; the accessor checks an explicit slot `tags.hiit`, then the catalog tag by `session_id`, then any exercise with `recency_group: conditioning_hiit` (custom / ad-hoc sessions). `treadmill_hiit_4x4` is also the one allowlisted exception to `_SESSION_META` `hard == intensity in {high, max}`.
- `intent.primary_goal: "conditioning"` (C274): general cardio (treadmill Zone 2 / HIIT). Not in the A291 map, so its closed-loop category is `complementaries` — treadmill cardio is not climbing endurance.
- `compatibility.slot`: `lunch_short` marks a session that fits a 45-minute gross lunch break (`time_budget.target_duration_min` ≤ 35, `hard_cap_min` 45 for the C274 sessions).
- **`selection.primary.pin_strict`** (C274, boolean, default absent = false; B414: the alias of `pin_exhausted: fail`, honoured on template blocks too): when the pinned `exercise_id` needs equipment that is not available, the block is **failed** (block `status: failed`, `chosen_by: pin_strict_incompatible_failed`, session `resolution_status: failed`) instead of being delegated to P0. For blocks where any substitute would change the session's meaning. Today: `treadmill_hiit_4x4.hiit_intervals` (without it P0 picked an easy incline walk and reported success) and, since C276, the rope-route blocks `lead_tryhard_gym.falls_block` / `route_feet_rule` / `route_pump_rule` and `route_projecting_gym.falls_primer`.
- **`selection.primary.fallback_exercise_ids`** / **`selection.primary.pin_exhausted`** (B414, B381-FALLBACK; on a template block the same keys sit on the block next to `exercise_id`): a pin is an ordered **chain** — `exercise_id`, then `fallback_exercise_ids` (list of exercise ids), in catalog order. `resolve_session._resolve_pin_chain` takes the first candidate whose equipment is available (`_pin_equipment_ok`: equipment only, as every pin — no recency, weekly seed, rotation or location, so the same movement every time); a candidate missing from the catalog is logged and skipped. Any candidate keeps `chosen_by: explicit_exercise_id` (so `ladder_pin`, the A298 ladder and the A290 overrides treat it as the pin); `p0_trace.pin_index` / `pin_rejects` (`{exercise_id, reason: equipment | not_in_catalog}`) appear only on a block that declares fallbacks. `pin_exhausted` says what happens when no candidate passes: `p0` (default = absent, the B261 behaviour: P0 with the block's own filters, never bypassed), `skip` (block `status: skipped`, `chosen_by: pin_exhausted_skip`, resolution stays `success`) or `fail` (= `pin_strict: true`: block `failed`, `chosen_by: pin_strict_incompatible_failed`). A first pin with role `test` that cannot run is always skipped (B261), and never has fallbacks. Without the two keys the output is exactly the pre-B414 one. Catalog lint in `test_b414_pin_chain.py`: every fallback exists, is active, is not library-only, matches the block filters, is reachable (needs equipment no earlier candidate already covers), `pin_exhausted` valid and never together with `pin_strict`.
- **`active_when`** (A333, module key, optional — inline block or template reference in a session's `modules`): `{phases?: [<phase_id>…], tested?: "finger" | "pulling"}`. The module exists only when every condition holds: the macrocycle phase of the session date (progression_v1 `_get_current_phase_id`, the reading of `deload_sets`) is in `phases`, and the athlete has a tested official max on that axis (`retest_policy.is_tested`). Fail-closed: no state or date, an unknown key or axis, `phases` not a list → the module is absent. An inactive module leaves nothing in the output (no skipped block), so the other phases resolve bit for bit as without it. Read by `resolve_session._module_active`; first user `limit_boulder_gym.finger_max_maintenance`.
- **`ladder_pin`** (B413 D4, top-level key of an INLINE session block — never in `selection`, never on a template block): `{families: [<bw ladder family>…], level_offset?: int ≤ 0}` (`level_offset`: no catalog block uses it since C289, the engine keeps it). On a block whose `selection.primary.exercise_id` pin resolved (not `pin_strict`, not a test), a **tested** athlete with an entry gets his ladder level instead of the pin: the families in order, then the pinned exercise's own family; in each, his level (R12 cap) shifted by `level_offset` (floor L0), then downwards (`bw_progression.pin_plan`), first that passes every block filter (`_bw_candidate_ok`) — only the level the pin asks for is exempt from the exercise's `phase_affinity`, the pinned exercise always passes. Never a hanging or heavy-pull level (`is_guarded_level`), one family per session (`used_families`), a family with no entry is skipped; none → the catalog pin, bit for bit (untested athletes and athletes without an entry). **Pin floor**: a SEEDED level (`seed_history` / `seed_test`) on the pinned exercise itself never prescribes less than the catalog dose (sets and reps-or-seconds, deload applied; `suggested.bw_ladder.dose.pin_floor`), and the closed loop steps from that floored dose, not from the seed (`bw_progression._seed_lifted_to_shown`: a seeded entry on an engine row is lifted to the row's prescribed dose, same level, never lowered, not in deload), so an "ok" never brings the next lunch below the one just done; a level moved by feedback or set by hand wins. **Notes**: a row the ladder moved (other exercise or other dose) carries the chosen exercise's own notes. A `level_offset` row is deliberate: `ladder.level_offset`, no `switch` proposal, no measure (mastered level → its feedback never moves the ladder). `picked_by: resolver_v0.2/ladder_pin`. Today on the floor-core blocks of the five lunches: `arms_shoulders_handstand_lunch` (lateral; L-sit → rollout), `treadmill_zone2_cardio` (C286: hollow; posterior chain, `arch_hold` — a library entry pinned only here), `treadmill_hiit_4x4` (rollout → L-sit; lateral with `level_offset: -1`, so the Copenhagen level is never on two consecutive days with the arms lunch), `legs_maintenance_lunch` (rollout), `upper_push_arms_lunch` (L-sit); the hollow blocks fall back to the hollow ladder. Pinned by `test_b413_lunch_core_ladder.py` and the ladder-on golden `b413_lunch_golden_cases`.
- **`order`** (C276, module key, optional; values `"after_warmup"` and, B417, `"last"`): `after_warmup` places the exercise of that block right after the warm-up / activation exercises, `last` at the end of the work (before any trailing cooldown), whatever the phase sort says (`source.order` on the instance, applied by `exercise_ordering.enforce_ordering_constraints`, constraints 6 and 7). Absent = generic phase sort. Today `after_warmup`: the fall blocks of `lead_tryhard_gym` and `route_projecting_gym`, the press of `arms_shoulders_handstand_lunch` (A318) and the finger warm-up, max hang and 2RM blocks of `test_max_hang_pullup` (A319: the 2RM right after the max hang, before the secondary measurements, in every phase); `last`: the handstand pair of `arms_shoulders_handstand_lunch` (B417, Daniele 2026-10-25: «Handstand solo alla fine»).
- **Pinning a library entry** (C274): a library-only exercise (role `library`, C272) may enter a catalog session only through an explicit `selection.primary.exercise_id` pin — never through a role / domain / pattern filter. Today: `toe_flexor_isometric` and `edge_calf_raise_bigtoe` in `legs_maintenance_lunch`, `lead_precision_feet_above_bolt` and `lead_technique_under_pump` in `lead_tryhard_gym` (C276) (pinned by `test_c269_exercise_reachability`).
- `boulder_fallback`: `string | null` (default `null`). Session_id of a boulder-discipline equivalent session, used when the user triggers the ephemeral "Boulder only" override (A210) on a rope-dependent session. Allowed values: any valid session_id in the boulder pool, or `null`. Only non-null for sessions whose core block requires `gym_routes` (currently: `endurance_aerobic_gym` → `boulder_circuit_gym`, `route_endurance_gym` → `boulder_circuit_gym`, `route_projecting_gym` → `limit_boulder_gym`).

### Canonical module template_ids (19)

Module templates live in `backend/catalog/templates/v1/`. These are reusable blocks composed into session templates.

- `antagonist_prehab` *(C290, D291-10: `antagonist_push` is no longer pinned on `pushup` — role accessory, pattern `push_up`, `rotation: ab` with `ab_pool` [pushup, ring_pushup, pike_pushup]: a tested athlete alternates two of them week by week (per session) and the A298 ladder stage doses them at his level; an untested athlete gets a free pick among the `push_up` exercises his equipment allows)*
- `cooldown_stretch`
- `core_short`
- `core_standard`
- `deload_recovery`
- `finger_aerobic_endurance`
- `finger_max_strength`
- `finger_max_strength_test`
- `finger_max_strength_test_lp`
- `finger_strength_endurance`
- `finger_strength_endurance_test`
- `finger_strength_endurance_test_lp`
- `general_warmup`
- `pulling_strength_compound`
- `route_projecting_main`
- `pulling_strength_test`
- `pulling_strength_test_bw`
- `warmup_climbing`
- `warmup_strength`

---

## 4) Progression / feedback vocabulary (v1)

### 4.1 Feedback labels

Canonical `feedback_label` values:

- `very_easy`
- `easy`
- `ok`
- `hard`
- `very_hard`

These values are used by `actual.exercise_feedback_v1[]` and by progression state (`last_feedback_label`).

Legacy compatibility is deterministic and one-way (`difficulty` is legacy, `feedback_label` is canonical):
- `too_easy` -> `very_easy`
- `easy` -> `easy`
- `ok` -> `ok`
- `hard` -> `hard`
- `too_hard` -> `very_hard`
- `fail` -> `very_hard`
- legacy booleans (`too_hard=true` or `fail=true`) -> `very_hard`
- unknown/missing feedback -> `ok` **for display only** (`canonical_feedback_label`). A295: progression, difficulty, feedback log, report and coach read `measured_feedback.feedback_rating(item, contract)` instead, where missing feedback is **not rated** (`None`).

**Feedback contract (A295, R4)** — `log_entry.feedback_contract`:
- `2` (every current client): `feedback_label` is OMITTED when the athlete did not rate the exercise (never `null`, never a default `ok`). The router drops `null` / unknown labels with a warning.
- absent (legacy client): a legacy `ok` is the old zero-input default and counts as **not rated**; other labels keep their meaning.
- **Not rated** = working load held at the load used (`next = used`), `last_feedback_label: null`, `last_rated: false`; left out of the session difficulty, `feedback_log.exercise_feedback`, fatigue `hard_labels` and the report distribution.
- **B413 (D3, A1) — a DONE item with no rating counts as `ok` and never lowers a memory** (`measured_feedback.unrated_done`: no label, no measure, done by `bw_ladders.ladder_row_done`). Bodyweight ladders: +1 step (§4.8). Loads and grades (anchored, total / external / pin / double progression, endurance, limit): when the value written would be below what the memory proposed for that session — the app's own read without its temporary cuts (`anchored_load(..., temporary_cuts=False)`: no heavy-pull / same-session / finger-hard guard, no fatigue floor; generic loads: the fresh memory value in its own window) — the entry stays as it was and only its date moves (`progression_v1._keep_unrated_memory`); a stale memory is not protected, the pain block is unchanged, the +5 %/7 d escalation anchor is kept. Endurance: a done unrated session resets the concordance streak like `ok`. A rated `ok` with a lower load used still follows the load used; a measure without a label is data and may lower. A legacy `ok` (no `feedback_contract`) counts as unrated.

**Measured fields per item (optional, A295)**: `last_set_reps` (int 0..20; pull-ups: AMRAP stopping one short of failure on the last set; double progression), `hang_margin` (`failed` | `0-2` | `3-5` | `>5` seconds left on the last hang), `hang_held_s` (number, guided player only: timed overhold of the last rep, capped client-side at target + 6 s), `target_reps` (int, the double-progression target the client showed). Router-attached: `prescribed_sets`, `prescribed_work_seconds` (with `prescribed_reps`, same three sources). `completed_reps` is sent only by the repeater tests (B133) — no longer a copy of `completed_sets`. Out-of-range values are dropped with a warning (200, never a 4xx: an outbox retry must not stick).

**Target result (A337, D289-4 phase 2)** — item field `target_result: {done: int, of: int}` (`exercise_feedback_v1`, optional): the athlete's result against the row's own target (A336 `session_note` — a coach target on a custom row, a note pinned by hand on a planned row, A334), always «done of of», e.g. `{"done": 4, "of": 6}` = 4 of 6 blocks sent. Asked only on rows that show the Target box — a non-empty `session_note` on a `technique` row (B423: a «Note» box — warm-up, cooldown, pinned reminder — never asks; `rowAsksTargetResult`), skippable: sent only when the athlete set `done`, on a row that was played — Done, or at least one set counted (a row stopped part way keeps it and goes `completed: false`; a row with nothing done sends nothing), the same rule in the guided player, the custom session player and the feedback dialog. The app's «of» field never changes `done` (it fires per keystroke): while `done > of` the input warns and nothing is sent. Bounds (`backend/engine/target_result.py`): integers only (a boolean, a float or a string is not one), `1 <= of <= TARGET_RESULT_OF_MAX` (30), `0 <= done <= of`. Cleaned by the router (`target_result.sanitize_item`, called by `measured_feedback.sanitize_log_entry`): anything invalid drops the whole key with a warning (200, never a 4xx), extra keys inside the object are dropped, `null` is dropped silently. Stored as-is with the item in the session slot's `actual_exercises`; the only way to change it is the pencil edit of that session's feedback (a resubmit). **Record-only:** progression, closed loop, key sessions, planner, replanner, macrocycle and resolver never read it (test). The one reader is the athlete context (`target_results`, §4.6). Documented in `resolved_day_log_entry.v1.json` → `$defs.exerciseFeedback`.

**Measure kind** (`measured_feedback.measure_kind`, explicit allowlists; exposed as `suggested.measure` by `inject_targets` and as `exercise.measure` on custom / generated rows at read time, never stored):
- `last_set_reps`: `weighted_pullup`, `weighted_chinup` (not in a test session);
- `hang_margin`: `max_hang_5s`, `max_hang_7s`, `max_hang_10s`, `horst_7_53` (not in a test session);
- `dp_reps` (double progression): external_load / total_load prescribed in reps without a work time, not a hang pattern, not loading-pin, not a test, not the pulls above. Never: `pinch_block_training`, `one_arm_hang_assisted`, `max_hang_ladder`.
- `dp_reps` also exposes `suggested.target_reps` + `suggested.dp_range [lo, hi]` (`lo` = prescribed reps, `hi = lo + max(2, round(0.25·lo))`) and `suggested_rep_scheme` `"{sets}x{target}"` when the target is above `lo`.
- **`load_rescale`** (B427, D291-02; `suggested.load_rescale` in the plan and the body-part picker, `exercise.load_rescale` on a custom row read through `custom_working_load`, never stored): `{from_kg, from_reps, to_reps}` — present only when the working load of a `dp_reps` exercise was rescaled at read time because the prescription's rep target (`to_reps`, from `dp_target_for`) differs from the entry's `dp_target_reps` (`from_reps`); `from_kg` is the stored load, the suggested kg is `from_kg × rep_factor(from_reps) / rep_factor(to_reps)` (anchored table, sets not part of it; dumbbells on the 2 kg grid; weighted dip on the total). Absent = the stored load as is.

**Session pain (A295)** — `log_entry.pain = {score: 0..3, site: fingers | elbow | shoulder | other | null}` (site only from score 2; null → `other`). Written to `progression_counters.pain_blocks[site] = {score, from, until}`: score 2 → 7 days, score 3 → 14 days (a milder later report never shortens a block); score 1 is only recorded (`session_completion_log[].pain`, `feedback_log[].pain`). Zones: `fingers` = `stress_tags.fingers` medium/high (limit bouldering included), `elbow` = `stress_tags.elbow` medium/high, `shoulder` = `shoulder_sensitive` contraindication + weighted pull-up / chin-up / dip, `other` = every loaded exercise (the anchored four included). Read side (by date, deterministic): −10 % on the zone's suggested load, finger hangs ≤ 85 % (score 2) / 80 % (score 3) of the official 7 s max, `suggested.pain_flag: true` + `suggested.pain`; anchored exercises through `anchored_load` (pain before the floor). Upward double-progression steps, upward anchored steps and `retest_signals` are frozen on the zone. Score 3 adds a `limitation_suggestions[]` row with `source: "pain"` (B38 mechanism).
*A295 review:* every upward step on the zone is frozen (measured / labelled hangs outside the anchored four and the plain label path included). Loading-pin per-hand loads (`suggested.right_hand|left_hand`) get the same cut, finger lifts capped at 85/80 % of that hand's max. **No compounding:** under a block the write holds the pre-block value — `working_loads.entries[].pain_hold = {key: date|session_id, next_before}` (snapshot for idempotent replays); the pre-block value is the load used with exactly the read-side cut undone (ratio of the reads of that date without/with the block), bounded by the load used and the unpained read; down steps (hard, failed) apply to it. **Correction:** a log carrying `pain` first strips from every block chain what its own `date|session_id` wrote, then applies the new score (0/1 clears it); a log without `pain` leaves the blocks untouched. Test sessions get `pain_flag` without a cut (`flag_only`). The retest policy adds day blocker `blocked:pain` / `blockers[].code: "pain"` (pain ≥ 2 on the axis zone in the 7 days before, or a block still running; finger = fingers/other, pulling = elbow/shoulder/other).

**Working-load entry fields added by A295**: `last_rated`, `last_set_reps`, `dp_target_reps`, `dp_range`, `dp_last_outcome` (`reps_up` | `load_up` | `label_load_up` | `hold` | `label_up` | `label_down` | `hard_repeat_down` | `ok_streak_reps_up` | `ok_streak_load_up` | `pain_freeze` | `not_completed`; B427: `hard_repeat_down` = a hard / very_hard `label_down` on the same used load as the previous one → one more hard step down; B428: `ok_streak_reps_up` / `ok_streak_load_up` = the second complete «ok» in a row → target +1 rep, at the top of the range load +2.5 % and target back to `lo`; B409: `label_load_up` = measured success rated easy / very_easy → load +5 % / +10 % now and target back to the bottom of the range, never on prehab or finger-loading work; every load change of a dumbbell exercise — `load_unit` `per_dumbbell`, or `implement` whose equipment is a dumbbell — lands on the 2 kg dumbbell grid, `DUMBBELL_STEP_KG`), `applied {key: "date|session_id", base_before}` (idempotency: the same session recomputes from the snapshot, so a replay is a no-op and a pencil correction applies), `hard_streak {n, load}` (B427, D291-01: consecutive hard / very_hard `label_down` outcomes on the same used `load`; from `n` = 2 the extra step; absent when cleared by any other completed outcome; part of `base_before`), `ok_streak {n, load, reps}` (B428, D291-03: consecutive COMPLETE sessions rated `ok` or not rated, no measure, no pain block, on the same used `load` and prescribed `reps` (`lo`); complete = every prescribed set counted, or without counts the B414 done rule (a catalog session's Done; never a player session); never finger-loading work, never 0 kg added load; at `n` = 2 the step, then the key leaves the entry; any other outcome — a session not completed included — clears it; part of `base_before`), `last_hang_margin`, `last_hang_held_s`, `escalation_anchor` (non-anchored hangs too). An out-of-order log (older than the entry) never rewrites a measured entry.

**Session difficulty (A295)** — `measured_feedback.derive_session_difficulty`: fatigue-cost-weighted mean of the **rated** items only, written only when they cover ≥ 50 % of the session's fatigue cost (skipped items excluded); otherwise `difficulty` is absent from `feedback_log[]` / `session_completion_log[]`, `GET /api/week` sets no `feedback_summary`, and a resubmit without a rating never erases a rated one. Weekly report: `difficulty.avg_label` is `null` when nothing was rated, `difficulty.unrated_count` counts the sessions without a difficulty; monthly `feedback_summary` uses the bucket `unrated` instead of a fake `ok`.

### 4.2 Grade surfaces

Canonical boulder surfaces for progression targeting:

- `board_kilter`
- `board_moonboard`
- `board_other`
- `spraywall`
- `gym_boulder`

Used in:
- `suggested.suggested_boulder_target.surface_options[]`
- `suggested.suggested_boulder_target.surface_selected`
- progression keying for grade-based updates.

### 4.3 Test queue contract keys

When present, `user_state.test_queue[]` entries use canonical keys:

- `test_id`
- `recommended_by_date` (`YYYY-MM-DD`)
- `reason`
- `created_at` (`YYYY-MM-DD`, derived from feedback/log date; no wall-clock)

**B364:** feedback labels no longer write this queue (the two-hard / two-easy max-hang enqueue is removed); only the retest policy (A289) schedules tests, from `progression_counters.retest_signals` and the calendar.

Current canonical `test_id` values:
- `max_hang_7s_total_load` (D85: was `max_hang_5s_total_load`)
- `weighted_pullup_2rm` (D84: was `weighted_pullup_1rm`)
- `max_pullups_bw` (D84b: bodyweight pull-up gate test)
- `repeater_7_3_max_sets_20mm`
- `lp_max_lift_5s`
- `lp_repeater_7_3`

### 4.4 Stimulus families, exposures and the retest primitives (A288)

Defined once in `backend/engine/stimulus.py` and `backend/engine/retest_policy.py`
(pure, read-only). Every later brief imports these values instead of redefining them.

**Stimulus family** (`stimulus.EXERCISE_FAMILY`, one family per exercise, derived from the catalog):

| Family | Rule | Members |
|---|---|---|
| `finger_max` | domain `finger_max_strength` on a defined edge | max_hang_5s, max_hang_7s, max_hang_ladder, horst_7_53, one_arm_hang_assisted, lp_max_lift_5s, lp_max_lift_7s, lp_short_lifts, lp_max_test_5s (NOT min_edge_hang, max_hang_10s, lp_max_lift_10s) |
| `pulling_max` | externally loaded vertical pulls | weighted_pullup, weighted_chinup |
| `limit_power` | pattern `climbing_limit_boulder` (no warm-up) + `campus_ladder` (no campus_sprint_endurance) | limit_bouldering, board_limit_boulders, spray_wall_limit, system_board_limit, campus_* |
| `power_endurance` | domain `power_endurance` | four_by_four_bouldering, linked_boulders(_circuit), route_intervals, threshold_climbing, emom/otm_bouldering, thirty_thirty_intervals, route_linked_laps, route_on_the_minute |

**Exposure row** (`stimulus.exposures`): `{date, family, exercise_id, session_id, source, evidence, is_test, sets_done, sets_prescribed, used_total_load_kg, used_external_load_kg}`.
- `source`: `week_plan` | `archive` (A221 `week_archive`) | `free` | `registry` (`progression_counters.stimulus_exposures`, written from B364 on).
- `evidence`: `measured` (logged entry that is done by `stimulus.row_done`, §4.8 "Done") | `planned` (done session without logged entries).
- Exposures are counted in distinct **days**. Outdoor days are not family exposures.

**Finger load tier** (A327, `stimulus.finger_load_of(session)` → `high` | `low` | None): stored `tags.finger_load` (custom / generated sessions since A327, `session_tags.derive_finger_load`, only when `finger` is True) → `_SESSION_META[sid].finger_load` (catalog sessions are read by id; the plan never carries the field) unless `tags.finger` is an explicit False → `finger` True without a tier = `high` (sessions stored before A327) → finger-hard exercises under stale tags = `high` → None. Week-plan session `tags` may now hold `finger_load` next to `hard` / `finger` / `test`.

**Finger-hard exposure** (A327, `stimulus.is_finger_hard_exposure`): the unit of the weekly finger cap — a session whose exercise list carries a finger_max / limit_power stimulus or a `FINGER_FATIGUE_EXTRA_IDS` / `FINGER_HARD_LIBRARY_IDS` / `FINGER_HARD_CLIMB_IDS` exercise; without a list (a planned catalog slot), finger AND hard flags. A session finger + hard only through its tags (repeaters, intermittent hangs at 60-80 % to failure) is not one. **Max-hang session** (A327, `stimulus.is_max_hang_session`): delivers the finger_max family.

**Finger-hard day** (`stimulus.finger_hard_days`), `reason`: `finger_hard_session` (tags/`_SESSION_META` finger+hard, or a session delivering `finger_max`/`limit_power` — custom sessions included — or carrying a `FINGER_FATIGUE_EXTRA_IDS` hang: min_edge_hang, max_hang_10s, lp_max_lift_10s, which are finger-hard but not `finger_max` exposures, a `FINGER_HARD_LIBRARY_IDS` drill — `three_attempt_comp` — or, A327, a `FINGER_HARD_CLIMB_IDS` exercise — `route_redpoint_attempt`, indoor rope redpoint attempts, finger-high by Daniele's answer 4) | `outdoor_hard` (a route with no discipline in a `both`/unset outing is classified by grade scale: uppercase Font letter = boulder) | `free_limit` (finished free sessions only: `finished_at: None` is skipped). Logged entries count only when really done (`stimulus.counted_entries`), for heavy pulling too.

**Hard-climb threshold** (OUTDOOR-HARD): redpoint − `HARD_CLIMB_GRADE_STEPS` (2) steps on the engine ladder, `+` grades included (lead 8a+ → 7c+, boulder 7C → 7B). A free boulder session is a `limit_power` exposure with ≥ `FREE_LIMIT_MIN_PROBLEMS` (2) climbs at/above it.

**Retest primitives** (`retest_policy`):
- Protocols: `max_hang_7s_total_load`, `max_hang_5s_total_load`, `weighted_pullup_2rm`.
- `official_max(...)` → `{protocol, family, total_kg, date, age_days, fresh, tested, source, test_id, seconds, source_seconds, converted, one_rm_kg, bodyweight_kg, edge_mm, grip, stored_confidence, valid_until, expired, expiring}`. `tested` = source `test`/`test_session`, at ANY age (B414 model A; before B414 also age < `TEST_FRESH_DAYS`). `fresh` = age < `TEST_FRESH_DAYS` (90), informational. B414: `valid_until` = test day + `TEST_FRESH_DAYS` − 1, `expired` = as_of after it, `expiring` = as_of within `EXPIRY_WARNING_D` (14) days before it, inclusive; a non-test max (self-report) has `valid_until: null`, `expired` / `expiring` false. Nothing switches off at the expiry: it only drives the "Do the test / Postpone the expiry" proposal.
- `test_confidence(...)` → `confidence`: `high` | `low` (computed: < 2 exposure days in the 21 days before) | `None` (no family, e.g. repeater). The stored `confidence` field is informational only. From B364 the test log stores the computed value on `tests.*[]` (+ `confidence_basis {exposures, window_start, window_end, min_required}`, `delta_pct`, `trend`: `stable` (|Δ| < 5 %) | `up` | `down`, `previous_date`) and on the baseline (`baselines.hangboard[0].confidence`, `bodyweight_at_test_kg`; `baselines.pulling.confidence`).
- Re-entry: B413 (A4) removed the 0.90 / 0.95 load factors, B414 (2026-11-07) the last rule (`anchored_load.REENTRY_MAX_HANG_SETS` 5, also in `adhoc_builder`) and with it `reentry_step`, `REENTRY_GAP_D`, `REENTRY_EXPOSURES` and `ramp_for`: nothing in the engine counts a re-entry any more. A294's `reduced_reentry_dose` (no campus proposal) counts its own exposures (`count_exposures`, 21 d). `extra_dates` (B364) adds days the view cannot see (the `tests.*` dates).
- Constants: `FINGER_GAP_H` 48, A327 `FINGER_HARD_WEEKLY_MAX` 3 / `MAX_HANG_WEEKLY_MAX` 2 / `CRAG_BLOCK_MIN_DAYS` 2 / `CRAG_BLOCK_FINGER_H` 72 (engineering constants, D288 R1/R2; `complementary_v1.OUTDOOR_END_HOUR` 18), `RETEST_BLOCK_H` 72, `PULL_TEST_BLOCK_H` 48, `HEAVY_PULL_PCT_1RM` 0.85, `LOW_CONF_RETEST_D` 28 (A319: the floor of the early retest only — no longer the gap after a low-confidence test), `HIGH_CONF_RETEST_D` 42 (A319: the gap after any test), `VERY_HARD_BLOCK_D` 3, `PRE_TRIP_BLOCK_D` 10, `RETEST_BLOCKED_PHASES` (performance, deload), `HANG_PCT_PER_S` 0.015.

### 4.4b Closed-loop stimulus categories (`stimulus_recency`, A291)

`closed_loop_v1.STIMULUS_CATEGORIES` (closed set): `finger_strength` | `boulder_power` | `endurance` | `complementaries`. Written by `apply_day_result_to_user_state` into `stimulus_recency.<category>`; read by `report_engine` (stimulus balance) and `body_part_picker` — never by the planner. Not the same thing as the A288 stimulus **families** above.

Since A291 a session's categories come from the session catalog's `intent.primary_goal` (planned sessions in the week plan carry `intent: null`, so the old intent branch never fired):

| primary_goal | categories |
|---|---|
| `limit_projecting`, `contact_strength` | boulder_power + finger_strength |
| `finger_max_strength`, `finger_strength_endurance` | finger_strength |
| `power_endurance`, `aerobic_capacity`, `aerobic_endurance` | endurance |
| `route_projecting` | endurance + complementaries |
| anything else (technique_*, strength_general, core, regeneration, …) | complementaries |

The 2 catalog sessions without a primary_goal are mapped explicitly: `finger_aerobic_base`, `finger_endurance_short` → finger_strength + endurance. The planner tag `finger` always adds finger_strength. Ids the catalog does not know (custom, ad-hoc, outdoor) use the legacy substring rule, where `power` no longer matches `power_endurance` (power_endurance_gym used to count as boulder_power).

**Weekly report only (B383):** the stimulus balance does not use that substring rule for custom / generated sessions: it categorises them from their exercises (`report_engine.exercise_stimulus_categories` — A288 family `finger_max` → finger_strength, `limit_power` → boulder_power + finger_strength, `power_endurance` → endurance, `pulling_max` → complementaries; otherwise the exercise domains through the table above; warm-up/cooldown → nothing; category `conditioning` → complementaries). A session takes its climbing categories when it has any, else complementaries. A crag day the athlete climbed counts once per category: lead → endurance, boulder → boulder_power.

### 4.5 Retest decisions and retest status (A289)

`retest_policy.retest_decisions(state, week_start, *, today, finger_device, archived_weeks, outdoor_rows)` — the only scheduler of tests of a **covered** axis (`finger` with a hangboard, `pulling`; covered = `official_max(...).tested`, i.e. a real test at any age since B414). `None` when nothing is covered (planner byte-identical). Output stored, with the placement outcome, in `week_plans[*].profile_snapshot.retest_decisions` `{version, week_start, applied, covered_axes, required_sessions[], skipped[], already_scheduled[]}`.

- `required_sessions[]`: `{kind: "test", axis, session_id, protocol, trigger, reason, earliest_date, allowed_dates, required: true, order, paired_with, last_test_date, confidence, gap_days}`; in the snapshot each one also carries `status: placed|skipped`, `placed_date`, `placed_slot` or `skip_reason`. `gap_days` is 42 (A319), 28 on an `early_retest` row. A319: a pair placed as the combined session gives two rows, one per axis, both `session_id: test_max_hang_pullup`, the same `placed_date` / `placed_slot`, `combined: true` (additive, only on those rows) and `paired_with: null`; each keeps its own `axis`, `trigger`, `reason`, `earliest_date`, `order`, `confidence`, `last_test_date`.
- `trigger` (closed set): `end_of_phase` (last week of strength_power) | `cycle_start` (first week of a macrocycle) | `maintenance` (`MAINTENANCE_RETEST_D` = 84 days after the last test) | `early_retest` (`EARLY_RETEST_SIGNALS` = 2 measured days in `progression_counters.retest_signals` against the current official test; earliest = last test + 28 days, the day after the last signal). **Legacy:** `end_of_phase_slipped` (the one-week slip of the end-of-phase test, A289 "option B") is never produced since A319 — only snapshots written before it carry it, and they are read as stored. **A320:** `postponed` — a test the athlete postponed, due from their `until` on (lowest priority; reason "You postponed this test to <until>.", §4.5b).
- Gap (A319): `HIGH_CONF_RETEST_D` 42 days after **any** test — the confidence is computed and shown, it no longer moves a date (`retest_gap_days` keeps its parameter for the callers). `LOW_CONF_RETEST_D` 28 only for `early_retest`. An end-of-phase week the gap keeps out of reach is `blocked:gap` (no slip): the next test comes with the next trigger. **A319 review:** a trigger the gap keeps out of the week (`end_of_phase`, `cycle_start`) yields to `early_retest` when the early retest's own first day (last test + 28, the day after the last signal) falls in the week — the measured evidence is not pushed to the week after (row `trigger: early_retest`, `gap_days: 28`). Confidence: the stored one when it carries `confidence_basis` (computed by a test log or by the B364 migration), else `test_confidence` with the archived weeks.
- `skipped[].skip_reason` / `week_plans[*].skipped_tests[].reason` (with `source: "retest_policy"`, `required: true`, `trigger`): `blocked:gap` (also an end-of-SP week out of reach, A319) | `blocked:phase` (performance, deload) | `blocked:trip` (≤ 10 days before a trip or during it) | `blocked:very_hard` (very_hard feedback in the 3 days before) | `blocked:pain` (A295: pain ≥ 2 on the axis zone in the 7 days before, or a pain block still running) | `no_placement_slot` (PASS 3a found no day/slot) | `blocked:no_paired_slot` (the hang was placed alone: no day for the pair nor for the combined session — A319, the pull-up is never put on another day; A319 review: also the pull-up whose hang is kept on a day of the week it cannot join). **A320:** `declined` (the athlete declined the test — a stored record, or a policy test they removed / replaced in that week's plan) | `postponed` (a week entirely before the athlete's `until`); the `skipped[]` / snapshot row carries the `declined` view (§4.5b), and both are decided before the phase, gap and already-scheduled checks. They are decisions, not placement failures: the SkippedTestsCard does not show them. **Legacy:** `slipped:gap` + `slipped_to_week` (pre-A319 snapshots only, never produced).
- Day blockers (hours → whole calendar days, slot ignored): hang test — no finger-hard day (`stimulus.finger_hard_days`, customs and outdoor-hard included) in the **3** days before (inclusive: a finger-hard evening 3 days earlier is ~60 h, A289 review), no finger-hard session left on the same day; the historical PASS 3 also keeps its finger tests (repeater) out of those 3 days; pull-up test — no heavy pulling (`retest_policy.is_heavy_pulling_session`) the day before or on the same day. For the pull-up, 48 h exactly (two days earlier) does not block.
- **B400 — PASS 3a reads the merged week.** Inside the week every PASS 3a rule (same day, the 3 days before the hang test, the 48 h finger gap on both sides, heavy pull before the pull-up test, hard cap and hard spacing) is evaluated on the week **as the B369 merge will save it**: `planner_v2._merge_preview`, the real `_merge_user_content` (the call A305's `_week_view` makes) of the generated days with `existing_week_plan`. The user's sessions the merge puts back count (a key re-schedule, a custom, a quick-add, a moved session), the engine sessions it drops do not, and a day it copies wholesale (lived days, today with a done session) counts as it was. Before today only **done** sessions count (B390); from today on every session but a skipped stub — **a skipped session never blocks**. "Today" there is the policy's `as_of` (the day the decisions were taken on: GET /api/week passes the server's date) when it comes before the planner's `today`, which is the regeneration floor ("regenerate from tomorrow / next Monday" → `preserve_before`): the days in between are copied wholesale by the merge and are still ahead, so their planned sessions count (B400 review: with "from tomorrow" a hang test landed the morning after tonight's finger-hard session). The guards (GET /api/week) count every non-skipped session, past unmarked ones included: a test placed after a past finger-hard session never marked is flagged there although the planner did not count it. The hard cap counts distinct hard days of that view (lived days and the user's included) plus crag days. Predicates: `is_finger_hard_session`, `is_pulling_hard_session`, `session_flag` (finger / hard); a malformed (non-dict) entry the merge copies back is ignored. No test on an other-sport day (`day_intensity_reduced`, as PASS 1). No plan of this week being regenerated → the view is the generated week (unchanged). The historical PASS 3 and PASS 1/2 stay alert-only next to the user's sessions (A301).
- `already_scheduled[]` `{axis, date, trigger}`: a not-done, not-skipped test of the axis is already planned from today on — in another week, or (B400) in the week being regenerated when the merge keeps it: a test the user owns (`user_owned.is_user_owned`: moved, forced, re-scheduled…) or a test on a day the merge copies wholesale (today with a done session, a day the user owns wholesale). The engine's own tests of the regenerated week do not count: the regeneration replaces them. B400 review: PASS 3a checks the merged view too — a live test of a required axis the merge keeps (on a day between `as_of` and the floor, which the policy cannot see) is not placed again and gets a snapshot `already_scheduled` row (no `required_sessions` row, no `skipped_tests` failure); its partner is placed alone, `paired_with: null`. **A319 review:** the partner of a test kept on a day of **this** week — the merge's row or the policy's own `already_scheduled` (a test the user moved, a day copied wholesale) — goes on that day only, in the pair's slot order, or waits: the pull-up `blocked:no_paired_slot`, the hang `no_placement_slot`. Never on another day: "regenerate from tomorrow" on the lone hang's day used to put the 2RM two evenings later (the 22/10 + 24/10 shape). A kept test in another week is another week's decision.
- `as_of` (B400 review): the policy's today, PASS 3a's lived-day boundary (see above). Not stored in the snapshot.
- `axes[axis].done_in_week` (B414, A289-TEST-DONE-IN-WEEK): a test of the axis done inside the week closes it — `status: not_due`, decided before the declines, the triggers and the gap. Either a real test dated in the week (the max is read at the END of the week for this check only; the coverage and the rest of the row are still read on Monday), or a test session of the axis (`AXIS_TEST_SESSIONS_ALL`, the combined one under both axes) marked `done` in the week's plan with no values logged: then also `result_missing: true` and the max stays the old one until the values are entered. A `skipped` test session does not count. `axes` is not stored in the snapshot.
- `locked_slots[]` `{date, slot}` / `locked_dates[]` (A289 review): slots that `regenerate_preserving_completed` will refill with the old plan's done/skipped sessions, and today when it holds a done session (copied wholesale). PASS 3a never places a test there.
- `skip_reason: deferred:earlier_week` (+ `deferred_to_week`): the test was already due in an earlier week (from the current one) that is not generated yet — it waits for that week, so the week a test lands in does not depend on which week is opened first.
- Paired test day: when both axes are due, one day, hang in an earlier slot than the pull-up. B400 review: the same order holds against a test of the other axis the merge keeps on that day (the user moved it there): a lone pull-up never goes in a slot before a kept hang, a lone hang never after a kept pull-up (a kept test without a slot ranks last) — and, A319 review, never on another day than the kept test (see `already_scheduled[]`). **A319 — never two days:** no day with two ordered slots → ONE slot of one of the shared allowed days with `test_max_hang_pullup`, under the rules of both tests (finger-hard 72 h, 48 h finger gap, same-day finger-hard and pulling-hard, 48 h heavy pull) and with hangboard + pullup_bar + weight at the slot's location; its entry's `explain` carries `retest:finger:<trigger>` and `retest:pulling:<trigger>` with each reason (a single or paired entry keeps `retest:<trigger>`). Still nothing → the hang alone (its own days), the pull-up `blocked:no_paired_slot`; no hang day → both `no_placement_slot`. A combined test (planned, kept by the merge, user-owned, removed by id) counts for **both** axes: `AXIS_TEST_SESSIONS_ALL` lists it under both, PASS 3a reads it through `_test_sid_axes`.

`retest_policy.retest_status(state, today, ...)` → `GET /api/week/{n}.retest_status` (additive, live on every GET, absent when the athlete has no test): `{as_of, stable_band_pct: 5.0, covered_axes, axes: {finger|pulling: {axis, covered, protocol, official_total_kg, test_date, age_days, tested_until, valid_until, expired, expiring, confidence, confidence_exposures, confidence_min_exposures, trend: stable|up|down|null, delta_pct, previous_date, earliest_retest, signals: {count, needed}, fatigue, next_test, next_test_reason, declines, plan_edit_declines}}}` (A320: the last two on covered axes only, §4.5b). `earliest_retest` (A319): the first day any test of the axis may come — test date + 42; with ≥ 2 measured early-retest signals, the early retest's first day (test date + 28, the day after the last signal) when that comes sooner, so the "not before" never contradicts a projected test. `tested_until` (B400): the last day the official max still counts as tested (test date + `TEST_FRESH_DAYS` − 1, i.e. + 89 days); `null` when the axis is not covered. B414 (model A): the axis stays covered after it — `valid_until` is the same day, `expired` / `expiring` the official_max flags; `tested_until` is kept for the clients that read it. `next_test`: `{date, session_id, source: planned|projected, trigger, reason, week_start?, blockers[]}`; `blockers[].code`: `very_hard` | `trip` | `recent_finger` | `heavy_pull` | `pain` (live flags on a planned test — the engine never moves it). `next_test_reason` when `next_test` is null: `after_cycle_end` (B414: the projection reached the end of the macrocycle — no test is due after it) | `not_tested_recently` (defensive since B414: a real test no longer stops covering the axis) | `blocked:phase` | `blocked:gap` | `blocked:trip` | `blocked:very_hard` | `not_due_within_horizon` (`STATUS_HORIZON_WEEKS` = 16) | `no_placement_slot` / `blocked:no_paired_slot` (read from the snapshot of a generated week) | `not_in_plan` (the week is generated without the test, e.g. before A289 — a cached week is never regenerated, so it is not projected there) | `missed` (placed on a day already past, not done; B414: a week where the test was done — logged, or its session marked done — is `not_due` and never reaches this reading) | `declined` / `postponed` (A320, §4.5b; a generated week whose test the athlete removed or replaced reads `declined`, no longer `not_in_plan` / `missed`). A320: a week flagged `_stale` is regenerated on its next read, so the projection treats it as not generated (the policy is asked again there) — a decline, or its undo, shows before the week is reopened. Precedence (B400): the projection keeps the **last real skip** it met; when it reaches the end of the macrocycle (B414; before B414 the 90-day expiry of the official max), that skip stays the reason (before B400 it was overwritten with `not_tested_recently`, which the card shows as "not due yet") — `after_cycle_end` only when no skip came before. A320: a `declined` / `postponed` skip met before any due week outranks every other reason. Only axes whose official max comes from a real test appear (`tests.*`, or a `test_session` baseline): an onboarding estimate never produces a row. The manual 6-week reminder is hidden only when **both** axes are covered.

**Macrocycle position** (`backend/engine/macro_position.position_on`): `{phase_index, phase_id, week_in_phase, phase_weeks, abs_week, total_weeks, phase_start, phase_end, is_last_week_of_phase, next_phase_id, before_start, after_end, paused}` — pause-aware (A223), same rule as `deps.current_phase_and_week`.

### 4.5b Retest declines (A320)

The athlete (or the coach, with the athlete's OK) declines the **pending** test of one axis ("not this test") or postpones it ("not before date X"), and no regeneration puts it back until something new justifies it. Engine: `retest_policy` reads the records (`axis_declines`, `axis_request`, `_axis_week_decision`); `backend/engine/retest_declines.py` (pure) owns them; API: `POST /api/retest/decline`, `POST /api/retest/extend` (B414), `POST /api/retest/request` (B414), `DELETE /api/retest/decline/{axis}` (docs/API_ENDPOINTS.md).

**B414 (B414-3) — "Do the test".** The same list holds the athlete's **request** of a test — record `{axis, kind: request, trigger: requested, official_date, macrocycle_start, requested_at, source}` (`retest_policy.DECLINE_KIND_REQUEST`; `RECORD_KINDS` = the three kinds). **Not a decline**: every reader filters by `kind` — `axis_declines` keeps `decline` / `postpone` only (so the decisions' `declined` views, `retest_status.declines`, the CLI / coach decline lines never show a request), `_postponed_until` reads postpones only (a request never extends the validity), `retest_declines.remove` (DELETE) leaves requests alone, `axis_request` reads the active one (same axis, `official_date` = the official max — the requested test makes it inert; a decline dated after it wins). The athlete's latest word wins in `upsert`: a request ends the axis' declines and postpones, a decline or a postpone ends its request. Policy: trigger **`requested`** (`TRIGGER_REQUESTED`, text "You asked for this test.") from `requested_at` on, in every week of the macrocycle until the test is logged, before every natural trigger; never `blocked:phase` except in a deload (`REQUEST_BLOCKED_PHASES` = `deload`: its hard cap is 0, the planner never places a hard session there); the gap after the last test (42 d) and every day guard still apply (PASS 3a: 72 h finger-hard, 48 h heavy pull). An implicit plan-edit decline counts under a request only for a test dated from `requested_at` on (`plan_edit_removal(since=...)`): a test the athlete took out before asking does not stop the request, one removed after asking declines that week again. `retest_status.axes.<axis>.request` = `{requested_at, source}` | null (covered axes). API: `POST /api/retest/request` (a test already in the plan → nothing written; macrocycle over → `cycle_ended`, nothing written).

**B414 (A246) — "Schedule test week".** The confirm of the 6-week reminder sets `initial_tests_requested` to the ISO Monday of NEXT week (`True` stays the onboarding / start-new-cycle value, read in the first week of the base phase): `GET /api/week` injects the tests (`inject_tests`, PASS 3) when generating that week, also mid-cycle; inert once that week is past. `start-new-cycle` and a full regen (`POST /api/macrocycle/generate` without `from_phase`, "Restart macrocycle") drop `test_reminder_postponed_to` / `test_reminder_skipped_until` (absolute week numbers of the old cycle, which hid the reminder for the whole new one); an incremental regen keeps them (same start date, same numbering).

**B414 (B414-2) — "Postpone the expiry".** A postpone is also the extension of the max's validity: `official_max(...).valid_until` = the later of the test day + `TEST_FRESH_DAYS` − 1 and the `until` of the axis' active postpone of that test (`extended: true`); `expired` / `expiring` follow it. A postpone needs no pending test any more: with nothing planned or projected its record carries the trigger **`expiry`** (`retest_policy.TRIGGER_EXPIRY`, never a scheduling trigger — from `until` the test is due as for any postpone). A320's `until_after_expiry` is gone: one postpone reaches at most `EXTENSION_MAX_D` (42, engineering constant) days past the later of today and the current `valid_until` (`until_too_far`, 422); repeatable with no total cap — a new postpone **replaces** the axis' active ones (`previous_until` in the new record; a `retest_postponed` event `{axis, until, previous_until, trigger, source}` in the user's event log on every real write). `POST /api/retest/extend` is the app's one button: both covered axes to the same day, `weeks` ∈ `EXTENSION_WEEKS` (2 | 4 | 6, default `EXTENSION_DEFAULT_WEEKS` 4) after the later of today and their latest `valid_until` (the 42-day cap counts from that same day for both axes — `build_record(cap_from=…)`, so the axis tested first never refuses 6 weeks). DELETE undoes it (validity back to test + 89). A new test makes the record inert.

- **State `retest_declines`** (top-level list, A320). Endpoint-owned like `milestones` / `custom_sessions`: not in `EMPTY_TEMPLATE`, not writable through `PUT /api/state` (422 "Unknown state keys"), read as `state.get("retest_declines") or []`; absent = no declines (no migration, `schema_version` unchanged; an import must carry a list). Record `{axis: finger|pulling, kind: decline|postpone, trigger, official_date, macrocycle_start, until, previous_until (B414, postpone only), reason, note, declined_at, source}`:
  - `trigger` — the pending trigger normalized (legacy `end_of_phase_slipped` → `end_of_phase`); B414: `expiry` on a postpone made with no pending test. Declining or postponing a pending `postponed` test is keyed on the postpone behind it (its trigger and macrocycle), so the new record replaces it.
  - `official_date` — the official max the record applies to; `macrocycle_start` — the macrocycle it was declined in; `until` — postpone only (ISO date, after the athlete's today and after the pending test's own day — a postpone never brings a test forward —, B414: at most `EXTENSION_MAX_D` days past the later of today and the axis' `valid_until`; it is also the max's extended validity), else null. `previous_until` (B414) — postpone only: the `until` of the active postpone it replaced (null for the first; absent on records written before B414).
  - `reason` (closed set `retest_policy.DECLINE_REASONS`) `fatigue | injury | illness | travel | schedule | not_needed | other`; `note` — optional free text ≤ 200 chars, **stored only**: never in the decisions, the snapshot, `retest_status`, the athlete context or the coach prompt.
  - `declined_at` — the server's ISO date; `source` (closed set `DECLINE_SOURCES`) `app | coach | cli`. The `declined` view reads a reason / source outside its set (a record carried in by an import, which only checks the list) as `other` / null.
  - Upsert key: axis + official_date + trigger (+ macrocycle_start for `end_of_phase` / `cycle_start`); a record whose `official_date` is no longer its axis' official max is pruned at the next upsert. A `decline` — and, since B414, a `postpone` — also ends the axis' active postpones — the athlete's latest word wins: the pending test is never before a postpone's `until`, so declining it declines the test the postpone had put off (kept, the postpone brought it straight back as `postponed`). The response's `replaced` is the record with the same key, else the postpone the new record ended.
- **Active** record = same axis and `official_date` = the official max the policy reads that week. A new test makes it inert: the next trigger proposes the test again.
- **Matching / re-proposal.** `decline` suppresses its own trigger kind — `end_of_phase` / `cycle_start` only in the macrocycle it was declined in (the next cycle's cycle start comes back); `early_retest` is suppressed by **any** active decline until `EARLY_RETEST_SIGNALS` (2) measured signals are dated after `declined_at` (signals already there never override a decline); another kind still fires (an end-of-phase decline does not stop the 84-day `maintenance`). `postpone`: every week entirely before `until` is `skipped` / `postponed`; from the week holding `until` on, the test is due from `until` with trigger `postponed` in every covered week until a new test (a natural trigger that is not declined keeps its own name; the first allowed date is never before `until`); the usual phase / gap / trip / very_hard / pain / day blockers apply.
- **Never uncovered.** A declined axis is `skipped` with `skip_reason: declined | postponed` and a `declined` view `{axis, kind, trigger, reason (code), declined_at, until, source}` (+ `previous_until` on a B414 postpone) — never `None`: `None` would uncover it, and the legacy PASS 3 / `test_queue` would schedule the test (and `GET /api/week` show the 6-week reminder again). `retest_decisions` copies `declined` into `skipped[]`; PASS 3a copies the row unchanged into the snapshot and its `skip_reason` / `trigger` into `skipped_tests` (planner_v2 unchanged).
- **Implicit decline (plan edit).** A policy test (`AXIS_TEST_SESSIONS_ALL[axis]`; the combined `test_max_hang_pullup` counts for both axes) the **athlete** removed or replaced in week K — the plan's removal records: `remove_session`, a day override (partial, or whole-day by its `replaced_slots` matched against the snapshot's `placed_date` / `placed_slot`), an `add_planned_session` key re-schedule in its place, a move that overwrote it — declines that axis for **week K only**: `skipped` / `declined` with `declined: {source: plan_edit, kind: decline, trigger, reason: null, declined_at: <the removed session's date>}`. Not a move of the test itself (it still exists: B400 counts it where it landed), not an automatic A315 re-schedule (`auto`), not the athlete taking back an extra test of their own (`removed_owned`) while the policy's test is still to do in the week — the policy's test the athlete moved and then removed still is one. Derived from the plan every time (`retest_policy.plan_edit_removal`), never stored. It is read before a stored decline or postpone of the same week, so the regenerated snapshot always carries the `plan_edit` row: a slot-only record keeps matching through it, and a `DELETE` of the stored record never reopens the week. The regeneration does not put the test back on another day of K (B382's D1 does not apply to it). `DELETE` does not undo it: the athlete puts the test back with an explicit add — a test of the axis the athlete owns in week K, still to do from today on (added, forced or moved; not done, not skipped — a past one never done is no way back), lifts the implicit decline, and B400 counts that test where it is (`already_scheduled`). The app itself offers no such add (quick-add holds no test session): today the way back goes through the coach (`/api/replanner/events`).
- **Never replaced by a key re-schedule.** `key_sessions_v1._replaceable` (A294 proposals, A315 automatic application) never takes the slot of a test the policy placed (`retest_policy.is_policy_test`: PASS 3a's `retest:<trigger>` / `retest:<axis>:<trigger>` explain stamp, the only writer): only the athlete declines a test. A test of an axis the policy does not cover (historical PASS 3, `test_queue`) is read as before — an untested athlete's proposals stay byte-identical.
- **`retest_status.axes.<axis>`** (covered axes): `declines` = the `decline_view` of each active stored record (every field from a closed set or an ISO date: a record carried in by an import passes no free text); `plan_edit_declines` = `[{week_start, declined_at, session_id, source: plan_edit}]` for each hot week from this Monday on whose decision is the implicit decline (a removal in a week where nothing is due is a fact of the plan, not a decline: not listed). `next_test_reason` `declined` | `postponed`; a `postponed` test projected from `until` shows `trigger: postponed`.
- **Athlete context — expiry, extension, request (B414-6, `VERSION` b414.2).** `maxima[<protocol>]` adds `valid_until` / `expired` / `expiring` (the `official_max` flags). Retest CLI line, after the official max: `, massimale valido fino al <date>` | `, PROROGATO al <date>` (postponed expiry) — plus `, SCADE il <date> — proponi: fai il test o posticipa la scadenza` while expiring — or `, SCADUTO il <date> — proponi: fai il test o posticipa la scadenza; non si azzera niente`; a request adds `RICHIESTO il <requested_at> («fai il test» dell'atleta)`. Coach block: `; tested max valid until <date>` (+ ` (expiry postponed by the athlete)`, + `: it EXPIRES soon — propose 'do the test' or 'postpone the expiry'`) or `; the tested max EXPIRED on <date> — nothing is reset (…): propose 'do the test' or 'postpone the expiry'`, the maxima line of an expired test adds `expired <date> (still the max until a new test)`, a request adds `<axis>: the athlete asked for the test on <date> (do the test)`. Warnings per axis `TEST_EXPIRING` / `TEST_EXPIRED` (`{code, axis, valid_until, message}`); `MAX_NOT_TESTED` is now a self-report / estimate only. An expiring / expired / postponed max or a request puts the retest section before the guards, like a decline. Codes and dates only.
- **Athlete context** (A320 lines, since `VERSION` a320.1 — now b414.2, see §5.6.1): CLI lines `RIFIUTATO il <declined_at> (<reason>)` / `RINVIATO al <until> (<reason>)` / `rifiutato in settimana <K> (modifica del piano)`; coach block `retest declined by the athlete on <date> (reason: <code>); it comes back with …` / `retest postponed to <date> (reason: <code>)` / `retest declined for the week of <K> …` — codes and ISO dates only, never the note. With a decline the coach block puts the retest section before the recovery guards, so a cut to `COACH_BLOCK_MAX_CHARS` drops the farthest guard days first (without one the layout is unchanged). `scripts/athlete_context.py --simulate --replace` flags a removed policy test (`removed[].retest_axes`, warning): the removal would be a decline for the week. B414 (INBOX-2026-11-02-d): `guard_alerts[].key_refs` `[{date, slot, session_id, key}]` says which session holds each key; the ALERT line prints `— CHIAVE <k>` for a key of the flagged session (unchanged) and `— tocca CHIAVE <k> (<date> <session_id>)` for a key of a session of the «with» (it used to print that key right after the draft's id).
- **`inject_tests`** (an explicit "I want tests": onboarding, start-new-cycle, the test-reminder confirm) bypasses the policy by design: declines are not consulted there.
- **The endpoint's flow** (POST): status → record → upsert → the engine's planned tests of the axis dated from `max(server today, athlete's today ±1)` removed from `week_plans[K]` **and** the `current_week_plan` copy, with no adaptation event (a `remove_session` record would empty the slot, B382, and read as a plan-edit decline) → `stamp_revision` + `mark_weeks_stale(only=K)`, plus the cached week the test now belongs to (`retest_declines.week_to_reopen`: the first week from this Monday where the axis is due — the week of a postpone's `until`, the next trigger of another kind — when it is cached, not stale, and no test of the axis is planned; a cached week is never regenerated on its own, so the test would otherwise wait for the first week generated later) → one save. The athlete's own planned tests (moved, forced, quick-added) are never removed: `kept_user_owned_tests`. The freed slot gets a normal engine session at the regeneration (not a rest day), unless the day is copied wholesale (today with a done session). A test already declined is no longer pending: a second POST gets 409 `no_pending_retest` (to turn a decline into a postpone: DELETE, then POST). `DELETE` (`?dry_run=&today=`) removes every record of the axis, takes out the engine's tests placed under a postpone (`retest_declines.tests_placed_under_postpone`: the week's snapshot `placed` row of the axis with trigger `postponed`, dated from the later of the server's and the athlete's today; the athlete's own are kept and listed in `kept_user_owned_tests`) — once the postpone is undone nothing backs them: kept, the original week saw them planned (`already_scheduled`) and the next regeneration of their own week dropped them — and marks stale those weeks (after `stamp_revision`) and the weeks from this Monday generated under a stored record (`retest_declines.weeks_generated_under_decline`: snapshot `skipped` row `declined` / `postponed` of the axis, not a `plan_edit` one). Response `{dry_run, removed, tests_removed, kept_user_owned_tests, weeks_marked_stale, retest_status}`.
- **Not the legacy reminder.** `test_reminder_postponed_to` / `test_reminder_skipped_until` (`POST /api/week/test-reminder-response`) postpone the manual 6-week reminder of the **uncovered** axes; a retest decline acts on the policy of a **covered** axis. B414: both fields are dropped by `start-new-cycle`.

### 4.6 Athlete context for Claude Code (A293)

`backend/engine/athlete_context.build_athlete_context(state, today, archived_weeks=, outdoor_rows=, catalog=)` is pure and read-only. It is printed by `scripts/athlete_context.py` and is NOT persisted in `user_state` and not served by the API.

Top-level keys: `version` (`a293.1`), `as_of`, `constants`, `athlete_plan`, `position`, `maxima`, `anchors`, `retest`, `key_sessions`, `key_sessions_next_week`, `upcoming`, `recent`, `guards`, `variety`, `exercise_history` (A338), `technique_targets` (A338), `ceiling_no_evidence` (A338), `working_loads`, `try_hard`, `limits`, `trips`, `work_checks`, `warnings`.

- **`maxima`**: keyed by protocol (`max_hang_7s_total_load`, `max_hang_5s_total_load`, `weighted_pullup_2rm`).
  - Each row has `confidence` + `confidence_basis` (`stored` | `computed`) from `retest_policy.axis_confidence`.
  - `stored_confidence` is informational only.
- **`anchors.exercises.<id>`**: the `anchored_load` prescription of the day (custom intensity), copied verbatim.
- **`key_sessions`** / **`key_sessions_next_week`**: A294's `key_sessions_v1.compute_key_status` for the current and the next week (`source: "a294"`, see §4.7). The A293 fallback is gone; a failure gives `source: "error"` + warning `KEY_SESSIONS_ERROR`. The rows keep `last_done` as an alias of `last_full_date`.
- **`guards.days[]`**: `{date, finger_max_ok, finger_reasons[], finger_hard_today, finger_spacing_gap_d, heavy_pull_ok, front_lever_ok, pull_reasons[], hiit_ok, hiit_reasons[]}`. Built from session properties only, never from the load score. A327 (`VERSION` a327.1) adds `day_warnings[]` (Italian) / `day_warning_codes[{code, detail}]`, codes `finger_hard_cap` (`"3/3: <dates>"`) | `max_hang_cap` (`"2/2: <dates>"`) | `crag_block` (`"rest_day|no_hard <first>..<last>"`, `"finger_72h <first>..<last> (from <YYYY-MM-DDTHH:00>)"`) — advisories, never in `finger_codes` / `finger_max_ok`; and `guards.finger_cap {week_start, cap, finger_hard_days[], count, at_cap, max_hang_cap, max_hang_days[], max_hang_count, max_hang_at_cap}`, `guards.crag_blocks[{crag_days[], rest_day, no_hard_day, finger_ok_from}]`.
  - Finger: finger-hard days ±1, hang test within 72 h, and the replanner's spacing — any `finger`-tagged session within `finger_spacing_gap_d` = `ceil(recovery_multiplier)` days.
  - Heavy pull / front lever (same rule): every rolling 7-day window containing the day, planned days included; 24 h before limit/strength_long; pull test within 48 h.
  - Both: deload phase (A328 reason text: «fase deload: una sola esposizione dita (3 serie a −10 %), la mette il piano — niente massimali nelle custom», code `deload` unchanged), and the week's hard cap reached when the day is not already hard.
  - `guards.hard_cap`: `{week_start, cap, hard_days, count, at_cap}`. `cap` = snapshot `hard_cap_per_week` (0 is valid) else `planning_prefs.hard_day_cap_per_week`.
- **`working_loads[].flags`**: `STALE` (> 60 days) | `TEST_COPY` (last external load = a test's external load ± 0.5 kg).
- **`try_hard`**: counts of `SEND` | `FALL` | `TAKE` | `LET_GO` tokens in the outdoor notes of the last 28 days (format `T1 M7 FALL +1`), plus `fall_pct_of_non_send`. A296 replaces it with the limit log.
- **`target_results[]`** (A337, `VERSION` a337.1): the «X of N» results the athlete recorded against a row's target (`actual_exercises[].target_result`, §4.1) in the **done** sessions of the last `NOTES_WINDOW_D` (14) days, today included, newest first, at most `TARGET_RESULTS_MAX` (12): `{date, session, exercise_id, done, of, row_completed, target}`. `row_completed` = the item was not sent `completed: false` (a row stopped before its last set still reports the result the athlete recorded, as the app shows it). `session` = name, else `session_id`. `target` = the target text the row showed, as STORED on the session (never re-derived): a custom row's `session_note` (frozen with the rows at the done, `freeze_played_customs`) or a planned instance's pinned note (A334 `overrides.notes.value`), whitespace-collapsed and cut at `NOTE_MAX_CHARS` (300); `null` when the stored session carries neither. The same exercise twice in a session: the k-th entry of that exercise in `actual_exercises` (a left-hand entry of a per-hand split is the same row) reads the k-th row, when the counts match; otherwise the first row with a target. Skipped / planned sessions and invalid stored values are ignored. CLI section «Risultati target (ultimi 14 giorni …)», one line per result: `<date> <exercise_id> (<session>): <done>/<of>[ (interrotto)] — target «<text>»`. Not in the in-app coach block (`render_coach_block`).
- **A338 keys (`VERSION` a338.1)** — all read-only, from the DONE sessions (hot + archived, custom included):
  - **`exercise_history`**: `{window_start, window_end, days (28), exercises[]}`; row `{exercise_id, name, category, anchored, by_grade, last_date, exposures[], flags[], run{value, stalled, hard}, next}`. Exposure: `{date, slot, session_id, session, is_custom, completed_sets, prescribed_sets, reps, last_set_reps, work_seconds, held_s, hang_margin, load_kg, total_kg, grade, feedback_label}`. `flags`: `STALLED` (same load / grade on the last ≥ `STALLED_MIN_EXPOSURES` = 3 exposures) | `HARD_LOOP` (≥ `HARD_LOOP_MIN` = 2 hard / very_hard in a row at that load). `next.source`: `anchored` (`{external_kg, total_kg, rep_scheme}`) | `anchored_unavailable` | `working_load` (`{external_kg, total_kg, target_grade, target_reps, rep_range, updated_at}`); `next` is null with no working-load memory.
  - **`technique_targets`**: `{window_start, window_end, days, drills[], untargeted{id: count}}`; drill `{exercise_id, date, slot, session_id, name, session, target, done, of, measured, session_done, row_completed, with_target, next{date, slot, session_id, name, session, target}|null}` — the last row with a target of each technique / try-hard drill in 28 days (a past session never played keeps its target, `session_done: false`).
  - **`ceiling_no_evidence[]`**: `{code: AT_CEILING_NO_EVIDENCE, exercise_id, since, days, exposures, external_kg, message}` — anchored exercise clamped at its cap (`clamped: cap`, no deload, no evidence), same load for ≥ `CEILING_NO_EVIDENCE_D` (14) days, no last-set reps / hang margin logged.
  - **`variety`** (rewritten; `groups`, `exercise_counts`, `exercise_last_date` kept): `overused[]` (recency groups — what the in-app composer marks), `overused_exercises[]`, `rule{min_count, session_share}`, `categories[{category, label, sessions, exercises[{exercise_id, count, share, last_date, overused}], overused[], alternatives[{exercise_id, count, last_date}]}]`, `excluded[{exercise_id, reason: anchored | key_format | same_movement, count}]`. Category (`variety_category`): `pull` | `push` | `legs` | `core` | `technique` | `prehab` | `cardio` | `climbing`.
  - **`recent.sessions[]`**: a past session still `planned` (or without status) has `missed: true`, `stimuli: []`, `planned_stimuli[]`.
  - **`recent_exercises`**: 7 days (was 3); each `done[]` row adds `reps`, `last_set_reps`, `work_seconds`, `held_s`, `hang_margin`, `grade`.
- **`work_checks[]`**: `HIIT_ON_GUARD_DAY` (a planned HIIT on a `hiit_ok: false` day) and `WORK_RECURRENCE_PHASE_CHANGE` (phase change within 14 days with "Work —" sessions already planned in the next phase). Also copied into `warnings`.
- **`warnings[].code`**: `KEY_SESSIONS_ERROR` | `KEY_CONFLICT` | `SKIP_WITHOUT_ID` | `REMOVED_UNKNOWN` | `KEY_MISSING` | `STALE` | `TEST_COPY` | `LOW_CONFIDENCE_TEST` | `MAX_NOT_TESTED` (a self-report / estimate, B414) | `TEST_EXPIRING` | `TEST_EXPIRED` (B414, per axis) | `AT_CEILING` | `HIIT_ON_GUARD_DAY` | `WORK_RECURRENCE_PHASE_CHANGE` | `REDUCED_WEEK_SUGGESTED` (A328 b: `{week_start, reasons[]}`) | `REDUCED_WEEK_SKIPPED` (A328 b: a trigger met but silenced, `{skipped, reasons[]}`) | `RECOVERY_LOW` (A331, CLI only: `{code, message, reasons[]}`) | `STALLED` (A338: one line, `exercise_ids[]`) | `HARD_LOOP` (A338, per exercise) | `AT_CEILING_NO_EVIDENCE` (A338) | `TARGET_NOT_MEASURED` (A338: `exercise_ids[]`).
- **`recovery` (A331, `scripts/athlete_context.py` only — never in the engine context, the API or an LLM prompt).** Built by the pure `backend/engine/recovery_context.build_recovery` from rows the script reads in a local private health-vault checkout (`HEALTH_VAULT_DIR`, default `~/Projects/health-vault`: `garmin_daily.csv`, titles only of `daily_log.md`). `null` when the folder or file is missing or unreadable, or the newest row is more than 3 days older than the context day; rows after the context day are ignored. Shape: `{source, as_of, last_date, age_days, nights[≤3], log_titles[], alerts[], constants}`. `nights[]`: `{date, sleep_score, sleep_minutes, hrv_overnight, hrv_baseline_low, hrv_baseline_high, hrv_position, hrv_zone, rhr, readiness_level}`. `hrv_position`: `below` | `in` | `above` | `null` (no reading — never counted as below). `hrv_zone`: `intense` (≥ 45 ms) | `volume` (40–44) | `easy` (< 40) — ENGINEERING CONSTANT, the athlete's working thresholds, reading line only. `log_titles[]`: `{date, title, illness}` (completion notes of the last 48 h; `illness` = a keyword of `ILLNESS_KEYWORDS` in the title, ENGINEERING CONSTANT). `alerts[].reasons[]`: `hrv_below_band_and_low_readiness` (latest night below the band and readiness `LOW` or `POOR`) | `illness_reported` | `hrv_below_band_streak` (3 consecutive nights below the band; message adds «pattern 3+ giorni»). An alert is advice for whoever composes a custom session: nothing in planner, replanner, progression or closed loop reads it.
- **`tipo` of `scripts/export_training_log.py` (A331):** `boulder_indoor` | `corda_indoor` | `falesia_outdoor` | `hangboard` | `pesi` | `cardio` | `mobilita` (stretching / yoga / mobility: `intent.primary_goal` `flexibility` or `regeneration` with no wall) | blank (completion entry with no `session_id`). A session that requires a `treadmill` is `cardio`.
- **`reduced_week`** (A328 b, D288 R3-b — `reduced_week.suggestion`, alert only): `{version: 1, source: "a328", as_of, suggested, week_start, reasons[], skipped, detail: {very_hard[{date, session_id}], pain_blocks[{site, score, from, until}], tapers[{trip, start_date, taper_from, taper_to}]}, form}`. `reasons[]`: `very_hard_7d` | `pain_block` | `athlete_request`; `skipped`: `recent_taper` | `deload_soon` | null. Also the sibling `reduced_week` of `GET /api/week` (current week, only when `suggested`, + `message`). App (A330): `ReducedWeekCard` on /today and the current /week, dismissed per `week_start` (localStorage), no plan-changing button; sentence built by `src/lib/reduced-week.ts`: «Consider a reduced week from <date> (<reasons>): same climbing days, half the sets, one finger exposure at your working load minus 10 %, no intervals, no tests. Nothing changes in your plan unless you decide it.»
- **Athlete notes**: the block between `<!-- athlete-context:notes -->` and `<!-- /athlete-context:notes -->` in `docs/training/athlete_plan.md` (ladder levels, pocket notes, current project) is printed by the CLI.

### 4.7 Key sessions (A294)

`backend/engine/key_sessions_v1.compute_key_status(state, today, archived_weeks=, outdoor_rows=, week_start=, with_proposals=True)` — pure, derived at read, **never persisted**. Returned as `key_status`, a **sibling** of `week_plan`, by `GET /api/week/{n}`, `POST /api/replanner/events|quick-add|override`. Catalog: `backend/catalog/key_stimuli/v1/key_stimuli.json` (`stimuli` + `phases`).

- **Stimulus** (`KeyStimulus`): `finger_max` | `finger_maintenance` | `limit_power` | `pulling_max` | `power_endurance` | `project` | `technique` | `try_hard`. Per phase: SP `finger_max` p1, `limit_power` p1, `pulling_max` p3 (max severity warning); PE `power_endurance` p1, `finger_maintenance` p2, `limit_power` p3 with `max_gap_days` 12; performance `project` p1; `technique` in every phase (deload: max severity `info`); A328: deload `finger_maintenance` p2, max severity `info`, row-level `session_ids` / `propose` = `["deload_finger_touch"]` (the planner places it for a tested athlete); `try_hard` in SP, PE and performance only — it rides on its host key (`attached_to`: `limit_power`, `project` in performance) and goes `not_due` with it (A294 review: removed from base, no limit key there).
- **`outdoor_target_counts`** (A329, D288 R8 — stimulus flag, `technique` only): an outdoor day counts for the key ONLY with a valid `technique_target` (`key_sessions_v1._outdoor_technique_days`: one row per date, a day of several crags counts once, the first crag by name with a target; no outdoor rows → no credit). The `done[]` row: `{date, slot: null, session_id: null, name: "outdoor <spot>", status: "done", dose: "full", evidence: "outdoor: 2 scivolate di piede/giro (Isatis L1)", technique_target}`; it also makes a past phase week non-empty for the escalation (`_phase_history`) and closes the A325 top-up. It replaces the dead `outdoor_counts` branch (no row used it since the A294 review). Untouched: `outdoor_hard_counts` (project, try-hard) and the outdoor days excluded from the proposals (`_outdoor_any`).
- **Planner floor fields (A305)** on a phase row of `key_stimuli.json`, read ONLY by `planner_v2._key_stimulus_pass` (PASS 2.7), ignored by A294: `floor_candidates[]` (sessions the planner may place for that key, pool sessions first), `floor_target` (int, default `target_per_week`; PE `power_endurance` = 2), `floor_alternate` (bool: rotate the candidates by `key_pass_week_index % 2`; PE `limit_power`). A key the pass cannot place → `unmet_stimulus[]` row `{stimulus: <key>, label, phase_id, target, placed, source: "key_stimulus_pass", reason}` (B308/A282 rows have no `source`). A328: a tested athlete's deload finger exposure that fits no day → `{stimulus: "finger_strength", phase_id: "deload", reason}`.
- **Requirement row**: `{key, label, why, priority, max_severity, target, status, resolution, severity, debt, done[], partial[], planned[], skipped[], lost[], exposures_21d?, last_full_date?, due_by?, next_key?, hint?, rejections?}`. `debt = max(0, target − full-dose done days − valid planned days)`.
  - `status`: `done` | `planned` | `partial` (only partial-dose sessions: no ✓, debt stays, severity ≤ warning) | `missing` | `not_due` (max-gap requirement due after the week) | `unplaceable` (`unmet_stimulus` finger_strength: debt 0, the B361 card speaks).
  - `resolution` (debt only): `topup` (A325 — technique one drill short: the catch-up is that drill added to a planned session, see `topups[]`) | `proposal` | `deferred_next` (catch-up would break next week's key → `next_key`) | `deferred_fatigue` (very_hard feedback or adaptive replan in the last 72 h) | `let_go` | `missed` (past week) | `null` + `hint` (no catalog session can carry it with the athlete's equipment — A294 review, never a false `let_go`).
  - `progress` (A325, technique only, when at least one qualifying drill was done this week): `{done, needed, drills_done[], drills_missed[]}` — drills are `{exercise_id, name}`; drills done outside a technique session add up over the week. A partial ref of this kind carries `dose_reason: "technique_drills"`.
  - `topups[]` (A325, top level of `key_status`, **not** in `proposals`): `{key, kind: "add_exercise", date, slot, session_index, session_id, session_name, exercise_id, exercise_name, from, drills_done, apply: {endpoint: "/api/session/add-exercise", body}}`. Host = the earliest pending climbing session (not custom, not a test) from today to the week end whose equipment fits the drill; the drill must be listed-but-not-done and of catalog intensity `low` / `medium`. A drill the athlete added (`source: "user_added"`) makes the host a `planned[]` ref with `topup: true`.
  - `severity`: `none` | `info` (deferred) | `warning` | `critical` (max_severity critical — technique included since the A294 review, any priority — and ≥ 50 % of the phase weeks so far without a full exposure, or the last week of the phase with none).
  - `lost[]`: skips, plus downshifts (`downshifted_from`) **only while the requirement still has debt** (A294 review).
- **Dose** (`done[].dose`, `dose_reason`): `full` | `partial`. Measured only for the anchored stimuli (`finger_max`, `pulling_max`): main exercise load ≥ the anchored floor of the phase on that day (`anchored_load(...).floor`, pain applied — no re-entry cut since B413/B414, 0.25 kg tolerance) and ≥ `MIN_FULL_SETS` (4) sets. Catalog sessions and tests are full (an untested athlete's logged catalog session too — A294 review); custom exercises in `load_mode: anchored` are full when the athlete is tested; untested custom → `no_tested_max` (partial). Reasons: `presence` | `test` | `catalog_session` | `not_anchored` | `anchored_prescription` | `at_or_above_floor` | `below_floor` | `too_few_sets` | `no_tested_max` | `load_unknown` | `no_main_exercise`.
- **Evidence beyond the plan**: outdoor-hard day (A288 rule) → `try_hard`, `project`; free boulder session with ≥ 2 problems ≥ threshold → `limit_power`, `try_hard`. Tests count for `finger_max` / `pulling_max` / `finger_maintenance`. A294 review: an outdoor day no longer counts as technique (not verifiable).
- **Technique key**: `technique_focus_gym`, or ≥ 2 distinct technique-category drills excluding the warm-up drills and the recency groups `TECHNIQUE_EXCLUDED_RECENCY` (`technique_pacing_drills`, `technique_relaxation_drills`, `technique_route_reading`, `technique_lead_specific`).
- **Try-hard**: a session containing `fall_practice` (or one of the C272 try-hard drills; a limit session alone no longer counts — A294 review), an outdoor-hard day or a free limit session. C276: `try_hard.session_ids` (`lead_tryhard_gym`, `route_projecting_gym`, both with a pinned fall block) count by id while the session is still unresolved; once it has exercise entries (planned or logged) the fall exercise decides.
- **`sessions[]`** (roles, NOT inside the week plan): `{date, slot, session_id, status, role, keys[], supporting[], downgraded_from?}`; `role`: `key` (the minimal set covering the target: done-full first, catalog before custom, `propose` order, date) | `supporting` | `optional` (finger-hard supporting session in a re-entry week: < 2 exposures of the family in 21 days) | `skipped` | `downgraded`.
- **`proposals[]`** (current week only, at most one finger-hard catch-up): `{keys[], date, slot, session_id, session_name, location, gym_id, reduced_reentry_dose, side_effects[{date, slot, from, to, reason}], checks, apply: {endpoint: "/api/replanner/events", event: {event_type: "add_planned_session", ...}}}`. Validated by applying the event on a copy through `apply_events` (prev_days seeded): rejected when the added session is downshifted or a key / custom / forced / done / skipped session changes; any other change is a declared side effect. Candidate days skip the past, outdoor days, pretrip / other-activity days and the day the stimulus was skipped; finger gap on the unified timeline (plan + outdoor + free, next week included); no hard/finger work within 72 h before a pending `test_max_*`. `strength_long` covers `finger_max` + `pulling_max` together. Re-entry: `power_contact_gym` (campus) is never proposed. A294 review: a pending test later the same day blocks too; heavy pulling rules (`_heavy_pull_clash`, pulling_max family read as heavy by `retest_policy`): no heavy pull within 24 h before a limit / strength_long session (and no limit candidate after one), at most `MAX_HEAVY_PULL_7D` (2) in any 7 days — rejection reasons `heavy_pull_before_limit` | `heavy_pull_cap`, `checks.heavy_pulling_ok`; proposals are validated **cumulatively** (each on the plan with the earlier ones applied; later ones carry `assumes[{date, slot, session_id}]`); candidates outside the planner's session pool are allowed after the in-pool ones (PE limit, deload technique).
- **`conflicts[]`** (warnings, never blocks): `key_downgraded` (high) | `pre_test_fatigue` (high) | `finger_gap` (medium) | `pulling_overlap` (medium: heavy pull within 24 h before a limit / strength_long key).
- **`check_insertion(state, today, plan=, events=, ...)`** → `/api/replanner/events` with `dry_run: true` (+ `custom_session_payload` for a custom that does not exist yet): `{week_plan, adjustments, key_status, key_conflicts}`, nothing written. `key_conflicts[].code`: `key_removed` (high; `replace_key`, `partial_replacement`) | `key_replaced` (medium; the insertion delivers the same stimulus, `replace_key: true`) | `test_downgraded` (high) | `pre_test_fatigue` (high) | `finger_gap` (high since the A294 review — read on the plan after the insertion, so it is a finger-hard day the reconcile could not move; the app asks for a confirm).
- **`composer_guard(state, target_date)`** (coach, A259 extension): `{exclude_ids[], warnings[{code: near_finger_key | pre_test, message}]}` — a finger key within the recovery gap counts whether done or pending, the same day included (A294 review); the composer pool and `adhoc_builder` drop `intent.key_guard_exclude_ids`; the preview carries `key_warnings`. `POST /api/coach/adhoc-session` accepts `target_date`. Env `COACH_ATHLETE_CONTEXT` (default on; only `0` disables) is owned by A297 (below).
- **`COACH_ATHLETE_CONTEXT`** (env, A297): default on, only the literal `0` disables, read at call time. On: the coach chat prompt carries ONE `## Athlete context` block (`athlete_context.render_coach_block`) instead of the A294 key block and the B364 baseline lines, and the ad-hoc composer / builder read the athlete context of the session day. Off: everything as before A297, byte for byte.
- **`athlete_context` A297 additions** (`version: "a297.1"`): `guards.days[].finger_codes|pull_codes|hiit_codes` — `[{code, detail}]`, codes `finger_hard_adjacent | finger_spacing | hang_test_soon | heavy_pull_week | pre_limit | pull_test_soon | deload | hard_cap | max_session_adjacent` (one per Italian reason); `variety.exercise_last_date` `{exercise_id: YYYY-MM-DD}`; `load_flags {pain: {axis: block}, fatigue: {axis: …}}` (A295 / B364 helpers); `limit_log[]` (newest 4 A296 entries, summarised: problems, sent, best_sent, next_target_grade…). Renderers `render_coach_block(ctx)` (≤ 3 500 chars) and `render_composer_block(ctx, state=, day=)` (≤ 2 500 chars), English and neutral.
- **`composer_guard_view(state, ctx, day, catalog)`** (A297): `{day, finger_max_ok, heavy_pull_ok, hiit_ok, exclude_ids[], builder_exclude_ids[], heavy_pull_check, dropped[], reasons{finger?, pull?}, pain_axes[]}` — pool exclusions from the day's guards (finger_max + limit_power + finger-fatigue hangs + `intensity_level: max` finger exercises; front-lever variants + `intensity_level: max` pulling exercises; for the builder also weighted pulls ≥ 85 % 1RM at the catalog scheme). An active A295 pain block (score ≥ 2) on an axis sets that axis to not-ok and is listed in `pain_axes` (`finger` | `pulling`), even outside the guard horizon. `athlete_is_tested(ctx)`: at least one tested official max (a real test, any age since B414) — only then the intensity ranking, the `intensity=` pool markers and `MAX_FINGER_HARD_PER_SESSION` (2; `_LOW_ENERGY` 1, enforced by the builder and by `cap_finger_hard` on the LLM path) apply; an untested athlete keeps the pre-A297 builder selection. `drop_heavy_pulls(state, exercises, view)` re-checks composed weighted pulls at their own reps (untested → not verifiable, kept).
- **Ad-hoc preview payload, A297 (additive, optional):** `athlete_context_version`, `athlete_guards {day, finger_max_ok, heavy_pull_ok, hiit_ok, reasons}`, `dropped[]` (now also on the deterministic builder, guard lines prefixed `guard:`), `effort_band` from `effort_band_for(phase, energy, guards)`.
- **Replanner additive fields (persisted):** session `downshifted_from` (reconcile / ripple / protected-neighbour / adaptive replan downgrade); `mark_skipped` stub `skipped_session_id` + `skipped_tags`; adaptation `{type: "reconcile", adjustments}` (only when non-empty); constraint `key_reschedule` on sessions added by `add_planned_session`. `apply_events(..., prev_days=, today=)` — `today` (A294 review) freezes every day before it for the final reconcile (`_reconcile(frozen_before=)`): a past session not ticked yet still constrains, never gets rewritten; `POST /api/replanner/events` passes the client-local day. `OverrideRequest.today` / `QuickAddRequest.today`: client-local day for the returned `key_status`. `session_completion_log[].session_id` now comes from the session the event hit when the event had no `session_ref`.

### 4.8 Bodyweight progression — closed loop on the ladders (A298)

`backend/engine/bw_progression.py` — pure except the four writers (`apply_bw_item`, `apply_technique_measures`, `set_level`, `resolve_promotion`), the only time input is the session date (`ref_date`). Ladders: `backend/catalog/progressions/v1/bw_ladders.json` (C272, `level_idx` from 0).

- **State `user_state.bw_progression`** (top level, own key — never `working_loads.entries`; in the PUT `/api/state` allowlist, default `{}`, validated as an object on import): `{<family>: entry, "technique": {feet|falls: tech_entry}}`. Entry: `{family, exercise_id, level_idx, axis: reps|seconds, sets, target, tempo_level, added_kg, top_streak, vh_streak, pending_promotion: {to_level_idx, exercise_id, target?, since} | null, ramp?: {sessions_left, then_level, then_target}, last_session_date, source: seed_history|seed_test|feedback|user_edit, seeded_from?, last_outcome: {kind, message, date}, _prev: {session_key, entry}}` (`_prev` = pre-session snapshot: resubmitting the same `date|session_id` replays from it, B197). Tech entry: `{level: P1..P4 | F1..F3, good_streak, bad_streak, last_value, last_session_date, tracked, _prev}`. Official maxima are never written (R9).
- **Seed at read** (`entries_for`): persisted entry, else `bw_ladders.seed_levels`: history (B413 `seed_target`: the dose the closed loop would give after the LAST clean session at the highest level — last dose + its label steps, unrated = ok; an unrated last row never seeds below a dose rated earlier at that level; an unknown last dose keeps the previous known one; no known dose at all → bottom of the band; never a level change, never a retroactive walk of the band), else the L-sit test log < 90 d. **Tested athletes only** (`bw_ladders.tested_gate`): untested → `{}` and every consumer is a no-op; with the gate closed (no test — B414: an official test older than 90 d keeps it open, model A) the feedback does not move the ladders either (`apply_bw_item` → None: no invisible climb). A seed is persisted only by the first feedback that moves it.
- **History window and archive (B413 D1)**: the seed reads the done sessions of the last 120 days (60 d skill families), hot `week_plans` AND the A221 cold store. Every reader (`apply_bw_item`, `apply_feedback`, `resolve_custom_ladder_rows`, `ladder_view`, `set_level`, `resolve_promotion`, `build_resolve_context`, `resolve_session`) takes an optional `archived_weeks` (None = hot weeks only). One Monday-aligned window for every reader: `bw_ladders.archive_lookback_days()` = max(history 120, skill 60, L-sit 90, retest 90 + 21 + 7) = 120 d, `archive_window_start(d)`; the coach chat (`athlete_block.ARCHIVE_LOOKBACK_D`) and `scripts/athlete_context.py` read the same window. API loader: `backend/api/ladder_archive.py` (ENGINE_ARCHITECTURE).
- **"Done" (B413 D3; B414: `stimulus.row_done`)** — ONE rule for the seed, the closed loop and the stimulus views (exposures, key sessions, finger-hard days, recency): `bw_ladders.ladder_row_done` and `stimulus.logged_entry_counts` both call `stimulus.row_done`. A `skipped` label → not done; `completed: false` → done only when the counted sets reach the dose (`dose_sets`, else the row's `prescribed_sets`; the player that saves a fully logged row as not completed is not a failure — the stimulus views, the ladder seed and the exposure registry pass the planned twin's sets as `dose_sets`, `stimulus.planned_sets_of`); `completed_reps` ≥ 1 → done; counted sets → done with ≥ 1 (an explicit 0 → not done); no counted work → not done in the players (custom / generated sessions: the session-builder player pre-fills `completed: true` and the load), done on a catalog session (guided Done without the set timer, the post-session dialog, a row with no `completed` flag from a non-app client). A logged load or a rating never decides. `load_score` keeps its own rule (flag absent = done, `completed: false` = not done). **What the players send (B414, frontend):** `completed_sets` is in REAL sets — an `alt_sides` prescription is per side, so only complete RIGHT+LEFT pairs count (`alt-sides.realSetsFromInternal`: 6 internal → 3, R-L-R → 1); the repeater tests (`completed_reps` = reps to failure) are never halved; rows saved before B414 keep their internal count. Guided player (`feedback-items.guidedRowDone`): `completed` = Done / «Mark done», or every internal set counted however the row was closed (Skip, left pending, «Finish session early»); partial sets → `completed: false` with the sets; on a custom / generated session (`isPlayerSession`: `is_custom`, `custom_`, `generated_`) a Done with no counted set carries the prescribed sets (the B413 ladder rule extended to every row; a catalog row adds nothing). Session-builder player (My Sessions): `completed` = the exercise ran to its last set, `completed_sets` always sent (0 when skipped), a 0-set row carries no load, measure or grade (a rating still travels, with `completed: false`).
- **Label steps** (`LABEL_STEPS`, B413 D5): `very_easy +3`, `easy +2`, `ok +1`, `hard −1`, `very_hard −2` band steps (a step = the band step: 1 rep, 5 s, 2 s on the levers) — never a level jump inside a session (R5). **A done row with no rating counts exactly as `ok` (B413 A1)**: +1 step, the last-session date refreshed (it stops the R11 re-entry clock), it counts at the top of the band and fires a promotion like a rated `ok` (in a custom `ladder` row still a proposal). A row not done (skipped, `completed: false` without the sets) → entry unchanged. A measure below the target stops the `ok` step (measures are data and may lower).
- **Measures** (R0, the measure is the base, the label the delta): `last_set_reps` (reps axis: clean reps on the weakest set), `held_s` (seconds axis: seconds held on the weakest set; a hold stopped at the target counts as the target; `held_to_failure` → × `TEST_HOLD_FACTOR` 0.80). Client measure kinds `bw_reps` / `bw_hold` (only on the row at the athlete's level).
- **R1** very_hard (or not completed with an answer): tempo off first, then −10 % added kg (min the distal step / 1 kg), else −2 steps; level −1 (at `hi − step`) after `VH_STREAK_LEVEL_DOWN` = 2 consecutive very_hard or a failure already at `lo`; never below `floor_level_advanced` (→ `floor_warning`).
- **R6 promotion**: a session PERFORMED at the top of the band (target already at `hi`, or a measure ≥ `hi`, or at the R10 cap) rated `ok` or better, or done unrated → `top_streak + 1` (target stays at `hi`; B413: `ok` at the top counts, it no longer resets the streak; `hard` resets it); a projection past the top from below (very_easy one step under, measure + label) only reaches `hi`, streak 0 (R5: no level jump); at `advance_sessions` (1, 2 on risky levels: FL from advanced tuck, dragon flag, standing rollout, Copenhagen long, ring dip, one-arm) → next level at `lo`; a `very_easy` at the top promotes at once, on two-session levels too. A promotion that reaches or passes a seeded `ramp`'s `then_level` clears the ramp (B413). In a custom `ladder` row → `pending_promotion` (the tap applies it). **R7 terminal**: `tempo` (3 s → 5 s eccentric, target restarts `hi − 2 steps` = `TERMINAL_RESTART_STEPS`) then `load` (distal 1 kg / upper 2.5 / lower 5) | `load` | `handoff` (message only) | `cap` (front lever: raise / row, never added kg). When the family names a `handoff_exercise_id` (compression_floor → weighted_l_sit, lateral → weighted_side_plank, posterior_chain → back_extension, push_horizontal → weighted_pushup, compression_hang after its tempo steps → weighted_hanging_leg_raise) a `load` terminal is a **handoff** (outcome `{kind: handoff, handoff_exercise_id, start_kg}`, message "move on to X, start at +N kg"): kg are never piled onto the last bodyweight level. Only a family without a named variant (single_leg_squat) adds kg; the dose then carries `tempo_ecc_s` / `added_kg` into `prescription.tempo` / `prescription.load_kg` (engine) and `tempo` / `load_kg` (custom ladder rows, stored value in `stored_load_kg`).
- **R-PHASE** (B413 D5): `FROZEN_PHASES` = deload only — dose −1 set (min 2, `FROZEN_MIN_SETS`), nothing goes up (no step, no promotion, no tempo/load), regressions stay (the taper: less volume, same intensity). `DEFER_GUARDED_PHASES` = performance: full sets, steps and promotions; only a **guarded** level (hanging, or heavy pull: `is_guarded_level`) — or a promotion INTO a guarded level — defers its level / tempo / load change to the next cycle (outcome `deferred`, the top streak is kept); it still climbs inside its band. **R11 re-entry**: gap > 120 d (60 d skill families) since `last_session_date` → level −1 at `lo` (read and feedback). A custom `ladder` row saved at the stored level keeps that level at `lo` of its band (`reentry_at_stored_level`, `ladder.reentry.kept_level`), and its feedback is applied — otherwise the row sat "above level" and the family froze. **B426 (D291-05)**: the same for an engine pick — `swap_plan` offers the stored level LAST, after the R11 levels (`plan.kept`), dosed at `lo` of its band by `stage_prescription` (`suggested.bw_ladder.ladder.reentry.kept_level`); before, a block that could take neither the R11 level nor a lower one (the push lunch in performance: push-up and incline push-up are base-phase exercises) kept its pick at the catalog dose, its feedback fell in `fixed_dose` and `push_horizontal` stayed frozen from 2026-08-03. **R12**: levels ≥ `lower_back_risk_from_level` are never assigned or promoted to by the engine (`auto_ceiling`; no `lower_back` limitation zone exists yet → `has_lower_back_zone` False) — only `PUT /api/bw-progression/{family}`. An entry above the ceiling with source `user_edit` / `feedback` (`MANUAL_SOURCES`: the athlete put it there) is honoured by the resolver stage; seeds are capped.
- **Feedback routing**: the ladder branch of `apply_feedback` runs for every ladder level, whatever its load model — four levels are `external_load` (back_extension, pallof_press, pallof_press_standing_pause, weighted_hollow_hold): their level moves and the item then falls through to its kg branch. The history seed used by the first feedback of a family excludes the session being logged (`entries_for(exclude_session_key=…)`, `bw_ladders.seed_levels(exclude_sessions=…)`). The dose source tag `bw_ladder` (`engine | ladder | fixed`) comes from the client (guided player / dialog: `prescription.source == "bw_ladder"` → `engine`), else from `log_entry.planned`, the stored plan or the custom definition; unknown values are dropped. B413: a row not done answers `NOT_DONE_MESSAGE` "Not done: the level stays as it is." (`NOT_RATED_MESSAGE` is an alias).
- **Frozen prescription (B413 D2)**: a played engine session keeps the prescription it was shown — the server freezes `resolved` at the planned → done transition (`plan_revision.freeze_played_resolved`: GET's own resolver on the plan before the "done", the state before the feedback, the same archive), on `POST /api/feedback` (written after the closed loop ran: its inputs are unchanged) and on `POST /api/replanner/events`. B375 stays the fallback.
- **Done without feedback (B413 D3)**: `/events` `mark_done` of a session with no feedback feeds `apply_bw_item` the ladder rows of its frozen prescription (`mark_done_items`: engine instances with `prescription.source == "bw_ladder"`, custom rows `progress_mode: ladder`) as done, unrated rows (= ok). A later feedback of the same session replays from the `_prev` snapshot (no double count; a not-done row reverts the family to it). `mark_planned` (undo) reverts each family whose `_prev.session_key` is still that session (`revert_session`; a seeded snapshot removes the entry). Loads (`working_loads`) are never touched by a mark-done.
- **Recovery sessions** (`is_recovery_session`: `intent.primary_goal` regeneration / recovery / flexibility / mobility, or `phase_tags` deload): no ladder stage — catalog pick and dose (technique measures only).
- **Outcome kinds** (`OUTCOME_KINDS`): `hold | step_up | step_down | promoted | promotion_proposed | top_streak | frozen | manual_only | tempo_up | load_up | tempo_down | load_down | level_down | floor_warning | handoff | cap | ramp | reentry | deferred`; `POST /api/feedback` returns `bw_ladder_updates[] {family, exercise_id, kind, message, date}` (toast).
- **Resolver stage** (`resolve_session._bw_ladder_stage`, after P0 and the A290 rotation, template and inline blocks, P0 picks only — pins untouched): an engine pick on a ladder family is replaced by the athlete's level (capped by R12), then lower levels, first that passes every block filter (`_bw_candidate_ok`: location, equipment, age, experience, role — a `ladder`-role level counts as the block's role —, intensity_max, active/severe contraindications, domain, pattern, phase_affinity). The original pick, when it is one of those levels, always passes; none → the pick, no dose. A mastered lower level gets the top of its band. Dose in `prescription` (`sets`, `reps`|`work_seconds`, `rest_between_sets_seconds`, `tempo`, `added_load_kg`, `source: "bw_ladder"`, `*_range` removed); audit in `suggested.bw_ladder {ladder, dose}`, `suggested.measure`. One family per session (second block keeps its pick). Untested: `build_resolve_context` → `None`, bit for bit. B413 (D4): a pinned inline block with `ladder_pin` (§ session blocks, `level_offset` included) takes the same stage on its listed families (`bw_progression.pin_plan`).
- **Custom rows** (`progress_mode: ladder | fixed`, stored only when set; missing = `fixed`, i.e. every row saved before A298; the builder defaults new ladder rows to `ladder`): `resolve_custom_ladder_rows` on `GET /api/custom-session/{id}?date=` and the custom slots of `GET /api/week` — dose of the day (stored values in `stored_sets|stored_reps|stored_work_seconds`), `progress_source: "bw_ladder"`, `ladder {family, family_label, level_idx, n_levels, level_name, band, dose, next_exercise_id, next_name, frozen, manual_only_next, gate, proposal: {kind: promotion|switch, to_level_idx, to_exercise_id, to_name} | null, entry_level_idx, above_level?, source}`. `switch` = the row sits below the athlete's level. Feedback context (`attach_feedback_context`, router): item `bw_ladder: engine | ladder | fixed` — a `fixed` row moves the memory only with the ladder's dose (`prescribed_sets` + reps/seconds) or a measure; a row on another level never does.
- **Endpoints**: `GET /api/bw-progression?date=` (view: families, dose, pending promotion, last outcome, technique), `PUT /api/bw-progression/{family}` `{level_idx, confirm?, date?}` (source `user_edit`; > current + 1 needs `confirm`, else 409), `POST /api/bw-progression/{family}/promotion` `{accept, date?, custom_session_id?}` (accept: entry up + 'ladder' rows of that family below the new level rewritten in the custom session and its not-yet-played slots from `date`; decline: proposal and top streak cleared).
- **Front lever = heavy pull** (DECISIONS): `key_sessions_v1._is_heavy_pull` and the `pulling_overlap` conflict count any ladder heavy-pull id (`bw_ladders.heavy_pull_exercise_ids`) for a tested athlete.
- **Technique ladders (minimal)**: measure kinds `feet_readjust` (field `sample_readjust`, 0-30, on the feet-ladder drills) and `fear_max` (0-10, on `fall_ladder`), asked of tested athletes only, one number per session (min readjustments / max fear). Feet: only the drills of the athlete's CURRENT level carry and feed the measure (`current_feet_drills`; the "benchmark B1 stable" half of the advance criterion is not checked — no benchmark logging yet). Feet: ≤ `FEET_GOOD_MAX` 1 twice → up, ≥ `FEET_BAD_MIN` 3 twice → down. Falls: ≤ `FEAR_GOOD_MAX` 3 twice → up, one ≥ `FEAR_BAD_MIN` 7 → down. Positions (hover x/5) not tracked.
- **ENGINEERING CONSTANTS**: `TEST_HOLD_FACTOR` 0.80, `LOAD_DOWN_PCT` 0.10, `TERMINAL_RESTART_STEPS` 2, `VH_STREAK_LEVEL_DOWN` 2, `FROZEN_MIN_SETS` 2, the technique thresholds above, caps 30 reps / 60 s (`bw_ladders.json` `caps`).
- **Migration** `scripts/migrate_bw_ladders.py` (dry-run default): prints the level of every family; sets `progress_mode: ladder` on the ladder rows without a mode of tested users' customs and their not-yet-played slots.

### 4.9 Weekly done load (`load_done`, B422)

ONE definition of the load done in a week: `report_engine.week_done_load(week_plan, outdoor_sessions, free_sessions, week_start)` (pure). The weekly report's `load.actual_total` (`_build_load`) and `GET /api/week` → `load_done` both read it.

- **`sessions`** — done sessions only, each by `load_score.effective_session_load` (B312 cascade: `session_load_actual` → `session_load_score` → `estimated_load_score`, slot then `resolved`; an actual 0 counts, a prescribed 0 falls through).
- **`other_activities`** — `other_activity_v1.other_activity_total_load` of each day (B164 / B276).
- **`outdoor`** — `compute_outdoor_load_score` of every outdoor log entry dated in the week (planned crag day or not).
- **`free_sessions`** — `load_score` of every free session with `finished_at`, dated in the week (A138).
- **`total`** — the sum. `GET /api/week` adds **`plan_revision`** (the served plan's, B371): a client whose cached plan has a different revision sums the plan part itself (`frontend/src/lib/week-load.ts`, a mirror pinned to `backend/tests/fixtures/b422_done_load_week.json`) and keeps the server's `outdoor` + `free_sessions` until the next GET.
- A response sibling of `week_plan` (`plan_revision._SIBLING_KEYS`): computed at read on the served plan, never stored. Displayed rounded (Today / This Week bar, report «Total Load»).
- Not the coach prompt's «Actual training load completed so far» (`prompt_builder`), which is the done sessions only and says so.

### 3.1 Template structure

Required fields:

- `template_id`: string
- `version`: string (SemVer recommended, e.g., `1.0.0`)
- `goal_domains`: array of `domain` values (primary goals)
- `blocks`: array of blocks (see §3.2)

Optional fields:

- `required_context`: constraints on location/equipment (future hardening)
- `notes`: free text

---

### 3.2 Block structure

Required fields:

- `block_id`: string
- `role`: one canonical `role`
- `must_select`: boolean
  - `true` for `role="main"` blocks
  - `false` for purely optional blocks (e.g., extra mobility)
- `selection_mode`: one of:
  - `instruction_only` (no exercise selection; text/prescription only)
  - `select_one`
  - `select_many`
- `selection`: selection spec (see §3.3)

Optional fields:

- `count`: `{ "min": int, "max": int }` (required for `select_many`)
- `prescription_schema`: placeholder describing reps/time scheme (format only; not used for filtering)

---

### 3.3 Selection spec (Mode B + fallback)

Selection is deterministic. It must specify:

- `primary.filters`: hard constraints
- `primary.prefer`: ranking hints (not hard constraints)
- `fallbacks[]`: ordered fallback steps (each has `filters` and optional `prefer`)

Canonical filter keys (v1):

- `role`: array of roles
- `domain`: array of domains
- `pattern`: array of patterns
- `intensity_max`: one of `low|medium|high|max`
- `equipment_any`: array of equipment (hard filter: must be all present in v1)
- `location_any`: array of locations

Example (illustrative only):

```json
{
  "primary": {
    "filters": {
      "role": ["warmup"],
      "domain": ["mobility", "prehab_shoulder"],
      "intensity_max": "low",
      "location_any": ["home", "gym", "outdoor"]
    },
    "prefer": {
      "pattern": ["scapular_control"]
    }
  },
  "fallbacks": [
    {
      "filters": {
        "role": ["warmup"],
        "domain": ["mobility"],
        "intensity_max": "low"
      }
    }
  ]
}

### 3.4 Rotation class (A290)

Top-level keys of a template block or an inline session module — **never inside
`selection`** (catalog test). Read only for athletes with a tested baseline
(`backend/engine/phase_anchor.py`, `docs/ENGINE_ARCHITECTURE.md` §6.1).

- `rotation` (closed set): `phase_anchor` (fixed for the phase) | `ab` (stable A/B
  alternation) | absent = `free` (pre-A290 selection).
- `anchor_axis`: `finger` | `pulling` — which tested level picks the list.
- `anchor_priority`: `[ids]` (axis-free) or `{tested: [ids], untested: [ids]}`.
- `anchor_priority_by_phase`: `{phase_id: {tested?, untested?, anchor_exclude?, tested_prescription_overrides?}}`.
- `anchor_exclude`: `{tested?: [ids], untested?: [ids]}` (soft: ignored if it would empty the block).
- `heavy_slot`: `true` on the weighted-pull blocks (weekly heavy-pull slot).
- `ab_pool`: `[ids]` preferred A/B pool; `unloaded_only`: `true` → no `total_load` / `external_load` exercise.
- `ab_cycle` (A339): integer, default 2, at most 3 (`phase_anchor.AB_CYCLE_MAX`) — how many exercises an `ab` block
  rotates on; with 3 the group keeps one exercise per bodyweight-ladder family. Declared only by `core_standard.core_main`
  and `core_short.main` (catalog test).
- `rotation_exclude`: `[ids]` soft exclusion for athletes above a tested threshold on either axis (core floor: plank, dead_bug, plank_shoulder_tap).
- `prescription_overrides.deload_sets` (A312): integer — the sets of that block in a deload week (macrocycle phase of the
  session date). The resolver moves the catalog value to `stored_sets` and marks `deload_sets_applied: true`; the key
  itself never reaches the output. A row the bodyweight ladder takes over ignores it (A313: the key is dropped, the ladder's own deload dose applies).
  A328: a value strictly between 0 and 1 is a FACTOR on the picked exercise's own sets (rounded up, at least 1) — for a
  block that selects by filters; `technique_focus_gym`'s three drill blocks declare `0.5` (R3 "sets × 0.5").
- `spacing_step_down`: `{domain: [..], pattern: [..], priority: [ids], prescription_overrides?}` — the sub-maximal
  selection used after a max-hang exposure < 72 h (finger_max_strength main). Max-load finger exercises are a hard
  exclusion there; the block prescription is dropped.

Trace `blocks[].p0_trace.rotation.spacing_downgrade` (closed set):
`not_heavy_occurrence` | `heavy_pull_48h` | `heavy_pull_7d_cap` | `pre_limit_24h` | `max_hang_72h`.
`anchor_list`: `tested` | `untested` | `spacing`. `ab_slot`: `A` | `B` (| `C` with `ab_cycle: 3`, A339).
`ab_group`: the ids the block rotates on (A339); `ab_pair`: the same list, written only for a pair.
`pre_limit_source`: `plan` | `weekday_proxy` (no plan covers tomorrow: same weekday of the target's week).

---

## 5) Goal & Assessment vocabulary (v1)

### 5.1 Goal types

Allowed `goal_type` values:

- `lead_grade` — discipline = lead
- `boulder_grade` — discipline = boulder (10-week macrocycle, boulder session pool)
- `all_round` — discipline = both (lead durations + merged lead/boulder session pool, DD-B3)
- `outdoor_season` *(future)*
- `maintenance` *(future)*

### 5.2 Target styles

Allowed `target_style` values:

- `redpoint`
- `onsight`

### 5.3 Override modes

Allowed `override_mode` values:

- `null` *(no override)*
- `force_phase`
- `force_deload`

### 5.4 Self-evaluation weakness options

Allowed `self_eval` weakness values (used in `assessment.self_eval.primary_weakness` and `secondary_weakness`):

**Universal (all disciplines):**

- `fingers_give_out` — finger strength is the limiting factor *(maps to finger_strength axis, -15/-8)*
- `cant_hold_hard_moves` — lack of max strength or power on crux moves *(maps to pulling_strength axis, -10/-5)*
- `technique_errors` — falling due to poor body positioning or movement quality *(maps to technique axis, -10/-5)*
- `lack_power` — insufficient explosive power for dynamic moves *(not mapped to axis in v1)*
- `injury_prone` — frequent injuries or niggles limiting training *(not mapped to axis in v1)*

**Lead-only:**

- `pump_too_early` — forearm pump limits climbing before strength does *(maps to power_endurance axis, -8/-4 weighted; endurance axis, -10/-5)*
- `cant_read_routes` — poor route reading and beta finding *(maps to technique axis, -10/-5)*
- `cant_manage_rests` — poor ability to recover on rests during routes *(maps to endurance axis, -10/-5)*

**Boulder-only:**

- `poor_body_tension` — can't maintain tension on steep terrain, feet cut *(maps to technique axis, -10/-5)*
- `poor_dynamic_movement` — can't execute coordination/dynamic moves *(maps to power_endurance axis, -8/-4 weighted; technique axis, -10/-5)*
- `weak_on_slopers` — struggle on rounded/open-hand holds *(maps to finger_strength axis, -15/-8)*
- `poor_problem_reading` — can't read sequences or find beta efficiently *(maps to technique axis, -10/-5)*

**Discipline scope:** Universal options apply to all disciplines. Lead-only options shown for lead and both. Boulder-only options shown for boulder and both. `Both` discipline shows all options.

### 5.5 Macrocycle phases

Allowed `phase_id` values:

- `base` — Endurance Base (aerobic, volume, technique)
- `strength_power` — Strength & Power (max hang, limit boulder, general strength)
- `power_endurance` — Power Endurance (4x4, intervals, threshold)
- `performance` — Performance (limit climbing, projecting, outdoor)
- `deload` — Deload (recovery, mobility, prehab)

### 5.5.1 Macrocycle invariants

- `macrocycle.start_date` **MUST be a Monday** (ISO weekday 0). Enforced by `ensure_monday()` in all setters (onboarding, macrocycle generate, state PUT, start-week shift). Non-Monday values are auto-corrected to the previous Monday.
- `macrocycle.total_weeks` is bounded by `[_MIN_TOTAL_WEEKS_*, _MAX_TOTAL_WEEKS]` per discipline: lead = `[11, 16]`, boulder = `[8, 16]`, both/all_round alias to lead. The 16-week cap is intentional (A218 / KB consensus 2026-05-07 — Hörst dose-response + Lattice + Consuegra). Longer training horizons require multiple sequential macrocycles, started manually via `POST /api/macrocycle/start-new-cycle`. Block-stacking is **not** automatic in v1.
- Per-phase weeks respect floor/cap inequalities defined in `_PHASE_FLOORS_*` / `_PHASE_CAPS_*` (`backend/engine/macrocycle_v1.py`). Lead `base` is locked at 4 (floor==cap). The weakness adjustment can shift ±1 between two phases only when both endpoints respect the floor/cap of the new shape; otherwise it's a clean no-op.

### 5.5.2 Macrocycle history (A-NEW-MACRO)

`state.macrocycle_history` is an append-only list populated by `POST /api/macrocycle/start-new-cycle`. Each entry is a snapshot taken at the moment the previous macrocycle was retired:

```json
{
  "archived_at": "2026-05-05T15:30:00+00:00",
  "macrocycle": { "...full snapshot of state.macrocycle..." },
  "goal_at_archive": { "...snapshot of state.goal at archive time..." },
  "weeks_completed": 11,
  "total_weeks": 12,
  "completion_summary": {
    "sessions_done": 47,
    "sessions_skipped": 8,
    "sessions_planned": 60,
    "tests_completed": [{"session_id": "test_max_hang_7s", "date": "2026-02-05"}],
    "phases_completed": ["base", "strength_power", "power_endurance", "performance", "deload"]
  }
}
```

Invariants:

- Append-only from the caller's perspective. The helper `archive_current_macrocycle(state)` is NOT idempotent — calling it twice writes two entries. The endpoint guards against this by mutating a deep-copy and committing once.
- `goal_at_archive` may differ from `macrocycle.goal_snapshot`: the snapshot is taken at *generation* time; `goal_at_archive` at *archive* time (after any goal edits made mid-cycle without regenerating).
- `target_grade` is auto-remapped via `BOULDER_TO_LEAD` / `LEAD_TO_BOULDER` (highest-boulder-per-lead) whenever `goal.discipline` flips via `PUT /api/state` or via `POST /api/macrocycle/start-new-cycle`. The mapping module is `backend.engine.grade_mapping`.
- Storage cost: ~5 KB per archived cycle (~20 KB/year). No size cap in v1.

### 5.6 Outdoor spots

`outdoor_spots.discipline` values:
- `lead`
- `boulder`
- `both`

`outdoor_spots.typical_days` values: standard weekday keys (`mon`, `tue`, ..., `sun`).

`availability.*.location` value `"outdoor"` marks a slot as outdoor-only. The planner assigns
no sessions to outdoor slots. Outdoor days appear in the week plan with `outdoor_slot: true`.

Outdoor session logging conditions:
- `conditions.humidity`: `low | medium | high`
- `conditions.rock_condition`: `dry | damp | wet`
- `conditions.wind`: `none | light | strong`

(Manual outdoor.v1 fields. The A225 weather auto-fill stores its own payload — numeric `humidity` /
`wind`, `temperature`, `condition_band`, … — so `conditions` is free-form; only `temperature` (number)
and `condition_band` (`prime | ok | poor_hot_humid | poor_cold_dry`) are validated. Contract:
`backend/data/schemas/outdoor_session_entry.v1.json`, also read by climb-watch.)

**`technique_target`** (A329, D288 R8 — optional, top level of the outdoor entry, one per crag):
`{metric: "foot_slips_per_go" | "sample_readjust", value: number 0-30, sample?: string ≤ 80}` —
`foot_slips_per_go` = foot slips per go on the project (athlete_plan §7, catalog `outdoor_technique_day`),
`sample_readjust` = foot readjustments on one sample pitch (the A298 FEET ladder measure); `value` may be a
per-go mean (decimal); `sample` = the route / pitch measured. The only reading is
`outdoor_log.technique_target_of(entry)` (normalised `{metric, value: float, sample?}` or None when absent or
invalid), used by `validate_outdoor_entry` (422 / rejected import) and `key_sessions_v1`. Request models:
`OutdoorTechniqueTarget` (`extra: forbid`) on `OutdoorSessionLog` (POST, PUT by inheritance) and
`OutdoorSessionFinishRequest`. PUT: absent keeps the stored one (A324), `null` clears it. B412 merge: not a
merge-owned key — the stored target stays, filled from a second session only when missing; a correction goes
through the PUT. It never moves the FEET ladder (A298) in this step. UI (R8-b, A330: `OutdoorLogForm` + `src/lib/outdoor-technique.ts`; edit: unchanged → sent as is, cleared → `null`, never sent → left out): a box «Technique
(counts for the key)» — metric picker «Foot slips per go» / «Foot readjustments on a sample pitch», a number,
an optional route / pitch; the card line «Technique — done outdoors: 2 foot slips per go (Isatis L1)».

### 5.6.1 Outdoor attempt: result and rope role (A324)

One outdoor attempt = `routes[].attempts[]` of an outdoor log. Single reading for every backend
reader: `backend/engine/outdoor_attempt.py` (frontend twin `src/lib/outdoor-result.ts`); a static scan
in `test_a324_rope_role_aid.py` forbids `result == "sent"` comparisons anywhere else in the backend.
Frontend: every view reads an attempt through the attempt-level helpers of `src/lib/outdoor-result.ts`
(`isLeadSend`, `attemptLabel(a)`, …; a bare result string reads as lead) and the route styles through
`src/lib/outdoor-routes.ts`; `b393-topped-out.test.ts` forbids `.result === "sent"` and helpers called on
the bare `.result` in the views. Colours: Sent green (lead only), Second clean / TR clean blue (`info`),
A0 and Top w/ rests amber, Fell red. The app never writes `rope_role: "lead"` (`withRopeRole`).

| field | values | meaning |
|-------|--------|---------|
| `result` | `sent` | clean to the top |
| | `fell` | did not reach the top |
| | `topped_out` | to the top with rests on the rope (hangdog, B393) |
| | `aid` | to the top pulling on the gear — **A0** (A324). Rope only |
| `rope_role` | absent \| `lead` | on the sharp end. **Absent = lead**: every pre-A324 log is a lead log, no migration. The backend stores `lead` as absent, so a lead log written by any client stays byte-identical |
| | `second` | seconded (follower on a multi-pitch) |
| | `toprope` | top-rope. Exact spelling: never `top_rope` / `tr` (422) |

- **Send** = `sent` on lead (`is_lead_send`, `route_lead_sent`). It is the only result that counts in
  `compute_outdoor_stats` (sent %, top grade, onsight auto-detect), the weekly report (`routes_sent`,
  `top_grade_sent`, onsight %), milestones (new hardest grade, first onsight), A292 evidence (§2.10.2b)
  and the derived try-hard count.
- **Clean, not on lead** = `sent` on `second` / `toprope` (`is_clean_non_lead`): shown «Second clean» /
  «TR clean» (blue, never green), never a send. Route classes are exclusive, in this order: sent on
  lead > clean not on lead (`route_clean_non_lead`) > A0 (`route_aid`). Report: `routes_clean_non_lead`
  (additive); athlete context `recent.outdoor[]`: `sent`, `clean_non_lead`, `aid`.
- **Boulder**: no rope role, no `aid`. A boulder route (its own `discipline`, else the session's when the
  route has none; a `both` session is not guessed) is **normalised** server-side — `rope_role` dropped,
  `aid` → `fell`, logged — never rejected: a 422 makes the offline outbox drop the whole day and fails
  the live session's finish. Unknown spellings are rejected (request models: 422; `validate_outdoor_entry`
  for script imports).
- **Long routes**: one route per pitch (`«Route (Crag) – L1…Ln»`), one attempt each — no `pitches[]`.
- **Load** (`outdoor_log`), per attempt in both formulas: `rope_role` factor × result factor.
  - `ROPE_ROLE_LOAD_FACTOR` = lead 1.0, second 0.85, toprope 0.85 — **ENGINEERING CONSTANT** (the
    direction is documented: higher lactate / heart rate / anxiety on lead than on top-rope for
    intermediate climbers, Draper et al. 2010, Hodgson et al. 2009; the size is ours). Applied after
    `_V2_FLOOR`, so a 6a+ on second weighs 5.1 (< the 6.0 floor) and enters the top-2 choice
    discounted; the volume factor still counts every attempt.
  - Result factor — v2 (B394, logs with `load_ref_grade`): 1.0 for every result, `aid` included (A0
    weighs like a fall). B327 (older logs): `fell` 0.8, `sent` / `topped_out` / `aid` 1.0.
  - Daniele's real days: 31/10 Cancer (8 pitches, alternate leads) 39 → 37; 01/11 La Crique (second
    burn on Cernes on top-rope) 47 → 44. Logs without `rope_role` keep their exact numbers.
- **Unchanged on purpose**: `stimulus.outdoor_hard_days` (and so finger-hard days, the 48 h gap, the
  pre-test block, the guards) and `key_sessions_v1` read the grade attempted, not the result nor the
  role — a 7c+ on top-rope loads the fingers like on lead. Pinned by a test.
- **Athlete context** (`VERSION` a324.1; b414.1 drops `ramp` from the anchor rows; b414.2 adds the expiry fields, §4.5b): CLI recent line «N vie, S chiuse» — with clean seconds or A0
  «S chiuse da primo, C pulite da secondo/TR, A in A0»; derived try-hard (`tryhard_from_results`) counts
  only lead attempts, token `AID` (A0 on lead) is a non-send (`fall_pct_of_non_send = FALL / (FALL +
  TOPPED_OUT + AID)`), second / top-rope attempts are left out and listed (`non_lead_excluded`,
  `non_lead_routes`, CLI line «Esclusi dal conteggio …»). The formal note count is unchanged.
- **Coach prompt** (`prompt_builder._outdoor_log_line`): per route, lead groups in the B328 words and
  order (`sent xN + fell xN`), then `top w/ rests`, `A0`, then `second clean`, `fell (second)`, … ,
  `top-rope clean`, `fell (top-rope)`, …; a send style (`onsight` / `flash` / `redpoint`) is shown only
  on a route sent on lead. Fixed rule: a second / top-rope clean ascent is not a send, A0 is not free.
- **PUT `/api/outdoor/log`** (B401 residual): every top-level key of the replaced entry the request does
  not send is kept (`outdoor_log.carry_over_unsent_keys`: `day_type`, `conditions`, `route_profile`,
  `spot_id`, `energy_level`, `overall_feeling`…); a key sent as `null` is cleared; `spot_id` is not
  carried on a rename; `log_version` / `load_ref_grade` / `load_score` never, and neither are `routes`
  and `notes` (the edit form owns them: absent = empty, as a pre-A324 form clears its notes).
- **Plan day after a rename or a per-crag delete** (A324 review): a `PUT` that renames a crag
  (`original_spot_name` ≠ `spot_name`) and a `DELETE ?spot_name=` that leaves other crags that date
  re-sync the plan day through `_sync_plan_after_outdoor_log(…, dropped_spot=…)`: the gone crag leaves
  `outdoor_spot_name` (`_drop_crag_from_label`, never emptied) and `outdoor_load_score` is the total of
  the crags still logged; `state.outdoor_log` follows. Deleting a day's last crag leaves the plan as before.

### 5.6.2 Second session at a crag already logged that day (B412)

A day holds one `outdoor_logs` row per crag (B341). `append_outdoor_session` (behind `POST /api/outdoor/log`
and the live session's `finish`) no longer overwrites that row: the new session is **folded** into it
(`outdoor_log.merge_outdoor_sessions`) — what one session lasting both would have saved.

- **Routes**: the stored ones, then the new ones. A new route with the same name (B362 identity: case and
  spaces ignored) **and** grade as a stored one adds its attempts to it — sorted by `logged_at` when every
  attempt has one, else in arrival order. Style, as `live-route-logger.tsx` addAttempt: more than one
  attempt rules out `onsight` / `flash`, the stored style wins over the new one, a route sent on lead with
  no style left is `redpoint`. The new session's own routes are never folded into each other.
  - **Placeholder names never fold**: `route N` / `problem N` (the live logger's name for an unnamed route,
    counted from 1 in every session) say nothing about which route it was.
  - **A closed first go stays**: a stored route with one attempt sent on lead and a first-go style (none,
    `onsight`, `flash`) is the day's first go and it went — A292 evidence, which needs a single attempt. A new
    climb of it is listed apart with `style: "repeat"`. Unless the new attempts are earlier (`logged_at`): then
    the stored go was no first go and the attempts fold.
- **Entry**: `duration_minutes` add up; `notes` joined with a blank line (identical notes once); two
  disciplines → `both`; `load_ref_grade` stays the stored one (B394); every other key keeps the stored
  value and is filled from the new session only when missing (`day_type`, `conditions`, `spot_id`…).
- **Replay** (`session_keys`): every log written since B412 records the fingerprint of each session it
  holds (`outdoor_session_fingerprint`: sha256 of the entry without `log_version` / `load_ref_grade` /
  `load_score` / `session_keys`, taken **before** `canonicalize_route_names`, whose result depends on the
  other days). A write whose fingerprint is in the list — or that equals a log written before B412, which
  has none — changes nothing: the offline outbox can replay a POST whose response was lost, even after a
  pencil edit (a `PUT` carries the keys). More than one key = a log holding several sessions
  (`is_merged_outdoor_log`): `scripts/export_training_log.py` gives it no clock window (the save time
  anchors neither session).
- **Read first**: the crag's row is read before the write, matched on the exact `spot_name` (the Supabase
  key); a failed read is an `OSError` → HTTP 500, which the outbox retries — never a blind overwrite.
- The caller's `entry` becomes the crag's whole log: the plan sync and the finish's `load_score` use it.
- **Frontend**: the new-log form still refuses a crag already logged that day (B410: most likely the same
  outing logged twice), except when it finishes a live session (`OutdoorLogForm` `liveSession`; a session
  started offline posts through the form).

### 5.7 Weekly overrides

```
weekly_overrides: dict[str, WeekOverride]
  Key: week start_date as ISO string (always a Monday)
  Value: { days: dict[weekday_long, DayOverride], created_at: ISO datetime }

DayOverride: { available: bool, location: "gym"|"outdoor"|"home"|"rest", gym_id?: string }
  Only days that differ from settings defaults are stored.
  Missing days in override = use settings defaults.
  Weekday keys use full names: monday, tuesday, ..., sunday.
```

The override is a **temporary layer** — it never modifies `state.availability`.
The planner merges the override into availability before planning (in `week.py`).
Past-week overrides are kept for history but are never read by the planner.

### 5.7.1 Replanner adjustments (B287/R-5, B366) → guard alerts (A301)

**A301 (2026-10-05): after a user action nothing is downshifted.** Quick-add, override, move, custom / generated /
planned session, change of gym, outdoor day, mark done/skipped, feedback: the reconcile (finger gap + hard cap),
the three ripples (quick-add day+1, override day+1/day+2, outdoor day+1), the finger compensation and the
protected-neighbour guard no longer rewrite anything. `adjustments[]` stays in every response and in the
`quick_add` / `day_override` adaptations for the contract, always empty. Legacy plans may still carry the old
records (`{type: "reconcile"}`, `{type: "outdoor_ripple"}`, `finger_compensation*`) and the old reasons on
rewritten sessions:

```
Adjustment (legacy): { date, slot, action: "downgraded", reason, previous_session_id, session_id }
  reason ∈ finger_spacing_downshift | hard_cap_downshift | quick_add_ripple
         | recovery_ripple_proportional | recovery_ripple | outdoor_ripple
```

`_reconcile` has no engine caller since B414 (its last one, the post-merge `regeneration_guard_warnings` probe, was removed); the enforcers stay pinned by their tests.

```
GuardWarning (backend/engine/guards_v1.py, computed at read, NEVER persisted):
  { code, severity: "warning", date, slot, session_id, name, user_owned,
    with: [{date, slot, session_id}], message, …code-specific }
  code ∈ finger_gap        session tagged finger within ceil(recovery_multiplier) days of an earlier finger
                           day (prev week seeded); + gap_days
       | finger_low_gap    (A327) a finger session < FINGER_LOW_GAP_H (6 h) × recovery_multiplier from another
                           one when at least one of the two is LOW (stimulus.finger_load_of), on the SLOT_HOUR clock
                           (no slot = 19:00; a crag day that counts is high 08:00-18:00) — the later one flagged —
                           or a low session past FINGER_LOW_MAX_PER_DAY (2) on its day; + detail (gap | per_day),
                           gap_h, low_count. finger_gap is high–high only since A327
       | finger_test_72h   finger-hard session ≤ 72 h before a finger max test (RETEST_BLOCK_H)
       | heavy_pull_7d     > 2 heavy-pull days (≥ 85 % 1RM, key_sessions_v1._is_heavy_pull) in 7 days;
                           + count, limit
       | hiit_near_max     HIIT (stimulus.is_hiit_like) less than 24 h before a max session
                           (stimulus.is_max_for_hiit: finger-hard or pulling max), or on / within
                           24 h before a crag day (B405, complementary_v1.hiit_too_close)
       | hard_cap          hard days (done count, skipped not; HIIT is not hard) > plan cap, on the days
                           past the cap; + count, cap
       | pre_trip          hard session on a compute_taper_windows no_hard day (needs state.trips)
       | post_outdoor      hard/finger session the day after an outdoor day that counts (B372, below);
                           + outdoor_load, outdoor
       | finger_hard_cap   (A327) finger-hard exposure days (stimulus.is_finger_hard_exposure) + crag days that
                           count (B372) > FINGER_HARD_WEEKLY_MAX (3) in the week; repeaters at 60-80 % not counted;
                           the latest sessions past the cap are flagged (count code); + count, cap
       | max_hang_cap      (A327) max-hang days (stimulus.is_max_hang_session) > MAX_HANG_WEEKLY_MAX (2) in the
                           week; latest flagged (count code); + count, cap
       | crag_block        (A327) after ≥ CRAG_BLOCK_MIN_DAYS (2) consecutive crag days that count: c+1 not a true
                           rest day (is_rest_day_session), c+2 a hard session, or a finger session starting before
                           last crag day 18:00 (OUTDOOR_END_HOUR) + CRAG_BLOCK_FINGER_H (72 h); one alert per
                           session; + detail (rest_day | no_hard | finger_72h), crag_days, finger_ok_from
                           (YYYY-MM-DDTHH:00), outdoor; with = the crag days. post_outdoor skips c+1
       | hard_back_to_back hard session (HIIT is not hard) the day after a hard day, when at least one of the two
                           is user-owned (a pair the planner made alone is not flagged); the later one is
                           flagged, the earlier when the later is done/past (A301 review)
       | low_rest_days     (A305) WEEK-level: < MIN_REST_DAYS (2) true rest days in the 7 days. A rest day holds
                           no live session but recovery / prehab (REST_DAY_SESSION_IDS: prehab_maintenance,
                           flexibility_full, yoga_recovery, deload_recovery, regeneration_easy) or a complementary
                           lunch (slot_role complementary / C274 family); an outdoor day (is_outdoor_day or
                           counted) or an other-sport day is not. One warning: scope "week", date = the week's
                           Monday, slot / session_id null, + rest_days, min_rest_days, rest_dates. Dropped once the
                           week is over; involves() is always False for it; planner weeks carry it too. A294
                           proposals ignore it (not a recovery guard). Returned ONLY by evaluate(...,
                           include_week=True) / evaluate_week(), sent as GET /api/week `week_guard_warnings[]`
                           (never in `guard_warnings`, A305 review).
  Only sessions that can still change are flagged (not done/skipped, not before `today`); history counts.
  B421 (D289-1): `message` is reader text only — days as `Sun 13 Dec`, distances as «the day after» /
  «2 days before» / «within a day» (never «1 day(s)»), sessions by `name`, else the id made readable
  (`alert_text.session_label`; an unnamed custom is «Custom session», never `custom_cs_…`). The same
  wording applies to the key-session `conflicts[].message`, `requirements[].hint`, `check_insertion`
  `key_conflicts[].message` and `composer_guard` `warnings[].message`. Codes, `date`, `with`, `tests`,
  `finger_ok_from` and every structured field keep the ISO / id form: nothing may parse a message.
  A327 step D: the planner (`generate_phase_week`, new optional input `crag_hard_dates: [ISO]` — GET /api/week
  passes the outdoor_fatigue_days of the previous week + this one; None = the declared B382(b) reading) respects
  finger_hard_cap / max_hang_cap / crag_block on its own placements, so an engine-built week raises none of them.

  B372 — outdoor days (stimulus.outdoor_fatigue_days(state, days, load_threshold=OUTDOOR_RIPPLE_THRESHOLD,
  outdoor_rows=, since=, until=, today=) → {date: {date, status, reason, spot, load, grade, route}}). A day
  counts, first rule that applies:
    outdoor_hard      a logged route at/above the OUTDOOR-HARD threshold (also a logged day with no plan block)
    outdoor_load      day outdoor_load_score / logged load_score (summed over the day's crags) ≥ 65
    (not counted)     a log whose routes are all gradable (threshold + grade on the ladder) and none hard,
                      load < 65: an easy day, measured
    outdoor_unlogged  completed plan day (outdoor_session_status done) with no gradable route log
    outdoor_planned   a DECLARED outdoor day (stimulus.is_declared_outdoor_day: spot, outdoor_plan or block
                      planned/done) not completed, on/after `today` — a past one never completed does not count
  A bare planner `outdoor_slot` is availability, not a crag day: it counts only through its log (hard/load).
  A counted day is hard + finger for: finger_gap (both ways, one alert per session with sessions and crag days
  in `with`; the day right after is post_outdoor's), finger_test_72h (flags the test; the test the day after is
  post_outdoor's), hiit_near_max (merged into one alert with a max session), hard_cap (a hard day of the week;
  a crag day past the cap flags the latest hard session), hard_back_to_back (a hard non-finger session the day
  before), post_outdoor. Never flagged itself: in `with` as {date, slot: null, session_id: null}; the warning
  carries `outdoor: {date, reason, spot, load}`.
  evaluate(..., outdoor_rows=, next_days=) — the outdoor_logs rows; the next week's days (read only for a
  declared crag day on its Monday); build_guard_warnings(..., user_id=) reads both (rows: previous week + the
  week), and so do key_sessions_v1's proposals and check_insertion. athlete_context guards use the same days (finger_hard_today_sessions /
  finger_hard_adjacent detail = the reason; hard_cap.hard_days; hiit_ok).
```

Where they surface: `guard_warnings[]` sibling of `week_plan` (like `key_status`) on `GET /api/week/{n}`,
`POST /api/replanner/override`, `/quick-add`, `/events` (dry run too, plus `added_guard_warnings[]` = the alerts
the events ADD, from `key_sessions_v1.check_insertion`) and `POST /api/body-part-picker/start`. The legacy
`warnings[]` strings of quick-add / override carry the messages of the alerts that involve the touched session
(its date + slot; the whole date for a whole-day / outdoor override). Quick-add evaluates them with the user state,
like `guard_warnings` (A301 review). `/events` adds `warnings[]`: the notes of the call's `change_gym` events (a
lost finger session). `POST /api/body-part-picker/start` accepts an optional client-local `today`.
`guards_v1.new_warnings` keys `hard_cap` / `heavy_pull_7d` on the flagged session only (their `with` is every
other counted day).

Other A301 semantics:
- **Override = one slot.** `session_index`'s session, else every session of `slot`. With neither the slot is
  INFERRED from the day's pending ENGINE sessions (the only one's slot, else `evening` if one is there, else the
  first one's, else `evening`) and only engine sessions of that slot are replaced — a user-owned session is never
  replaced by inference (with nothing replaceable the new session is added next to it). Done/skipped blocks
  only the targeted slot (and only when nothing there is replaceable, for an inferred target).
- **`whole_day`** (A301 review, `OverrideRequest.whole_day: bool | null`): every pending ENGINE session of the
  day is replaced by the one new session (evening if one was there); user-owned and done/skipped sessions stay;
  422 when nothing is replaceable and the day holds a done/skipped session. `null` ⇒ `true` for `intent: "rest"`
  sent without `session_index`/`slot` — the "Skip day" button. The adaptation records `whole_day`, `slot` (the
  new session's), `replaced_session_id` + `replaced_slot` (one session, slot override) or `replaced_slots`
  (always, for whole-day), and `warnings: ["finger session replaced on … — not compensated elsewhere"]` when a
  finger session was lost.
  An outdoor override keeps the day's user-owned sessions and drops the engine's.
- **`move_session`** onto a done/skipped session → `ValueError` → 422. A planned session there (engine or the
  user's) is replaced, as before.
- **`SessionNotInPlan`** (B414, INBOX-2026-11-04-ORPHAN, `replanner_v1`): `mark_done` whose `session_ref` / `slot`
  match nothing on that day of the plan (removed or replaced since the client loaded it). A `ValueError` subclass:
  `/events` → 422, dry run included, nothing written (no completion-log row — before B414 an orphan row was
  logged for a session that was not there). A `mark_done` on a session already done is matched (idempotent), not an
  orphan. **`/feedback` (B414 step 27):** **409** `session_not_in_plan` before any write —
  `detail: {code, message, date, session_id, day_sessions: [{session_id, slot, status, name}]}`, never a
  `current_revision` — when the day is in the stored plan (`current_week_plan` if it covers the date, else
  `week_plans[monday]`, the B216 rollover) and no session there matches with the same `_session_matches` (a skip
  stub with `skipped_session_id` is not the session); the inline mark_done's `SessionNotInPlan` is the same 409
  (backstop, never the B216 retry). A date no stored plan covers and a session already done stay 200.
  **Client (B414 step 24):** `request()` turns the `/events` 422 (the sentence above) and the `/feedback`
  409 (`detail.code: "session_not_in_plan"`, step 27) into `SessionNotInPlanError` (`lib/session-not-in-plan.ts`,
  never a `StalePlanError`). The guided player keeps the exact body on the phone with an **`orphan`** mark
  (`{detectedAt, daySessions?}`, localStorage only) and shows the choices: *in place of X* (`remove_session` X +
  `add_planned_session` / `add_custom_session` in X's slot, after a dry run that must show the session on the day),
  *as an extra* (only with a free slot), *discard* (confirmed); a `generated_` session cannot be placed back. The
  replay skips an `orphan` entry (`PendingSyncResult.undecided` counts the newly refused ones; the queue goes on)
  and /today lists them (`OrphanSessionsBanner`).
- **Quick-add `force`**: compatibility no-op (no `forced`, no `user_forced` stamp); every quick-add is applied.
- **`change_gym`** losing a finger session: no compensation; the `change_gym` adaptation gets
  `lost_finger: true` + a warning string. A319: the catalog `required_equipment` of `test_max_weighted_pullup`
  and `test_max_hang_pullup` holds `weight` (the gym's list is expanded: dumbbell / kettlebell / barbell imply
  it), so a 2RM moved to a gym without weights becomes `complementary_conditioning`. B414 (A319-CHANGE-GYM):
  the combined moved where the hangboard is (equipment only) but not the rest becomes `test_max_hang_7s` —
  `explain` = `gym_change: …`, the missing equipment, and its finger stamp as `retest:<trigger>` (the
  `retest:pulling:*` stamp goes), no `lost_finger`, warning `"… : the pull-up test waits for its next turn"`;
  without a hangboard, `complementary_conditioning` + `lost_finger` as before (never the 2RM alone). To home:
  the event's `home_equipment`, else the saved `state.equipment.home` (the router passes it; None = not checked,
  a list — even empty — is the kit).
  A326 (stimulus-aware replacement, tests excluded): the third `explain` entry of a replaced session names why
  it was chosen — **`kept_key=<key>`** (a key the session carried, another carrier of it fits the new place),
  **`same_load`** (a primary phase-pool session with the same hard / finger tags), **`open_key=<key>[+<key>]`**
  (home: a key still open this week; `+` when one session covers several, e.g. `finger_max+pulling_max` →
  `strength_long`), **`strength_maintenance`** (home, nothing open: `finger_maintenance_home`). No note = the B414
  chain (`complementary_conditioning` / `regeneration_easy`). The warning string is unchanged
  (`"<old> → <new> (<reason>)"`).
- **`blocked:no_paired_slot`** (`retest_policy.SKIP_NO_PAIRED_SLOT`): the pull-up test waits for its next
  turn — PASS 3a found no slot next to the hang, or (B414) a change of gym kept the combined's hang alone
  (`_generated_week_skip`: pulling row `combined` + a finger-only test at its `placed_date`/`placed_slot`).
- **`complete_outdoor`**: stores `outdoor_load_score`, no ripple (`allow_ripple` accepted and ignored).
- **A294 proposals** (`_propose_for`) reject a candidate that would ADD a guard alert to the week
  (rejection `reason: "guard_alert"`, `codes[]`, `with[]`) — the engine's proposal never needs a neighbour to
  move, so `side_effects` is empty in practice. `check_insertion` no longer produces `key_removed` /
  `key_replaced` / `test_downgraded` from an insertion (they came from reconcile downshifts).

Display only (A335, frontend `lib/week-alerts.ts`, nothing stored): each alert is shown **once**. `splitWeekAlerts`
splits the week's alerts into **`onSessions`** (shown inline on a session card: `alertsForSession`, so never on a
done / skipped session) and **`offSessions`** (listed in the /week alerts card, which only points to the days of the
others); /today does the same per day (`alertsOffSessions`, A308). Folded past days on /week carry a
**`PastDayStatus`** (`lib/day-layout.ts`): `done` · `partial` ("1/2 done") · `skipped` · `not_logged` (a past
session never marked) · `rest`. Slot labels come from `lib/slot-label.ts` (`morning` → Morning, `lunch` → Lunch,
`afternoon` → Afternoon, `evening` → Evening).

### 5.7.2 User-owned sessions and stale weeks (B369)

```
is_user_owned(session)    (backend/engine/user_owned.py — the ONE predicate of every regeneration path)
  = forced | is_custom | _user_edited
    | constraints_applied ∩ {quick_add, user_forced, manual_override, key_reschedule,
                             custom_add, generated_add, user_moved} ≠ ∅
is_preservable(session)   = status ∈ {done, skipped} | is_user_owned(session)
```

- **`user_moved`** (constraint, B369): stamped by `move_session` on the moved session. The logged event gains
  `moved_session_id` (what left the source slot).
- **`day_override.whole_day`** (adaptation, B369): `true` when the override replaced every session of the day.
- **`day_override.replaced_slots`** (adaptation, B369 review): whole-day override → the slots the day held at
  override time (a slot added later by a new structure still gets the engine's session).
  **`replaced_session_id` / `replaced_slot`**: partial override (`session_index`) → the one session it replaced.
  A partial override with no `slot` in the request takes the replaced session's slot (`OverrideRequest.slot` is
  now optional; whole-day default stays `evening`).
- **`move_session` event `replaced_session_id`** (B369 review): the session the move overwrote in the target slot.
- **`remove_session` event `removed_slot` / `removed_owned`** (B382): the slot the removed session sat in and
  whether it was the user's own (`is_user_owned`), added by `apply_events` to the logged event (the app sends the
  id only). `user_owned.slot_emptied` → the `(date, slot)` pairs the user emptied: the planner leaves them empty
  and the merge drops any engine session there. A `remove_outdoor` cancels that day's removals logged before its
  `add_outdoor` (D2).
- **`change_gym` adaptation** `{type: "change_gym", date, new_location, new_gym_id, slot?, warnings, lost_finger?}`
  — B414: `slot` (optional, the event's) = only that slot changed; absent = the whole day (the app; every record
  before B414). `user_owned.gym_changes(plan)` → `{date: {slot | None: {location, gym_id}}}` (last record of a
  date wins; a whole-day record resets the slots named before it): the place the planner re-reads on a
  regeneration of the same week (B369-P6 Option B, not a user marker).
- **User removals** = `adaptations[]` events `remove_session` (`date`, `session_ref`/`slot`), the source side of
  `move_session` (`from_date`, `session_ref` or `moved_session_id`, `from_slot`) and its `replaced_session_id` at
  `to_date`/`to_slot`, `day_override` `replaced_session_id`/`replaced_slot` and `replaced_slots`, and the whole
  date for an outdoor override or a pre-review `whole_day` one without `replaced_slots`. Read by
  `user_owned.removed_refs` / `whole_day_override_dates`; the merge carries `adaptations[]` forward so the next
  regeneration still honours them. An engine session leaves a regenerated day only through a removal: a slot
  shared by a user session and an engine session keeps both; a slot the user's session took over (skip stub,
  done, edit) does not get the engine's session back. **A320:** removing or replacing a **retest-policy test**
  (not moving it, not an automatic A315 re-schedule) is also the athlete's decline of that test for the week
  (§4.5b): the regeneration does not put it back on another day of the week.
- **`regeneration_guard_warnings`** (adaptation, B369 review) — **removed in B414** (read by nobody): it said
  what the guards would downshift once the merge put the user's sessions back. The planner now respects the
  finger gap, the hard gap and the hard cap around the user's sessions of the week from today on (B369-P6
  point 1, `planner_v2` `_user_finger` / `_user_hard`, `_near_anchor`); a record left in a stored plan is
  dropped by the next merge, never written again.
- **Ownership markers survive guard rewrites** (B369 review): the reconcile probe keeps the user markers in
  `constraints_applied` (`user_owned.carry_user_markers`). Since A301 no user action rewrites anything, so this
  only matters for legacy plans.
- **`_stale`** (week plan flag, B369): set by `deps.mark_weeks_stale` on the cached current/future weeks (never a
  past week) by `invalidate_week_cache` (macrocycle generate, onboarding, start-week, test-reminder confirm),
  `PUT /api/state` when `availability` / `planning_prefs` / `weekly_overrides` actually change,
  `PUT`/`DELETE /api/weekly-override/{week}` (that week only), `start-new-cycle` (weeks ≥ the new start),
  resume (weeks ≥ this Monday), `POST /api/retest/decline` (A320: only the weeks it removed an engine test
  from, after `stamp_revision`, and the cached week the test now belongs to — `week_to_reopen`, §4.5b) and
  `DELETE /api/retest/decline/{axis}` (A320: the weeks ≥ this Monday generated under the decline, and the weeks it took a test placed under a postpone from). The current week's frozen floor is `max(preserve_before, client today)` — the
  client cannot lower it below its own today (B369 review). `weekly_load_summary.planned_load` is restored from
  the old plan only when the regeneration skipped days of the week. `GET /api/week` regenerates a stale week through
  `regenerate_preserving_completed` and saves it without the flag; `persist_week_plan` keeps the flag on an edit.
  Replaces the deletions and the `_prev_week_plan` stash (no longer written; a legacy stash is merged only when it
  is the same week, else discarded).
- **`regeneration_failed: true`** (GET `/api/week` response, additive): the regeneration or the merge raised —
  the cached plan is served unchanged, nothing is saved, the week stays stale.
- **Resume response:** `weeks_marked_stale` (new); `weeks_shifted` / `weeks_dropped` kept, always 0.
- **`adaptive_suggestion`** (`POST /api/feedback` response, additive, B369): `{kind: lighten_next_hard |
  recovery_day, target_date, reason, plan_changed: false, message, session_id?, session_name?, user_owned?}`.
  The adaptive replan after very_hard/fail no longer changes the plan; `apply_adaptive_replan` is gone and no
  `{type: "adaptive_replan"}` adaptation is written any more.
- **`plan_revision`** after a merge = `max(old, new) + 1` (monotonic across regenerations).
- **`plan_revision` (B371)** — monotonic on **every** write of a week: `persist_week_plan` (events, override,
  quick-add, session/*, feedback, body-part picker, outdoor sync) and the GET regeneration stamp it strictly above
  the stored one (`plan_revision.stamp_revision`); `mark_weeks_stale` raises it on the transition to stale.
  GET `/api/week` always returns one (`1` for a plan from before B369).
- **`base_revision`** (B371, request field of `/api/replanner/events|override|quick-add` and
  `/api/session/add-exercise|remove-exercise|surface-override`): the `plan_revision` the client is editing. ≠ stored
  → **409** `{detail, code: "stale_plan", current_revision, week_start, week_plan}`, nothing written. Absent (a
  client from before B371) → accepted and logged. A dry run is never refused.
- **Read-time fields** (B371, `plan_revision.strip_derived`): response siblings (`guard_warnings`, `key_status`, …),
  `_stale`, `process_cue` on unplayed sessions and the `exercises` of unplayed custom sessions (anchored loads, B364)
  are replaced by / dropped in favour of the stored plan before a client plan is applied. On a **played** session
  (B414, PLAYED-SESSION-READ-KEYS) the four keys GET attaches at read — `process_cue`, `feedback_summary`,
  `exercise_feedback`, `session_duration_seconds` — take the value of the stored played twin (same
  `(date, slot, session_id)`, matched in order) and are removed when the twin has none: the stored
  `session_duration_seconds` (written by `/feedback`, max of every resubmit) always wins over the client's copy and is
  never dropped. No stored twin (a client from before B371) → only `process_cue` goes. Every other field of a played
  session is kept as sent.
- **Write responses = read view** (B371 review, `plan_revision.read_view`): every write endpoint that returns a
  `week_plan` (events, override, quick-add, session/*, feedback) returns the same view GET serves (custom rows with
  anchored loads, ladder doses, measures, limit targets, rest default; B414: also the feedback pills of done sessions
  from `feedback_log` and the A141 `process_cue` of every session, seeded on the user like GET); the stored plan stays
  raw.
- **Played custom = what was shown** (B371 review, `plan_revision.freeze_played_customs`): a custom session marked
  done/skipped (`/events` or `/feedback`) stores the read-time view of that moment, never re-derived afterwards.
- **Feedback revision** (B371 review): `/feedback` saves (and bumps) only a week whose content it changed; the inline
  mark_done is skipped when the session is already done.
- **Per-user write lock** (B371 review, `plan_revision.serialized_by_user`): events, override, quick-add, session/*,
  feedback, outdoor log POST/PUT, outdoor finish and the retest decline POST/DELETE (A320) run under one per-user
  lock in the process — the revision check
  and the save are atomic. Residual: more than one worker/replica, or the unlocked writers (GET regeneration,
  `PUT /api/state`).

### 5.7.3 Slot roles and complementary rotation (A300)

```
availability.<weekday>.<slot>  (all optional; absent ⇒ planner byte-identical to pre-A300)
  role:         "primary" | "complementary" | "any"        (default "any")
  max_minutes:  int 10..240 — sessions whose catalog time_budget.hard_cap_min
                (else target_duration_min) is longer never go on this slot (every pass)
  focus:        FocusFamily — pins the family of a complementary slot

planning_prefs
  complementary_rotation:           list[FocusFamily]   (default legs, hiit, z2, upper_push_arms — arms_shoulders is opt-in)
  complementary_rotation_by_phase:  { phase_id: list[FocusFamily] }  (replaces the rotation of that phase)

FocusFamily → catalog sessions (first that fits slot equipment, max_minutes, max_per_week)
  legs             legs_maintenance_lunch | legs_strength | lower_body_gym
  hiit             treadmill_hiit_4x4
  z2               treadmill_zone2_cardio
  upper_push_arms  upper_push_arms_lunch (carries the biceps curl) | upper_body_weights
  arms_shoulders   arms_shoulders_handstand_lunch (A318: handstand + shoulders, triceps, hammer curl — carries the biceps rule)
Phase variant (default): deload → hiit becomes z2.
```

- **`complementary`** slots are invisible to every placement pass of `planner_v2` (PASS 1/1.5/2/2.2/2.5/2.6/3a/3,
  test week) and to the A294 re-schedule proposals (`planner_v2._primary_view`): primaries, quality floors,
  tests and substitutions never land there. They are filled last (after the deload transform) by
  `complementary_v1.place_complementary`, one session per slot, with their own budget — outside
  `target_training_days_per_week`, the target-days pruning and the hard cap (the deload 5-session cap is gone, A328).
  `primary` / `any` slots are used by the primary passes exactly as before; the complementary pass never uses them.
- **Adaptive pairing** family ↔ slot, by minimum penalty over the week's actual primaries **and the user's own
  sessions** (ties → rotation order, deterministic; the catalog `max_per_week` is counted along each pairing):
  HIIT not in the 24 h before a max session (B405, `hiit_too_close` on the slot clock 8 / 13 / 19: finger-hard,
  pulling max, test, `intensity: max` — a lunch HIIT the day before an evening max, ~30 h, is clean) nor on / within 24 h before an
  outdoor day (outdoor slot, day-level `outdoor_spot_*` / `outdoor_plan` / `outdoor_session_status`, trip
  departure); HIIT and legs not on a pre-trip no-hard day; at most **1 HIIT/week** (`stimulus.is_hiit_like`; HIIT is `hard: false`, never consumes
  the hard-day cap); biceps not within 24 h before a heavy pull (`is_pulling_hard_session`); legs not within
  48 h before a limit session (`limit_power` or max-intensity climbing on a wall) or an outdoor day; Z2
  anywhere. Time model: morning 08:00, lunch 13:00, evening 19:00, outdoor day from 08:00.
- **Penalties, never blocks.** Generated session fields: `slot_role: "complementary"`, `focus`, explain
  `pass_complementary:a300`. Week plan fields (only when a complementary slot exists):
  `secondary_warnings: [{date, slot, session_id, focus, code, with}]` with
  `code ∈ hiit_near_max | biceps_before_heavy_pull | legs_before_limit | hiit_weekly_cap | pretrip_no_hard`, and
  `unmet_secondary: [{date, slot, focus, reason, candidates?}]` with
  `reason ∈ no_focus | rotation_exhausted | no_session_fits | rotation_overflow` (`rotation_overflow`: a family
  of the week's rotation with no slot left, `date`/`slot` null). Warnings cover the engine lunches and every
  user-owned session of a family (custom "Work — HIIT", forced, moved) — alerts only; done/skipped are history.
  A pinned `focus` ignores the catalog `max_per_week` (user decision → `hiit_weekly_cap` alert).
- **Regeneration** (`generate_phase_week(existing_week_plan=…)`, GET `/api/week` passes the cached plan on
  force / stale): the week is read as the B369 merge will put it back. Lived days (before `today`, or `today`
  with a done session) count what is there; on the other days every preservable session (`is_preservable`)
  stays, and a complementary slot holding one, or emptied by the user (`user_owned.removal_records`:
  `removed` / `replaced` consume the family, `moved` is counted where it landed; a whole-day override), is
  **never refilled**. A skip stub counts as the session it replaced (`skipped_original` /
  `skipped_session_id`) — consumed, not a HIIT done. Families and HIITs found there count toward the week.
- **Beyond the week**: `trip_start_dates` (`complementary_v1.trip_start_dates(trips, week_start)`, departures up
  to the Tuesday after) and `next_week_plan` (its first two days) feed the rules.
- **Alerts after edits**: `complementary_v1.refresh_secondary_warnings(week_plan, state)` recomputes
  `secondary_warnings` on the stored week — after the B369 merge in GET `/api/week` and in
  `persist_week_plan` (move, quick-add, key re-schedule, feedback…). No-op for a week without the key.
- **HIIT single source** (`stimulus.is_hiit_like`): catalog `tags.hiit` / `conditioning_hiit` exercises
  (`is_hiit_session`), the `HIIT|VO2` name regex only for legacy customs without an explicit `tags.hiit`.
  Used by the complementary pass and by `athlete_context` (`hiit` of a session view, `HIIT_ON_GUARD_DAY`).
- **Validation**: `PUT /api/state` and `POST /api/onboarding/complete` answer 422 on an unknown `role` /
  `focus`, an out-of-range `max_minutes` or an unknown family/phase in the rotation
  (`complementary_v1.validate_structure`). A weekly override of a slot keeps its `role` / `max_minutes` / `focus`.

---

### 5.8 Exercise sort category (A121)

Derived at resolution time from `role`, `domain`, and `pattern` fields — NOT stored in exercise JSON.
Used to reorder exercises within a resolved session based on macrocycle phase.

14 values:
- `warmup` — general/specific warm-up
- `activation` — scapular, rotator cuff activation
- `aerobic_pure` — ARC, continuous climbing, regeneration
- `threshold` — threshold climbing, route volume
- `strength_neural` — max hangs, contact strength, finger max strength
- `power` — limit bouldering, explosive pulling
- `pe_intervals` — 4×4, linked boulders, route intervals
- `finger_endurance` — repeaters, density hangs, Lopez subhangs; B414: also the sub-max hangs of domain `finger_aerobic_endurance` (`sub_max_capacity_hang`, `intermittent_dead_hangs`, `bar_dead_hang`…), which were `aerobic_pure`
- `pulling_supplementary` — weighted pull-ups, rows, lock-offs
- `technique` — drills (footwork, body position, constraints)
- `core` — hollow hold, L-sit, front lever, handstand
- `antagonist_prehab` — push exercises, prehab (elbow/finger/shoulder/wrist)
- `cooldown` — stretching, flexibility, mobility
- `main_unclassified` — fallback (priority 6), never discarded

Sort order varies by phase. See `backend/engine/exercise_ordering.py:PHASE_SORT_ORDER`.

---

### 5.9 Assessment profile axes

The 5 normalized axes (0-100) of the assessment radar:

- `finger_strength`
- `pulling_strength`
- `power_endurance`
- `technique`
- `endurance`

---

## 6) Free Climbing Session vocabulary (A136)

### 6.1 Free session context

`context` describes the relationship of the free session to the planned training day.

Allowed values:
- `standalone` — rest day or no planned session
- `add_on` — after a completed planned session
- `replacement` — replaces a planned session (marks it as skipped)

### 6.2 Free session mode

`session_mode` describes whether the user follows a template or climbs freely.

Allowed values:
- `template` — user selected a preset (grade target, rest, climb count)
- `free` — no structure, only phase tip
- `circuit` — timer-guided exercise circuit
- `mobility` — guided stretching/release session (A230, requires surface `mobility_stretching`)

### 6.3 Climb status (boulder)

`climb_status` describes the outcome of a single boulder problem.

Allowed values:
- `flash` — sent first try (attempts must be 1)
- `sent` — sent after multiple tries (attempts must be >= 2)
- `attempted` — not sent (attempts must be >= 1)

### 6.4 Climb style (lead only)

`climb_style` describes the style of a route attempt. Only used when `surface == "gym_routes"`.

Allowed values:
- `onsight` — first attempt, no beta
- `flash` — first attempt, with beta
- `redpoint` — sent after previous attempts
- `project` — working a route, not yet sent

Note: `repeat` is NOT a valid free-session `climb_style` (`VALID_CLIMB_STYLES` in `free_session.py` rejects it). It exists only for outdoor route logging (`outdoor_log.py`).

### 6.5 Free session surfaces

Allowed `surface` values for free climbing sessions:

- `gym_boulder` — gym boulder area
- `board_kilter` — Kilter Board
- `board_moonboard` — MoonBoard
- `board_other` — other training board (Tension, Grasshopper, custom)
- `gym_routes` — lead / top-rope routes

Note: all surfaces are always available (no equipment filter).

### 6.6 Overall feel

`overall_feel` describes the user's subjective feeling after the session.

Allowed values:
- `easy`
- `good`
- `hard`

### 6.7 Free session preset IDs

Boulder presets:
- `free_volume` — high volume, moderate grade
- `free_projecting` — few climbs at limit grade
- `free_endurance` — many easy boulders, short rest
- `free_technique` — easy problems, focus on footwork

Lead presets:
- `free_lead_volume` — many routes at moderate grade
- `free_lead_projecting` — 1-2 routes at limit
- `free_lead_endurance` — long easy routes, short rest

### 6.8 Phase compatibility

Preset phase compatibility values:
- `recommended` — good match for current phase
- `caution` — can do, but be mindful
- `not_recommended` — avoid in this phase

### 6.9 Circuit surfaces

Allowed `surface` values for circuit sessions:

- `circuit_core` — bodyweight core circuit

Non-climbing add-on surfaces (non-circuit):
- `mobility_stretching` — Stretching & Mobility pool (A230, session_mode `mobility`; superseded the planned `circuit_stretching`)

Future (not in v1):
- `circuit_warmup` — dynamic warmup circuit
- `circuit_cardio` — bodyweight cardio circuit

### 6.10 Session mode (updated)

Allowed `session_mode` values:
- `template` — user selected a preset
- `free` — no structure, only phase tip
- `circuit` — timer-guided exercise circuit
- `mobility` — guided stretching/release session (A230)
- `custom_build` — user-assembled strength session (custom builder A206 or body-part picker A213). Rendered via the same custom-session path; distinguished by `build_kind`.

### 6.11 Build kind (custom_build discriminator)

When `session_mode == "custom_build"`, the `build_kind` field identifies how the session was assembled:

- `manual` — custom session built via A206 Session Builder (user picks exercises directly)
- `body_parts` — session generated by A213 Body Part Picker (user picks body parts, engine picks exercises)

Both variants share `is_custom=true` and the same rendering path; only closed-loop progression differs (`body_parts` bypasses `apply_day_result_to_user_state` to keep ad-hoc strength days out of long-term planning).

### 6.12 Body part categories

Allowed `body_part` IDs for Body Part Picker (A213):

- `fingers` — hangboard-based finger strength
- `forearms` — wrist/forearm conditioning (excludes fingers)
- `biceps` — arm flexion work (excludes forearms)
- `triceps` — arm extension work
- `shoulders` — shoulder stability and pressing
- `back_pulling` — back and pulling strength
- `chest` — horizontal pushing
- `core` — abdominal and trunk stability
- `legs` — quads, hamstrings, calves
- `glutes` — posterior chain isolation
- `hips` — hip mobility and isolation (abduction/adduction/flexor/rotation)

### 6.13 Body Part Picker equipment modes

Allowed `equipment_mode` values for `/api/body-part-picker/*`:

- `bodyweight` — no equipment at all
- `home` — expands from `state.equipment.home` (implies `weight` when loose weights are present)
- `gym` — expands from a specific gym's equipment list (requires `gym_id`)
- `all` — union of all known equipment keys (used for default UI counts before the user picks)

### 6.14 Mobility pool vocabulary (A230)

Catalog: `backend/catalog/mobility/v1/mobility.json` — separate from `exercises.json` by design; never reachable by the climbing-session resolver.

`body_region` (11 values, picker sort order):
`forearms_wrists` → `hips_glutes` → `chest_anterior_shoulder` → `thoracic_spine` → `hip_flexors_quads` → `adductors_groin` → `lats` → `shoulders_scapula` → `hamstrings` → `calves_ankles` → `spine_rotation_obliques`

`mode`:
- `timed_hold` — countdown from `prescription_defaults.work_seconds` (editable when `hold_seconds_editable`)
- `untimed_release` — guided self-massage/pin-and-stretch, open stopwatch, no forced countdown

`type` (informational): `static` | `release` | `flow`

`priority`: `high` | `medium` | `low` (within-region sort: `untimed_release` first, then holds by priority)

Flags:
- `unilateral` — per-side entry; mandates `rest_between_reps_seconds: 10` (L→R transition)
- `pre_performance_blocked` — GATE-2: soft warning in `/pool`; **excluded** from `/generate` flows when a session is still planned the same day (when the system picks, it picks safely — A231)
- `ux_flow` — continuous breath-paced movement ("slow flow" copy), not a fixed hold
- `pnf_capable` — PNF-suitable (flag only in v1, no PNF UI)
- `kb_validated` — `false` = pending literature validation at next KB refresh

`recency_group` convention: `mobility_<body_region>`.

Guided flow generation (`/api/mobility/generate`, A231):
- `pace`: `quick` (holds ×0.7) | `standard` (×1.0) | `deep` (×1.4); holds rounded to 5s, min 10s
- `minutes`: 5–45 (hard fit — total never exceeds the budget); `rest`: 5–30s between steps
- Selection: round-robin by rank across selected regions (picker order), each region's list pre-sorted releases-first then priority — deterministic, same inputs → same flow
- `untimed_release` entries get a timed slot (45s base × pace) inside generated flows; the runner lets the user skip ahead early

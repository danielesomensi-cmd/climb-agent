/**
 * B425 — the guided player's session, built from a week-plan slot. Moved out
 * of session-card.tsx (unchanged) so the player can rebuild it from a fresh
 * copy of the plan when the session changed while it was open.
 */
import { anchoredLoadNotes } from "@/lib/anchored-load";
import { asMeasure } from "@/lib/measured-feedback";
import { asLadder } from "@/lib/bw-ladder";
import { plannedRowNotes } from "@/lib/session-note";
import { buildGuidedStateFromExercises } from "@/lib/guided-session-utils";
import { walkResolvedBlocks } from "@/lib/session-blocks";
import { pickLoadUnit } from "@/lib/load-units";
import { cardioLogOrUndefined } from "@/lib/cardio-log";
import type { GuidedExercise, GuidedSessionState, SessionSlot } from "@/lib/types";

/** Build a GuidedExercise from a resolver exercise instance */
function buildGuidedExercise(inst: Record<string, unknown>): GuidedExercise {
  const prescription = (inst.prescription ?? {}) as Record<string, unknown>;
  const suggested = (inst.suggested ?? {}) as Record<string, unknown>;
  const boulderTarget = (suggested.suggested_boulder_target ?? {}) as Record<string, unknown>;
  const rightHand = suggested.right_hand as Record<string, unknown> | undefined;
  const leftHand = suggested.left_hand as Record<string, unknown> | undefined;
  const rowNotes = plannedRowNotes(inst);  // A336: an A334 pinned note is the session's

  return {
    exerciseId: (inst.exercise_id as string) ?? "",
    name: (inst.name as string) ?? ((inst.exercise_id as string) ?? "").replace(/_/g, " "),
    category: (inst.category as string) ?? "",
    blockUid: (inst.block_uid as string) ?? "",
    loadModel: (inst.load_model as string) ?? "",
    loadUnit: pickLoadUnit(suggested.load_unit, inst.load_unit),
    unilateral: !!(inst.unilateral ?? rightHand),
    altSides: !!(inst.alt_sides),
    allowLoadLogging: !!(inst.attributes as Record<string, unknown> | undefined)?.allow_load_logging,
    prescription: {
      sets: prescription.sets as number | undefined,
      reps: prescription.reps != null ? (prescription.reps as string | number) : undefined,
      workSeconds: (prescription.work_seconds ?? prescription.hang_seconds ?? prescription.duration_seconds) as number | undefined,
      restBetweenRepsSeconds: prescription.rest_between_reps_seconds as number | undefined,
      restSeconds: (prescription.rest_between_sets_seconds ?? prescription.rest_s) as number | undefined,
      loadKg: prescription.load_kg as number | undefined,
      tempo: prescription.tempo as string | undefined,
      notes: rowNotes.howToNote,
      intensityPct: (inst.attributes as Record<string, unknown> | undefined)?.intensity_pct as number | undefined,
    },
    suggested: {
      externalLoadKg: suggested.suggested_external_load_kg as number | undefined,
      totalLoadKg: suggested.suggested_total_load_kg as number | undefined,
      grade: (suggested.suggested_grade as string | undefined) ?? (boulderTarget.target_grade as string | undefined),
      gradeLow: boulderTarget.target_grade_low as string | undefined,
      // B344: absent on the boulder-target path (that one really is Font) and
      // on older cached payloads — displayPrescribedGrade is a no-op then.
      gradeScale: suggested.grade_scale as string | undefined,
      repScheme: suggested.suggested_rep_scheme as string | undefined,
      surface: boulderTarget.surface_selected as string | undefined,
      attemptGuidance: boulderTarget.attempt_guidance as string | undefined,
      logProblems: boulderTarget.log_problems === true,
      restGuidance: boulderTarget.rest_guidance as string | undefined,
      loadSource: suggested.load_source as string | undefined,
      loadWarning: suggested.load_warning as string | undefined,
      loadNotes: anchoredLoadNotes(suggested),
      // A295: measured feedback — what the athlete may record on this exercise.
      measure: asMeasure(suggested.measure),
      // A298: the bodyweight ladder level the resolver prescribed (bw_ladder).
      ladder: asLadder((suggested.bw_ladder as Record<string, unknown> | undefined)?.ladder),
      ladderSource: prescription.source === "bw_ladder" ? "engine" : undefined,
      targetReps: typeof suggested.target_reps === "number" ? suggested.target_reps : undefined,
      painFlag: suggested.pain_flag === true,
      rightHand: rightHand ? { externalLoadKg: rightHand.suggested_external_load_kg as number | undefined } : undefined,
      leftHand: leftHand ? { externalLoadKg: leftHand.suggested_external_load_kg as number | undefined } : undefined,
    },
    videoUrl: (inst.video_url as string | undefined) ?? undefined,
    cues: (inst.cues as string[] | undefined) ?? undefined,
    sessionNote: rowNotes.sessionNote,  // A336
    hrTarget: (inst.hr_target as GuidedExercise["hrTarget"]) ?? undefined,  // A316
    cardioLog: cardioLogOrUndefined(inst),  // A332
    status: "pending",
    feedbackLabel: null,  // A295: nothing pre-selected
    testField: (inst.attributes as Record<string, unknown> | undefined)?.test_field as string | undefined,
    testUnit: (inst.attributes as Record<string, unknown> | undefined)?.test_unit as string | undefined,
    limitationWarning: inst.limitation_warning as GuidedExercise["limitationWarning"],
    limitationZone: inst.limitation_zone as string | undefined,
    limitationLoadModifier: inst.limitation_load_modifier as number | undefined,
    limitationPrehabFor: inst.limitation_prehab_for as string | undefined,
  };
}

/** Build a GuidedExercise from an instruction_only block */
function buildInstructionStep(block: Record<string, unknown>): GuidedExercise {
  const instructions = (block.instructions ?? {}) as Record<string, unknown>;
  const notes = (instructions.notes ?? []) as string[];
  const options = (instructions.options ?? []) as string[];
  const focus = (instructions.focus ?? []) as string[];
  const duration = instructions.duration_min_range as [number, number] | undefined;
  const blockId = (block.block_id as string) ?? "";
  const blockType = (block.type as string) ?? "";

  return {
    exerciseId: `instruction_${blockId}`,
    name: blockId.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
    category: blockType,
    blockUid: (block.block_uid as string) ?? blockId,
    loadModel: "",
    isInstructionOnly: true,
    instructionNotes: notes.length > 0 ? notes : undefined,
    instructionOptions: options.length > 0 ? options : undefined,
    instructionFocus: focus.length > 0 ? focus : undefined,
    instructionDuration: duration,
    prescription: {},
    suggested: {},
    status: "pending",
    feedbackLabel: null,  // A295: nothing pre-selected
  };
}

/**
 * B218 Bug 3 / B283: build GuidedSessionState from an inline, flat-exercise
 * session (saved custom sessions AND Body Part Picker generated sessions —
 * both run through the real guided player; the A211 minimal page is retired).
 * Delegates to the shared lib helper.
 */
function buildGuidedStateFromInline(
  session: SessionSlot,
  date: string,
): GuidedSessionState | null {
  return buildGuidedStateFromExercises(
    session.session_id,
    session.name || session.session_id,
    date,
    (session.exercises ?? []) as unknown as Array<Record<string, unknown>>,
  );
}

/** Build GuidedSessionState from a resolved session slot */
function buildGuidedState(
  session: SessionSlot,
  date: string,
): GuidedSessionState | null {
  const resolved = session.resolved as Record<string, unknown> | undefined;
  const resolvedSession = resolved?.resolved_session as Record<string, unknown> | undefined;
  const instances = (resolvedSession?.exercise_instances ?? []) as Array<Record<string, unknown>>;
  const blocks = (resolvedSession?.blocks ?? []) as Array<Record<string, unknown>>;
  if (instances.length === 0 && blocks.length === 0) return null;

  // A245 G-7 (F20): shared walk — this loop existed verbatim ~800 lines below
  // for the card layout, so the guided order and the displayed order could
  // drift apart with any edit to either copy.
  const exercises: GuidedExercise[] = walkResolvedBlocks(blocks, instances).map((item) =>
    item.kind === "instruction"
      ? buildInstructionStep(item.block)
      : buildGuidedExercise(item.instance),
  );

  if (exercises.length === 0) return null;

  let bodyweightKg: number | undefined;
  for (const inst of instances) {
    const sug = (inst.suggested ?? {}) as Record<string, unknown>;
    const basedOn = sug.based_on as Record<string, number> | undefined;
    if (basedOn?.bodyweight_kg) {
      bodyweightKg = basedOn.bodyweight_kg;
      break;
    }
    const total = sug.suggested_total_load_kg as number | undefined;
    const external = sug.suggested_external_load_kg as number | undefined;
    if (total != null && external != null) {
      bodyweightKg = total - external;
      break;
    }
  }

  const sessionMeta = resolved?.session as Record<string, unknown> | undefined;
  const sessionName = (sessionMeta?.session_name as string) ||
    session.session_id.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

  // A141: process cue from API response
  const processCue = session.process_cue ?? undefined;

  return {
    version: 1,
    date,
    sessionId: session.session_id,
    sessionName,
    startedAt: new Date().toISOString(),
    currentIndex: 0,
    exercises,
    isTestSession: session.tags?.test === true,
    bodyweightKg,
    processCue,
  };
}

/**
 * The player's state for a slot: a flat exercises[] list for is_custom slots
 * (saved custom, adhoc, Body Part Picker), the resolved session otherwise.
 * Null when the slot has nothing to play.
 */
export function buildGuidedStateForSlot(session: SessionSlot, date: string): GuidedSessionState | null {
  return session.is_custom
    ? buildGuidedStateFromInline(session, date)
    : buildGuidedState(session, date);
}

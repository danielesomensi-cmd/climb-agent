"use client";

import { useState } from "react";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { ChevronRight } from "lucide-react";
import type { ActualExercise } from "@/lib/types";
import { formatLoad, type LoadUnit } from "@/lib/load-units";
import { asCardioValues, formatCardio } from "@/lib/cardio-log";
import { formatTargetResult, sanitizeTargetResult, type TargetResult } from "@/lib/target-result";
import { ExerciseDetailSheet } from "@/components/training/exercise-detail-sheet";

// A286 — mappa colori condivisa (era duplicata e divergente in 3 file).
import { FEEDBACK_CHIP, FEEDBACK_DOT, FEEDBACK_LABEL } from "@/components/training/feedback-colors";

/** Visual treatment keys */
type PhaseStyle = { opacity: string; border: string };

const DIMMED: PhaseStyle   = { opacity: "opacity-50", border: "border-l-2 border-l-slate-500" };
const MEDIUM: PhaseStyle   = { opacity: "opacity-75", border: "border-l-2 border-l-teal-500" };
const VIVID: PhaseStyle    = { opacity: "",           border: "border-l-[3px] border-l-amber-500" };

/** Map block type (from resolver) to visual treatment.
 *  Block types from resolve_session.py: warmup_general, warmup_specific,
 *  activation, main_set, cooldown_prehab, secondary, accessory, prehab, cooldown, etc. */
function blockTypeToStyle(blockType: string): PhaseStyle {
  const t = blockType.toLowerCase();
  if (t.startsWith("warmup") || t === "activation") return DIMMED;
  if (t.startsWith("cooldown")) return DIMMED;
  if (t === "prehab" || t === "antagonist_prehab") return MEDIUM;
  if (t === "accessory" || t === "core" || t === "secondary") return MEDIUM;
  // main, main_set, primary, technique, test, etc.
  return VIVID;
}

interface ExerciseCardProps {
  exercise: {
    exercise_id: string;
    name: string;
    sets?: number;
    reps?: string;
    load_kg?: number;
    rest_s?: number;
    tempo?: string;
    notes?: string;
    suggested_external_load_kg?: number;
    suggested_total_load_kg?: number;
    load_source?: string;
    /** B380: what the kg counts (missing = total). */
    load_unit?: LoadUnit;
    category?: string;
    testField?: string;
  };
  feedbackLevel?: string;
  actual?: ActualExercise;
  /** Raw resolved exercise instance — opens detail sheet on tap when provided */
  rawExercise?: Record<string, unknown>;
  /** Module role from parent block (general_warmup, primary, secondary, cooldown) */
  moduleRole?: string;
  /**
   * A337: the target result stored for this row, as the caller found it in
   * `actual_exercises` (a per-hand split keeps it on the right hand; the same
   * exercise twice reads its own entry). `null` = the caller looked and there
   * is none; omitted = read it from `actual`.
   */
  targetResult?: TargetResult | null;
}

/** Format rest as mm:ss (e.g. 120 → "2:00", 90 → "1:30") */
function formatRestMMSS(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

/** Format load with sign: +26 kg or -5 kg. B380: a per-dumbbell / implement
 *  load is not "added" to anything — "34 kg per dumbbell", "12 kg". */
function formatSignedLoad(kg: number, unit?: LoadUnit): string {
  if (unit === "per_dumbbell" || unit === "implement") return formatLoad(kg, unit);
  return kg >= 0 ? `+${kg} kg` : `${kg} kg`;
}

export function ExerciseCard({ exercise, feedbackLevel, actual, rawExercise, moduleRole, targetResult }: ExerciseCardProps) {
  const [sheetOpen, setSheetOpen] = useState(false);

  // Phase coloring: resolve from block type (exercise instances don't carry role)
  const phaseStyle: PhaseStyle = moduleRole ? blockTypeToStyle(moduleRole) : VIVID;

  // Use actual feedback label if available, fall back to exercise_feedback dot
  const effectiveFeedback = actual?.feedback_label ?? feedbackLevel;

  // Build prescription: "4 × 8 @ 25kg — Rest 2:00"
  const mainParts: string[] = [];

  if (exercise.sets != null && exercise.reps != null) {
    mainParts.push(`${exercise.sets} \u00D7 ${exercise.reps}`);
  } else if (exercise.sets != null) {
    mainParts.push(`${exercise.sets} sets`);
  } else if (exercise.reps != null) {
    mainParts.push(exercise.reps);
  }

  if (exercise.load_kg != null) {
    mainParts.push(
      exercise.load_kg > 0 ? `@ ${formatLoad(exercise.load_kg, exercise.load_unit)}` : "@ bodyweight"
    );
  }

  let prescriptionLine = mainParts.join(" ");
  if (exercise.rest_s != null) {
    prescriptionLine += ` \u2014 Rest ${formatRestMMSS(exercise.rest_s)}`;
  }

  // A139: Load delta (only when actual data with load exists)
  const prescribedExternal = exercise.suggested_external_load_kg;
  const usedExternal = actual?.used_external_load_kg;
  const usedTotal = actual?.used_total_load_kg;
  const hasLoadDelta = actual && usedExternal != null && prescribedExternal != null;
  const loadDiff = hasLoadDelta ? usedExternal - prescribedExternal : 0;
  const loadDeltaColor = loadDiff > 0 ? "text-green-400" : loadDiff < 0 ? "text-orange-400" : "text-muted-foreground";

  // A332: treadmill settings logged for this row ("6% · 10.5 km/h · recovery 7 km/h")
  const cardioLine = formatCardio(asCardioValues(actual?.cardio));
  // A337: the result of the row's target ("Target 4/6")
  const targetLine = formatTargetResult(
    targetResult !== undefined ? targetResult : sanitizeTargetResult(actual?.target_result),
  );

  // A139: Test result detection
  const isTest = exercise.category === "test" || exercise.category === "test_measurement";
  const testField = exercise.testField;
  const testValue = testField && actual ? (actual[testField] as number | undefined) : undefined;
  // Fallback: for max hang tests, used_total_load_kg IS the result
  const testLoadResult = isTest && actual?.used_total_load_kg != null ? actual.used_total_load_kg : undefined;
  const testRepsResult = isTest && actual?.completed_reps != null ? actual.completed_reps : undefined;

  return (
    <>
    <Card
      className={`gap-0 py-0 ${phaseStyle.border} ${phaseStyle.opacity}${rawExercise ? " cursor-pointer active:bg-muted/50 transition-colors" : ""}`}
      onClick={rawExercise ? (e) => { e.stopPropagation(); setSheetOpen(true); } : undefined}
    >
      <CardHeader className="py-2.5">
        <div className="min-w-0">
          {/* Exercise name + feedback badge */}
          <div className="flex items-center gap-1.5">
            <CardTitle className="text-sm flex-1">{exercise.name}</CardTitle>
            {rawExercise && (
              <ChevronRight className="size-3.5 shrink-0 text-muted-foreground/50" />
            )}
            {effectiveFeedback && FEEDBACK_DOT[effectiveFeedback] ? (
              actual ? (
                <span
                  className={`inline-flex items-center rounded-full border px-1.5 py-0.5 text-[9px] font-medium leading-none ${FEEDBACK_CHIP[effectiveFeedback]}`}
                >
                  {FEEDBACK_LABEL[effectiveFeedback] ?? effectiveFeedback}
                </span>
              ) : (
                <span
                  className={`inline-block size-2 shrink-0 rounded-full ${FEEDBACK_DOT[effectiveFeedback]}`}
                  title={effectiveFeedback.replace(/_/g, " ")}
                />
              )
            ) : null}
          </div>

          {/* Prescription line */}
          {prescriptionLine && (
            <p className="text-xs text-muted-foreground mt-0.5">
              {prescriptionLine}
            </p>
          )}
          {exercise.tempo && (
            <p className="text-[11px] text-muted-foreground/70 mt-0.5">
              Tempo: {exercise.tempo}
            </p>
          )}

          {/* Suggested load (when no actual data) */}
          {!actual && exercise.suggested_external_load_kg != null && (
            <p className="text-[11px] text-muted-foreground/70 mt-0.5">
              Load: {formatLoad(exercise.suggested_external_load_kg, exercise.load_unit, { signed: true })}
              {exercise.suggested_total_load_kg != null && (
                <span> (total: {exercise.suggested_total_load_kg} kg)</span>
              )}
              {exercise.load_source === "estimated" && (
                <span className="ml-1 opacity-60">(est.)</span>
              )}
            </p>
          )}

          {/* A139: Load delta — prescribed vs used */}
          {hasLoadDelta && (
            <p className="text-[11px] mt-0.5">
              <span className="text-muted-foreground/70">
                Prescribed: {formatSignedLoad(prescribedExternal, exercise.load_unit)}
              </span>
              <span className="text-muted-foreground/50 mx-1">{"\u2192"}</span>
              <span className={loadDeltaColor}>
                Used: {formatSignedLoad(usedExternal, exercise.load_unit)}
              </span>
              {usedTotal != null && (
                <span className="text-muted-foreground/50 ml-1">
                  ({usedTotal} kg tot)
                </span>
              )}
            </p>
          )}

          {/* A139: Used load without prescribed (no delta, just show what was used) */}
          {actual && usedExternal != null && prescribedExternal == null && (
            <p className="text-[11px] text-muted-foreground/70 mt-0.5">
              Used: {formatSignedLoad(usedExternal, exercise.load_unit)}
              {usedTotal != null && <span> ({usedTotal} kg tot)</span>}
            </p>
          )}

          {/* A139: Used grade (climbing exercises) */}
          {actual?.used_grade && (
            <p className="text-[11px] text-muted-foreground/70 mt-0.5">
              Grade: {actual.used_grade}
            </p>
          )}

          {/* A332: treadmill settings the session was run at */}
          {cardioLine && (
            <p className="text-[11px] text-muted-foreground/70 mt-0.5" data-testid="cardio-actual">
              Treadmill: {cardioLine}
            </p>
          )}

          {/* A337: the result of the row's target */}
          {targetLine && (
            <p className="text-[11px] text-muted-foreground/70 mt-0.5 tabular-nums" data-testid="target-result-actual">
              {targetLine}
            </p>
          )}

          {/* A139: Test results — prominent display */}
          {testValue != null && (
            <p className="text-[11px] font-medium text-amber-400 mt-0.5">
              {"⭐"} Result: {testValue}
              {exercise.testField?.includes("seconds") ? "s" : ""}
            </p>
          )}
          {testLoadResult != null && !testValue && (
            <p className="text-[11px] font-medium text-amber-400 mt-0.5">
              {"⭐"} Max: {testLoadResult} kg total
            </p>
          )}
          {testRepsResult != null && !testValue && (
            <p className="text-[11px] font-medium text-amber-400 mt-0.5">
              {"⭐"} Reps: {testRepsResult}
            </p>
          )}

          {/* Completed sets delta */}
          {actual?.completed_sets != null && exercise.sets != null && !isTest && (
            <p className={`text-[11px] mt-0.5 ${actual.completed_sets >= exercise.sets ? "text-green-400" : "text-orange-400"}`}>
              Sets: {actual.completed_sets}/{exercise.sets}
              {actual.completed_sets >= exercise.sets ? " \u2713" : ""}
            </p>
          )}

          {/* Prescription notes */}
          {exercise.notes && (
            <p className="text-[11px] text-muted-foreground/70 mt-0.5">
              {exercise.notes}
            </p>
          )}

          {/* A139: User notes from feedback */}
          {actual?.notes && (
            <p className="text-[11px] italic text-muted-foreground mt-1">
              {actual.notes}
            </p>
          )}
        </div>
      </CardHeader>
    </Card>
    {rawExercise && (
      <ExerciseDetailSheet
        open={sheetOpen}
        onOpenChange={setSheetOpen}
        exercise={rawExercise}
      />
    )}
    </>
  );
}

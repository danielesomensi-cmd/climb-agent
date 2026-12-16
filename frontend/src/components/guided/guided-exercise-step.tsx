"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import Image from "next/image";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AlertTriangle, ChevronDown, Heart, History, SkipForward, Lightbulb, Film, Info, Timer, Play, Square, MessageSquare } from "lucide-react";
import type { GuidedExercise, HangMargin, LimitProblem, LimitProblemDraft } from "@/lib/types";
import { ExerciseTimer } from "@/components/guided/exercise-timer";
import { FeedbackPills } from "@/components/guided/feedback-pills";
import { GuidedActionBar } from "@/components/guided/guided-action-bar";
import { guidedNextLabel } from "@/lib/guided-next-label";
import { MeasureInput } from "@/components/training/measured-feedback-inputs";
import { LadderBadge } from "@/components/training/ladder-badge";
import { OVERHOLD_CAP_S, type MeasureValues } from "@/lib/measured-feedback";
import { tapFeedback } from "@/lib/haptics";
import { hrTargetLines } from "@/lib/hr-zones";
import { CardioLogInputs } from "@/components/training/cardio-log-inputs";
import {
  cardioInputsFrom,
  cardioLastLabel,
  parseCardioInputs,
  type CardioInputs,
  type CardioLast,
  type CardioValues,
} from "@/lib/cardio-log";
import { displayPrescribedGrade } from "@/lib/gradeUtils";
import { formatLoad, loadInputLabel } from "@/lib/load-units";
import { LimitProblemLogger } from "@/components/training/limit-problem-logger";
import { limitFeedbackFields, limitTargetFor } from "@/lib/limit-problems";
import { exerciseImagePanels } from "@/lib/exercise-images";
import { exerciseCategoryLabel } from "@/lib/enum-labels";
import { SessionNote } from "@/components/guided/session-note";
import { TargetResultInput } from "@/components/training/target-result-input";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { loadJump, type LoadJump } from "@/lib/load-jump";
import { defaultTargetOf, rowAsksTargetResult, targetResultDraft, type TargetResultDraft } from "@/lib/target-result";

interface GuidedExerciseStepProps {
  exercise: GuidedExercise;
  isTestSession?: boolean;
  bodyweightKg?: number;
  /** A316: athlete HRmax (bpm) — cardio rows show their band in bpm; null = in %. */
  hrMax?: number | null;
  /** A332: the treadmill settings logged last time on this exercise (null = never / not loaded). */
  cardioLast?: CardioLast | null;
  /** A295: `feedbackLabel` null = not rated; `measures` the optional last-set reps / hang margin / timed hold (A332: and the treadmill settings, `measures.cardio`). A296: `problems` the limit problem log. */
  onDone: (feedbackLabel: string | null, usedLoad?: number, usedGrade?: string, usedTotalLoad?: number, testMeasurement?: number, perHand?: { right?: number; left?: number; right_reps?: number; left_reps?: number }, measures?: MeasureValues, problems?: LimitProblem[], surface?: string) => void;
  onSkip: () => void;
  onSetChange?: (completedSets: number) => void;
  onNotesChange?: (notes: string) => void;
  /**
   * A332: the treadmill settings as they are typed (undefined = fields emptied).
   * Kept on the row like the notes, so they are not lost when the row is closed
   * without Done (all sets counted, then Skip or "Finish session early").
   */
  onCardioChange?: (cardio: CardioValues | undefined) => void;
  /**
   * A337: the target result («Sent 4 of 6») as it is set. Kept on the row like
   * the notes, so it is there however the row is closed — and when the row is
   * opened again from the summary (pencil), it starts from it.
   */
  onTargetResultChange?: (targetResult: TargetResultDraft) => void;
  /** A307: name of the exercise after this one, for "Next · …" during rest. */
  nextExerciseName?: string;
  /**
   * B411: where Done / Skip lead — the next exercise still pending, null when
   * the summary comes next. Shown above the pinned buttons.
   */
  upNext?: string | null;
}


function formatRest(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m > 0 ? (s > 0 ? `${m}:${String(s).padStart(2, "0")}` : `${m}:00`) : `${s}s`;
}

/**
 * The exercise timer is shown for timed work, for several sets with rest
 * between them and (B405) for reps with timed rest between them — one set of
 * `three_attempt_comp` is 7 attempts 3 min apart and had no timer at all.
 */
export function hasExerciseTimer(p: GuidedExercise["prescription"]): boolean {
  return (
    (p.workSeconds ?? 0) > 0 ||
    ((p.sets ?? 1) > 1 && (p.restSeconds ?? 0) > 0) ||
    (typeof p.reps === "number" && p.reps > 1 && (p.restBetweenRepsSeconds ?? 0) > 0)
  );
}

export function formatPrescription(ex: GuidedExercise): string[] {
  const lines: string[] = [];
  const p = ex.prescription;

  // Main scheme
  if (p.sets && p.reps && p.workSeconds) {
    // Timed reps: "3 × 3 × 30s"
    const work = p.workSeconds >= 60 ? `${Math.round(p.workSeconds / 60)} min` : `${p.workSeconds}s`;
    lines.push(`${p.sets} \u00d7 ${p.reps} \u00d7 ${work}`);
  } else if (p.sets && p.reps) {
    lines.push(`${p.sets} \u00d7 ${p.reps}`);
  } else if (p.sets && p.workSeconds) {
    if (p.workSeconds >= 60) {
      lines.push(`${p.sets} \u00d7 ${Math.round(p.workSeconds / 60)} min`);
    } else {
      lines.push(`${p.sets} \u00d7 ${p.workSeconds}s`);
    }
  } else if (p.workSeconds) {
    if (p.workSeconds >= 60) {
      lines.push(`${Math.round(p.workSeconds / 60)} min`);
    } else {
      lines.push(`${p.workSeconds}s`);
    }
  } else if (p.sets && !p.reps && !p.workSeconds) {
    lines.push(`${p.sets} × max`);
  }

  // B351: side-alternating exercises run every set on both sides — say so
  // before the timer starts, not only on the RIGHT/LEFT badge.
  if (ex.altSides && lines.length > 0) {
    lines[0] = `${lines[0]} per side`;
  }

  // Rest info
  if (p.restBetweenRepsSeconds) {
    lines.push(`Rest between reps: ${formatRest(p.restBetweenRepsSeconds)}`);
  }
  if (p.restSeconds) {
    const label = p.restBetweenRepsSeconds ? "Set rest" : "Rest";
    lines.push(`${label}: ${formatRest(p.restSeconds)}`);
  }

  if (p.loadKg) {
    lines.push(`Load: ${formatLoad(p.loadKg, ex.loadUnit)}`);
  }

  if (p.tempo) {
    lines.push(`Tempo: ${p.tempo}`);
  }

  return lines;
}

export function GuidedExerciseStep({
  exercise,
  isTestSession,
  bodyweightKg,
  hrMax = null,
  cardioLast = null,
  onDone,
  onSkip,
  onSetChange,
  onNotesChange,
  onCardioChange,
  onTargetResultChange,
  nextExerciseName,
  upNext,
}: GuidedExerciseStepProps) {
  // A295: nothing pre-selected — an untouched exercise is "not rated".
  const [feedback, setFeedback] = useState<string | null>(exercise.feedbackLabel ?? null);
  const [lastSetReps, setLastSetReps] = useState<number | undefined>(exercise.lastSetReps);
  const [hangMargin, setHangMargin] = useState<HangMargin | undefined>(exercise.hangMargin);
  const [hangHeldS, setHangHeldS] = useState<number | undefined>(exercise.hangHeldS);
  const [overhold, setOverhold] = useState(false);
  // B408 — the timer's set of rep-based work still waiting for «Done set».
  // A ref, not state: only Done reads it, and the timer re-renders every tick.
  const openSetRef = useRef<number | null>(null);
  const handleOpenSetChange = useCallback((openSet: number | null) => {
    openSetRef.current = openSet;
  }, []);
  const measure = exercise.suggested.measure;
  // A332: treadmill settings. Only what the athlete typed lives in state
  // (null = untouched): the pre-fill — what was logged on this row already,
  // else last time's settings — is derived at render, so it shows up whenever
  // the "last time" read lands and never overwrites a field being typed.
  const cardioFields = exercise.cardioLog ?? [];
  const [cardioTyped, setCardioTyped] = useState<CardioInputs | null>(null);
  const cardioInputs = cardioTyped ?? cardioInputsFrom(cardioFields, exercise.cardio ?? cardioLast);
  const measures: MeasureValues = {
    lastSetReps,
    hangMargin,
    hangHeldS,
    cardio: parseCardioInputs(cardioFields, cardioInputs),
  };
  // A337: the result of the row's target. Only what was touched lives in
  // state; untouched it is what the row already holds (back from the summary)
  // or just the prescription's count as «of», with «Sent» empty.
  const [targetTyped, setTargetTyped] = useState<TargetResultDraft | null>(null);
  const targetValue =
    targetTyped ?? exercise.targetResult ?? targetResultDraft(undefined, defaultTargetOf(exercise.prescription));
  const [loadInput, setLoadInput] = useState("");
  // B425: a load far above the suggestion is confirmed before Done closes the
  // exercise (the Done it held runs on «Yes»).
  const [jumpConfirm, setJumpConfirm] = useState<LoadJump | null>(null);
  const pendingDoneRef = useRef<(() => void) | null>(null);
  const [loadInputRight, setLoadInputRight] = useState("");
  const [loadInputLeft, setLoadInputLeft] = useState("");
  const [gradeInput, setGradeInput] = useState("");
  // A296: limit family — problem-by-problem log instead of the free grade field.
  const [problems, setProblems] = useState<LimitProblemDraft[]>(exercise.problems ?? []);
  // A299: custom/adhoc limit rows have no gym — the athlete says which wall
  // he is on (same choice as the custom player), and the target follows it.
  const [surface, setSurface] = useState<string | undefined>(
    exercise.chosenSurface ?? exercise.suggested.surface,
  );
  const [measurementInput, setMeasurementInput] = useState("");
  const [setsInput, setSetsInput] = useState("");
  const [repsInputRight, setRepsInputRight] = useState("");
  const [repsInputLeft, setRepsInputLeft] = useState("");
  const [notesInput, setNotesInput] = useState(exercise.notes ?? "");
  const [notesExpanded, setNotesExpanded] = useState(false);
  // A307: "How to" opens on arrival, before the first set; collapsed when
  // coming back to an exercise already under way. The athlete can toggle it.
  const [howToOpen, setHowToOpen] = useState(!(exercise.completedSets && exercise.completedSets > 0));

  // B156: countup stopwatch for timed test_measurement exercises (e.g. L-sit hold)
  const [stopwatchRunning, setStopwatchRunning] = useState(false);
  const [stopwatchElapsed, setStopwatchElapsed] = useState(0);
  const stopwatchStartRef = useRef<number>(0);
  const stopwatchIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const STOPWATCH_CAP = 300; // 5 minutes max

  const startStopwatch = useCallback(() => {
    stopwatchStartRef.current = Date.now();
    setStopwatchElapsed(0);
    setStopwatchRunning(true);
  }, []);

  const stopStopwatch = useCallback(() => {
    setStopwatchRunning(false);
    if (stopwatchIntervalRef.current) {
      clearInterval(stopwatchIntervalRef.current);
      stopwatchIntervalRef.current = null;
    }
    const elapsed = Math.floor((Date.now() - stopwatchStartRef.current) / 1000);
    const capped = Math.min(elapsed, STOPWATCH_CAP);
    setStopwatchElapsed(capped);
    setMeasurementInput(String(capped));
  }, []);

  // Wall-clock tick for stopwatch (iOS Safari safe)
  useEffect(() => {
    if (!stopwatchRunning) return;
    stopwatchIntervalRef.current = setInterval(() => {
      const elapsed = Math.floor((Date.now() - stopwatchStartRef.current) / 1000);
      if (elapsed >= STOPWATCH_CAP) {
        stopStopwatch();
        return;
      }
      setStopwatchElapsed(elapsed);
    }, 250);
    return () => {
      if (stopwatchIntervalRef.current) clearInterval(stopwatchIntervalRef.current);
    };
  }, [stopwatchRunning, stopStopwatch]);

  // Recover from iOS background suspension
  useEffect(() => {
    function onVisible() {
      if (document.visibilityState !== "visible" || !stopwatchRunning) return;
      const elapsed = Math.floor((Date.now() - stopwatchStartRef.current) / 1000);
      if (elapsed >= STOPWATCH_CAP) {
        stopStopwatch();
      } else {
        setStopwatchElapsed(elapsed);
      }
    }
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [stopwatchRunning, stopStopwatch]);

  // Test measurement exercises: just a number input, no feedback
  const isTestMeasurement = exercise.category === "test_measurement" && !!exercise.testField;
  const isUnilateral = exercise.unilateral === true;

  // C-LOADMODEL-MISTAG: per-hand LOAD logging (independent L/R max, e.g. finger
  // loading-pin) is signalled by per-hand suggested loads — NOT by raw
  // unilaterality. Unilateral LEG accessories (bulgarian/cossack/split squat)
  // are external_load but load a single dumbbell → single field + single
  // progression, so they must NOT render the L/R hand inputs. Mirrors the
  // backend is_loading_pin gate (which routes only loading-pin work per-hand).
  const isPerHandLoad = isUnilateral && (
    exercise.suggested.rightHand?.externalLoadKg != null ||
    exercise.suggested.leftHand?.externalLoadKg != null
  );

  // B128: unilateral test measurement (e.g. lp_duration_test — seconds per hand)
  const isUnilateralTestMeasurement = isTestSession && isUnilateral && !!exercise.testField && !!exercise.testUnit;

  // B133: Repeater test (HB bilateral) — reps to failure
  const isRepeaterTest = isTestSession && (
    exercise.exerciseId === "repeater_hang_7_3" ||
    exercise.exerciseId === "test_repeater_7_3_to_failure"
  );

  // B133: LP repeater test (unilateral) — reps per hand to failure
  const isLpRepeaterTest = isTestSession && exercise.exerciseId === "lp_repeater_test";

  // B120: unilateral test exercises (LP max test) — dual R/L test result input
  const isUnilateralTest = !isTestMeasurement && !isRepeaterTest && !isLpRepeaterTest && !isUnilateralTestMeasurement && isTestSession && isUnilateral;

  // Test session total_load exercises get two mandatory fields
  const isTestLoadExercise = !isTestMeasurement && !isRepeaterTest && !isLpRepeaterTest && !isUnilateralTest && isTestSession && exercise.loadModel === "total_load";

  // Determine which kind of editable field to show.
  //
  // B298: a kg-loadable exercise (external_load / total_load) ALWAYS gets the
  // field, even with no suggested load — a loadable exercise the user has never
  // logged has no suggestion yet, and gating on one hid the field entirely
  // (adhoc Back Squat rendered with no way to log a weight at all). The field
  // just starts empty in that case. Loadability comes from load_model, never
  // from a non-zero resolved value.
  const isKgLoadable =
    exercise.loadModel === "external_load" || exercise.loadModel === "total_load";
  const hasLoadField =
    !isTestLoadExercise &&
    !isTestMeasurement &&
    (isKgLoadable ||
      // A228: catalog opt-in (e.g. Pallof Press) — record-only optional weight,
      // no suggested load and no engine consumption (D249).
      !!exercise.allowLoadLogging);
  const hasGradeField = !isTestMeasurement && exercise.suggested.grade != null;
  const hasProblemLog = hasGradeField && exercise.suggested.logProblems === true;
  // A299: the target of the surface picked (without a per-surface map this is
  // exactly suggested.grade / gradeLow / surface — planned sessions unchanged).
  const limit = limitTargetFor(
    {
      target_grade: exercise.suggested.grade,
      target_grade_low: exercise.suggested.gradeLow,
      surface_selected: exercise.suggested.surface,
      surface_targets: exercise.suggested.surfaceTargets,
    },
    surface,
  );
  const shownGrade = hasProblemLog ? limit.target ?? exercise.suggested.grade : exercise.suggested.grade;
  const shownGradeLow = hasProblemLog ? limit.targetLow : exercise.suggested.gradeLow;
  const shownSurface = hasProblemLog ? limit.surface : exercise.suggested.surface;

  // Pre-populate from suggested values or previous user input.
  //
  // B288: this effect depends on the whole `exercise` object, so it re-ran on
  // EVERY update to the current exercise — changing sets or typing a note
  // rewrote the load field back to the suggested value, wiping what the user
  // had just typed (report: "metto 5 e poco dopo mi ripropone i 2kg"). The
  // pre-fill is a cold start, not a sync: run it once per exercise and never
  // clobber user input afterwards.
  const prefilledForRef = useRef<string | null>(null);
  useEffect(() => {
    if (prefilledForRef.current === exercise.exerciseId) return;
    prefilledForRef.current = exercise.exerciseId;
    /* eslint-disable react-hooks/set-state-in-effect --
       B355 — pre-fill una tantum all'arrivo su un nuovo esercizio: è la
       sincronizzazione prop→stato descritta sopra (B288), volutamente NON
       derivata in render perché da lì in poi i campi appartengono all'utente
       e ricalcolarli li sovrascriverebbe mentre digita. */
    if (exercise.usedLoadKg != null) {
      setLoadInput(String(exercise.usedLoadKg));
    } else if (exercise.suggested.externalLoadKg != null) {
      setLoadInput(String(exercise.suggested.externalLoadKg));
    }
    // Per-hand loads (unilateral LP exercises)
    if (exercise.usedLoadKgRight != null) {
      setLoadInputRight(String(exercise.usedLoadKgRight));
    } else if (exercise.suggested.rightHand?.externalLoadKg != null) {
      setLoadInputRight(String(exercise.suggested.rightHand.externalLoadKg));
    }
    if (exercise.usedLoadKgLeft != null) {
      setLoadInputLeft(String(exercise.usedLoadKgLeft));
    } else if (exercise.suggested.leftHand?.externalLoadKg != null) {
      setLoadInputLeft(String(exercise.suggested.leftHand.externalLoadKg));
    }
    if (exercise.usedGrade != null) {
      setGradeInput(exercise.usedGrade);
    } else if (exercise.suggested.grade) {
      // B344: prefill in the same scale the target is shown in. Safe to send
      // back lowercase — the engine's normalize_font_grade uppercases first.
      setGradeInput(displayPrescribedGrade(exercise.suggested.grade, exercise.suggested.gradeScale));
    }
    if (exercise.testMeasurement != null) {
      setMeasurementInput(String(exercise.testMeasurement));
    }
    if (exercise.completedSets != null) {
      setSetsInput(String(exercise.completedSets));
    }
    setNotesInput(exercise.notes ?? "");
    setNotesExpanded(!!(exercise.notes));
    setFeedback(exercise.feedbackLabel ?? null);
    setLastSetReps(exercise.lastSetReps);
    setHangMargin(exercise.hangMargin);
    setHangHeldS(exercise.hangHeldS);
    setProblems(exercise.problems ?? []);
    setSurface(exercise.chosenSurface ?? exercise.suggested.surface);
    setCardioTyped(null);
    setTargetTyped(null);
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [exercise]);

  const prescriptionLines = formatPrescription(exercise);
  // A307: hero row = the main scheme + the load/target beside it; rest and
  // tempo collapse into one muted line underneath.
  const heroTarget: string | null = (() => {
    if (isTestMeasurement) return null;
    const left = exercise.suggested.leftHand?.externalLoadKg;
    const right = exercise.suggested.rightHand?.externalLoadKg;
    if ((isPerHandLoad || isUnilateralTestMeasurement) && (left != null || right != null)) {
      return `L +${left ?? 0} · R +${right ?? 0} kg`;
    }
    if (isUnilateralTestMeasurement) return null;
    if (exercise.suggested.externalLoadKg != null) {
      return formatLoad(exercise.suggested.externalLoadKg, exercise.loadUnit, { signed: true });
    }
    if (exercise.prescription.loadKg) return formatLoad(exercise.prescription.loadKg, exercise.loadUnit);
    if (shownGrade) {
      return shownGradeLow && shownGradeLow !== shownGrade
        ? `${displayPrescribedGrade(shownGradeLow, exercise.suggested.gradeScale)} – ${displayPrescribedGrade(shownGrade, exercise.suggested.gradeScale)}`
        : displayPrescribedGrade(shownGrade, exercise.suggested.gradeScale);
    }
    return null;
  })();
  const heroLine = prescriptionLines[0] ?? null;
  const hrLines = hrTargetLines(exercise.hrTarget, hrMax);
  // A332: what the treadmill was set to last time, next to the heart-rate band.
  const cardioLastLine = cardioFields.length > 0 ? cardioLastLabel(cardioLast) : null;
  // The "Load: X kg" line is dropped only when the hero already shows that load.
  const heroShowsPrescribedLoad =
    heroTarget != null && !!exercise.prescription.loadKg &&
    heroTarget === formatLoad(exercise.prescription.loadKg, exercise.loadUnit);
  const detailLines = prescriptionLines
    .slice(1)
    .filter((line) => !(heroShowsPrescribedLoad && line.startsWith("Load: ")));
  const showTimer = !isTestMeasurement && !isUnilateralTestMeasurement && hasExerciseTimer(exercise.prescription);
  const cueCount = exercise.cues?.length ?? 0;
  const images = exerciseImagePanels(exercise.exerciseId);
  const hasHowTo = cueCount > 0 || !!exercise.prescription.notes || !!exercise.videoUrl || images.length > 0;
  const isAlreadyDone = exercise.status === "done";
  const isAlreadySkipped = exercise.status === "skipped";

  // Instruction-only block (warmup, mobility) — simplified UI
  if (exercise.isInstructionOnly) {
    return (
      <Card className="gap-0 py-0 border-primary/30">
        <CardHeader className="py-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Info className="size-4 text-primary shrink-0" />
              <CardTitle className="text-base">{exercise.name}</CardTitle>
            </div>
            {isAlreadyDone && (
              <Badge className="bg-success text-black text-[10px]">Done</Badge>
            )}
          </div>
          {exercise.category && (
            <p className="text-xs text-muted-foreground mt-0.5">
              {exerciseCategoryLabel(exercise.category)}
            </p>
          )}
        </CardHeader>
        <CardContent className="pb-4 space-y-3">
          {exercise.instructionDuration && (
            <div className="flex items-center gap-1.5 text-sm">
              <Timer className="size-3.5 text-muted-foreground" />
              <span>{exercise.instructionDuration[0]}–{exercise.instructionDuration[1]} min</span>
            </div>
          )}
          {exercise.instructionNotes && exercise.instructionNotes.length > 0 && (
            <div className="space-y-1">
              {exercise.instructionNotes.map((note, i) => (
                <p key={i} className="text-sm text-muted-foreground">{note}</p>
              ))}
            </div>
          )}
          {exercise.instructionOptions && exercise.instructionOptions.length > 0 && (
            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground">Options:</p>
              <div className="flex flex-wrap gap-1.5">
                {exercise.instructionOptions.map((opt) => (
                  <Badge key={opt} variant="outline" className="text-[10px]">
                    {opt.replace(/_/g, " ")}
                  </Badge>
                ))}
              </div>
            </div>
          )}
          {exercise.instructionFocus && exercise.instructionFocus.length > 0 && (
            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground">Focus:</p>
              <div className="flex flex-wrap gap-1.5">
                {exercise.instructionFocus.map((f) => (
                  <Badge key={f} variant="outline" className="text-[10px]">
                    {f.replace(/_/g, " ")}
                  </Badge>
                ))}
              </div>
            </div>
          )}
        </CardContent>
        {/* B411: pinned to the bottom of the screen, like every other step */}
        <GuidedActionBar onDone={() => onDone(null)} doneLabel="Done" upNext={upNext} />
      </Card>
    );
  }

  function handleDone() {
    if (isTestMeasurement) {
      const val = measurementInput ? parseFloat(measurementInput) : undefined;
      onDone(null, undefined, undefined, undefined, val);
      return;
    }
    // B128: unilateral test measurement (e.g. lp_duration_test — seconds per hand)
    if (isUnilateralTestMeasurement) {
      const right = loadInputRight ? parseFloat(loadInputRight) : undefined;
      const left = loadInputLeft ? parseFloat(loadInputLeft) : undefined;
      onDone(null, undefined, undefined, undefined, undefined, { right, left });
      return;
    }
    if (isRepeaterTest) {
      // B133-fix: ensure completedSets (= reps to failure) is set before Done
      const repsVal = setsInput ? parseInt(setsInput, 10) : undefined;
      if (repsVal != null && !isNaN(repsVal) && onSetChange) {
        onSetChange(repsVal);
      }
      const usedExternal = loadInput ? parseFloat(loadInput) : undefined;
      const usedTotal = usedExternal != null && bodyweightKg != null
        ? bodyweightKg + usedExternal
        : undefined;
      onDone(feedback, usedExternal, undefined, usedTotal);
      return;
    }
    // B408 — Done tapped on the work of a rep-based set: the athlete did the
    // set and closed the exercise without «Done set», so the set counts. It
    // goes before onDone, like the repeater above: the page applies both
    // updates in order, and Undo of this Done takes the set back with it.
    // Never lowers a count already there (a timer reset back to set 1).
    const openSet = openSetRef.current;
    if (openSet != null && onSetChange && openSet > (exercise.completedSets ?? 0)) {
      onSetChange(openSet);
    }
    // B133: LP repeater test — reps per hand + load per hand
    if (isLpRepeaterTest) {
      const right = loadInputRight ? parseFloat(loadInputRight) : undefined;
      const left = loadInputLeft ? parseFloat(loadInputLeft) : undefined;
      onDone(feedback, undefined, undefined, undefined, undefined, {
        right, left,
        right_reps: repsInputRight ? parseInt(repsInputRight, 10) : undefined,
        left_reps: repsInputLeft ? parseInt(repsInputLeft, 10) : undefined,
      });
      return;
    }
    // B120: unilateral test (LP max test) — pass per-hand loads
    if (isUnilateralTest) {
      const right = loadInputRight ? parseFloat(loadInputRight) : undefined;
      const left = loadInputLeft ? parseFloat(loadInputLeft) : undefined;
      onDone(feedback, undefined, undefined, undefined, undefined, { right, left });
      return;
    }
    if (isTestLoadExercise) {
      const usedExternal = loadInput ? parseFloat(loadInput) : undefined;
      const usedTotal = usedExternal != null && bodyweightKg != null
        ? bodyweightKg + usedExternal
        : undefined;
      onDone(feedback, usedExternal, undefined, usedTotal);
      return;
    }
    // Loading-pin (finger, independent L/R): pass per-hand loads. Unilateral
    // leg accessories fall through to the single-load path below (C-LOADMODEL-MISTAG).
    if (isPerHandLoad) {
      const right = loadInputRight ? parseFloat(loadInputRight) : undefined;
      const left = loadInputLeft ? parseFloat(loadInputLeft) : undefined;
      onDone(feedback, undefined, undefined, undefined, undefined, { right, left }, measures);
      return;
    }
    const usedLoad = hasLoadField && loadInput ? parseFloat(loadInput) : undefined;
    if (hasProblemLog) {
      // A296: with problems the server reads them (used_grade = hardest send);
      // without, the pre-filled target travels as before.
      // A299: on another wall than the server's guess, the unrated fallback
      // is THAT wall's target, not the pre-filled one.
      const fallback = limit.surface !== exercise.suggested.surface ? limit.target : gradeInput;
      const fields = limitFeedbackFields(problems, fallback || undefined);
      onDone(feedback, usedLoad, fields.used_grade, undefined, undefined, undefined, measures, fields.problems, limit.surface);
      return;
    }
    const usedGrade = hasGradeField && gradeInput ? gradeInput : undefined;
    const finish = () => onDone(feedback, usedLoad, usedGrade, undefined, undefined, undefined, measures);
    // B425: 70 kg typed on a dumbbell exercise suggested at 34 — asked first.
    const jump = isKgLoadable ? loadJump(usedLoad, exercise.suggested.externalLoadKg) : null;
    if (jump) {
      pendingDoneRef.current = finish;
      setJumpConfirm(jump);
      return;
    }
    finish();
  }

  function confirmJump() {
    const finish = pendingDoneRef.current;
    pendingDoneRef.current = null;
    setJumpConfirm(null);
    finish?.();
  }

  return (
    <Card className="gap-0 py-0">
      <CardHeader className="py-4">
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="text-base">{exercise.name || exercise.exerciseId.replace(/_/g, " ")}</CardTitle>
          {isAlreadyDone && (
            <Badge className="bg-success text-black text-[10px]">Done</Badge>
          )}
          {isAlreadySkipped && (
            <Badge variant="outline" className="text-muted-foreground text-[10px]">
              <SkipForward className="size-3" />
              Skipped
            </Badge>
          )}
        </div>
        {exercise.category && (
          <p className="text-xs text-muted-foreground mt-0.5">
            {exerciseCategoryLabel(exercise.category)}
          </p>
        )}
      </CardHeader>

      <CardContent className="pb-4 space-y-4">
        {/* Limitation warning banner (B38) */}
        {exercise.limitationWarning && (
          <div className={`flex items-start gap-2 rounded-md px-3 py-2 text-xs ${
            exercise.limitationWarning === "severe"
              ? "bg-red-500/15 text-red-400 border border-red-500/30"
              : exercise.limitationWarning === "active"
                ? "bg-orange-500/15 text-orange-400 border border-orange-500/30"
                : "bg-yellow-500/15 text-yellow-400 border border-yellow-500/30"
          }`}>
            <AlertTriangle className="size-3.5 shrink-0 mt-0.5" />
            <span>
              {exercise.limitationWarning === "severe" && (
                <>Caution: {exercise.limitationZone} injury — exercise replaced with prehab</>
              )}
              {exercise.limitationWarning === "active" && (
                <>Caution: {exercise.limitationZone} limitation — {exercise.limitationLoadModifier ? "load reduced by 20%" : "modified variant selected"}</>
              )}
              {exercise.limitationWarning === "monitor" && (
                <>Note: mild {exercise.limitationZone} sensitivity — proceed with awareness</>
              )}
            </span>
          </div>
        )}
        {exercise.limitationPrehabFor && !exercise.limitationWarning && (
          <div className="flex items-start gap-2 rounded-md px-3 py-2 text-xs bg-blue-500/15 text-blue-400 border border-blue-500/30">
            <Info className="size-3.5 shrink-0 mt-0.5" />
            <span>Auto-added prehab for {exercise.limitationPrehabFor} limitation</span>
          </div>
        )}

        {/* A295: pain block active on this zone — safety, above the hero */}
        {!isTestMeasurement && !isUnilateralTestMeasurement && exercise.suggested.painFlag && (
          <div className="flex items-start gap-2 rounded-md px-3 py-2 text-xs bg-orange-500/15 text-orange-400 border border-orange-500/30">
            <AlertTriangle className="size-3.5 shrink-0 mt-0.5" />
            <span>Pain reported recently — loads on this zone are reduced. Keep it sub-max.</span>
          </div>
        )}

        {/* A307: prescription + load/target are the hero of the card */}
        {(heroLine || heroTarget) && (
          <div className="space-y-1">
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              {heroLine && <p className="text-2xl font-semibold tabular-nums">{heroLine}</p>}
              {heroTarget && (
                <p className="text-xl font-semibold text-primary tabular-nums">{heroTarget}</p>
              )}
            </div>
            {detailLines.length > 0 && (
              <p className="text-sm text-muted-foreground">{detailLines.join(" · ")}</p>
            )}
          </div>
        )}

        {/* A336 (D289-4): this session's note / target, outside "How to" */}
        {exercise.sessionNote && (
          <SessionNote note={exercise.sessionNote} category={exercise.category} />
        )}
        {/* A337: its result, right under it — tap + after each send, or at the end.
            B423: only under a «Target» box, never under a «Note». */}
        {rowAsksTargetResult(exercise.sessionNote, exercise.category) && (
          <TargetResultInput
            id={exercise.exerciseId}
            value={targetValue}
            onChange={(next) => {
              setTargetTyped(next);
              onTargetResultChange?.(next);
            }}
            category={exercise.category}
          />
        )}

        {/* A316: heart-rate band of cardio rows, in bpm when HRmax is set */}
        {hrLines.length > 0 && (
          <div className="flex items-center gap-2 text-sm font-medium tabular-nums" data-testid="hr-target">
            <Heart className="size-4 shrink-0 text-destructive" aria-hidden />
            <span>{hrLines.join(" · ")}</span>
          </div>
        )}
        {hrLines.length > 0 && hrMax == null && (
          <p className="text-xs text-muted-foreground">Set your max heart rate in Settings to see these in bpm.</p>
        )}

        {/* A332: last time's treadmill settings — the starting point for today */}
        {cardioLastLine && (
          <div className="flex items-start gap-2 text-sm text-muted-foreground tabular-nums" data-testid="cardio-last">
            <History className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>{cardioLastLine}</span>
          </div>
        )}

        {/* Exercise timer — timed work, multi-set rest, or rest between reps (hasExerciseTimer) */}
        {showTimer && (
          <ExerciseTimer
            workSeconds={exercise.prescription.workSeconds ?? 0}
            restBetweenRepsSeconds={exercise.prescription.restBetweenRepsSeconds ?? 0}
            restBetweenSetsSeconds={exercise.prescription.restSeconds ?? 0}
            sets={exercise.prescription.sets ?? 1}
            reps={typeof exercise.prescription.reps === "number" ? exercise.prescription.reps : 1}
            altSides={exercise.altSides ?? false}
            overholdLastRep={measure === "hang_margin" && overhold}
            onOverholdResult={setHangHeldS}
            initialSet={(() => {
              const prescSets = exercise.prescription.sets ?? 1;
              const totalSets = (exercise.altSides ?? false) ? prescSets * 2 : prescSets;
              if (exercise.completedSets != null && exercise.completedSets < totalSets) {
                return Math.min(exercise.completedSets + 1, totalSets);
              }
              return 1;
            })()}
            onSetChange={onSetChange}
            onOpenSetChange={handleOpenSetChange}
            nextLabel={guidedNextLabel({
              completedSets: exercise.completedSets,
              sets: exercise.prescription.sets,
              altSides: exercise.altSides ?? false,
              nextExerciseName,
            })}
          />
        )}

        {/* A307: cues, notes and video folded under one "How to" */}
        {hasHowTo && (
          <details
            open={howToOpen}
            onToggle={(e) => setHowToOpen(e.currentTarget.open)}
            className="group rounded-md border border-border"
          >
            <summary
              onPointerDown={tapFeedback}
              className="flex min-h-[44px] cursor-pointer list-none items-center justify-between gap-2 px-3 text-sm font-medium text-muted-foreground [&::-webkit-details-marker]:hidden"
            >
              <span>
                How to{cueCount > 0 && ` · ${cueCount} cue${cueCount === 1 ? "" : "s"}`}
              </span>
              <ChevronDown className="size-4 shrink-0 transition-transform group-open:rotate-180 motion-reduce:transition-none" />
            </summary>
            <div className="space-y-2 px-3 pb-3">
              {/* C280: same illustration as the core circuit, where one exists;
                  C285: a technique drill can show a second position below */}
              {images.map((src, i) => (
                <Image
                  key={src}
                  src={src}
                  alt={images.length > 1 ? `${exercise.name} (${i + 1}/${images.length})` : exercise.name}
                  width={560}
                  height={280}
                  sizes="(max-width: 640px) 100vw, 560px"
                  className="mx-auto max-h-[140px] w-full object-contain rounded-xl"
                />
              ))}
              {exercise.prescription.notes && (
                <p className="text-sm text-muted-foreground italic">
                  {exercise.prescription.notes}
                </p>
              )}
              {cueCount > 0 && (
                <ul className="space-y-1">
                  {(exercise.cues ?? []).map((cue, i) => (
                    <li key={i} className="text-sm text-muted-foreground flex items-start gap-2">
                      <span className="mt-2 block h-1 w-1 shrink-0 rounded-full bg-muted-foreground" />
                      {cue}
                    </li>
                  ))}
                </ul>
              )}
              {exercise.videoUrl && (
                <a
                  href={exercise.videoUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex min-h-[44px] items-center gap-1.5 text-sm text-primary hover:underline"
                >
                  <Film className="size-4" />
                  Watch video
                </a>
              )}
            </div>
          </details>
        )}

        {/* Test measurement: single value input, no feedback/timer */}
        {isTestMeasurement ? (
          <div className="space-y-3 rounded-md border border-primary/30 bg-primary/5 p-3">
            <p className="text-xs font-medium text-primary">Record your result</p>

            {/* B156: Countup stopwatch for seconds-based tests (L-sit, max hang duration) */}
            {exercise.testUnit === "seconds" && (
              <div className="flex flex-col items-center gap-3 py-2">
                <div className="text-4xl font-bold tabular-nums text-primary">
                  {Math.floor(stopwatchElapsed / 60)}:{String(stopwatchElapsed % 60).padStart(2, "0")}
                </div>
                {!stopwatchRunning && stopwatchElapsed === 0 && (
                  <Button
                    size="lg"
                    className="bg-success hover:bg-success/90 text-black gap-2 w-40"
                    onClick={startStopwatch}
                  >
                    <Play className="size-5" />
                    Start
                  </Button>
                )}
                {stopwatchRunning && (
                  <Button
                    size="lg"
                    variant="destructive"
                    className="gap-2 w-40"
                    onClick={stopStopwatch}
                  >
                    <Square className="size-5" />
                    Stop
                  </Button>
                )}
                {!stopwatchRunning && stopwatchElapsed > 0 && (
                  <p className="text-xs text-muted-foreground">
                    {stopwatchElapsed >= STOPWATCH_CAP
                      ? "Impressive! 5 minutes is the maximum we track."
                      : "Result auto-filled below. Edit if needed."}
                  </p>
                )}
              </div>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="measurement-input" className="text-sm text-muted-foreground">
                Result ({exercise.testUnit ?? "value"}) *
              </Label>
              <Input
                id="measurement-input"
                type="number"
                inputMode="decimal"
                step={exercise.testUnit === "cm" ? "1" : "0.5"}
                min="0"
                value={measurementInput}
                onChange={(e) => setMeasurementInput(e.target.value)}
                className="w-full max-w-[10rem] h-11 text-lg md:text-lg tabular-nums"
                placeholder={exercise.testUnit === "seconds" ? "e.g. 65" : exercise.testUnit === "cm" ? "e.g. 120" : ""}
                required
              />
            </div>
          </div>
        ) : isUnilateralTestMeasurement ? (
          /* B128: unilateral test measurement (e.g. lp_duration_test — seconds per hand) */
          <div className="space-y-3">
            {/* Suggested load per hand (the load to use during test) */}
            {(exercise.suggested.rightHand?.externalLoadKg != null || exercise.suggested.leftHand?.externalLoadKg != null) && (
              <div className="flex items-start gap-2 rounded-md bg-primary/5 border border-primary/20 p-3">
                <Lightbulb className="size-4 text-primary mt-0.5 shrink-0" />
                <div className="text-sm space-y-0.5 w-full">
                  <div className="grid grid-cols-2 gap-3">
                    <p>
                      Left: <span className="font-semibold">+{exercise.suggested.leftHand?.externalLoadKg ?? 0} kg</span>
                    </p>
                    <p>
                      Right: <span className="font-semibold">+{exercise.suggested.rightHand?.externalLoadKg ?? 0} kg</span>
                    </p>
                  </div>
                  {exercise.suggested.loadSource === "estimated" && (
                    <p className="text-xs text-muted-foreground">(estimated from hangboard baseline)</p>
                  )}
                </div>
              </div>
            )}
            <div className="space-y-3 rounded-md border border-primary/30 bg-primary/5 p-3">
              <p className="text-xs font-medium text-primary">Record your test result</p>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label htmlFor="test-left-meas" className="text-sm text-muted-foreground">
                    Left hand ({exercise.testUnit}) *
                  </Label>
                  <Input
                    id="test-left-meas"
                    type="number"
                    inputMode="numeric"
                    step="1"
                    min="0"
                    value={loadInputLeft}
                    onChange={(e) => setLoadInputLeft(e.target.value)}
                    className="h-11 text-lg md:text-lg tabular-nums"
                    placeholder="e.g. 65"
                    required
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="test-right-meas" className="text-sm text-muted-foreground">
                    Right hand ({exercise.testUnit}) *
                  </Label>
                  <Input
                    id="test-right-meas"
                    type="number"
                    inputMode="numeric"
                    step="1"
                    min="0"
                    value={loadInputRight}
                    onChange={(e) => setLoadInputRight(e.target.value)}
                    className="h-11 text-lg md:text-lg tabular-nums"
                    placeholder="e.g. 65"
                    required
                  />
                </div>
              </div>
            </div>
            {/* Feedback selector */}
            <div className="space-y-2">
              <Label className="text-sm text-muted-foreground">How did it feel?</Label>
              <FeedbackPills value={feedback} onChange={setFeedback} />
            </div>
          </div>
        ) : (
          <>
            {/* Suggested load/grade — per-hand (finger loading-pin) */}
            {isPerHandLoad && (exercise.suggested.rightHand?.externalLoadKg != null || exercise.suggested.leftHand?.externalLoadKg != null) && (
              <div className="flex items-start gap-2 rounded-md bg-primary/5 border border-primary/20 p-3">
                <Lightbulb className="size-4 text-primary mt-0.5 shrink-0" />
                <div className="text-sm space-y-0.5 w-full">
                  <div className="grid grid-cols-2 gap-3">
                    <p>
                      Left: <span className="font-semibold">+{exercise.suggested.leftHand?.externalLoadKg ?? 0} kg</span>
                    </p>
                    <p>
                      Right: <span className="font-semibold">+{exercise.suggested.rightHand?.externalLoadKg ?? 0} kg</span>
                    </p>
                  </div>
                  {exercise.suggested.repScheme && (
                    <p className="text-xs text-muted-foreground">{exercise.suggested.repScheme}</p>
                  )}
                  {exercise.suggested.loadSource === "estimated" && (
                    <p className="text-xs text-muted-foreground">(estimated from hangboard baseline)</p>
                  )}
                </div>
              </div>
            )}

            {/* Suggested load/grade — single (bilateral + unilateral leg accessories) */}
            {!isPerHandLoad && (exercise.suggested.externalLoadKg != null ||
              exercise.suggested.totalLoadKg != null ||
              exercise.suggested.grade != null) && (
              <div className="flex items-start gap-2 rounded-md bg-primary/5 border border-primary/20 p-3">
                <Lightbulb className="size-4 text-primary mt-0.5 shrink-0" />
                <div className="text-sm space-y-0.5 w-full">
                  {exercise.suggested.externalLoadKg != null && (
                    <p>
                      Suggested: <span className="font-semibold">{formatLoad(exercise.suggested.externalLoadKg, exercise.loadUnit, { signed: true })}</span>
                      {exercise.suggested.totalLoadKg != null && (
                        <span className="text-muted-foreground"> (total: {exercise.suggested.totalLoadKg} kg)</span>
                      )}
                      {exercise.suggested.loadSource === "estimated" && (
                        <span className="text-xs text-muted-foreground ml-1">(estimated)</span>
                      )}
                    </p>
                  )}
                  {shownGrade && (
                    <p>
                      Target: <span className="font-semibold">
                        {shownGradeLow && shownGradeLow !== shownGrade
                          ? `${displayPrescribedGrade(shownGradeLow, exercise.suggested.gradeScale)} – ${displayPrescribedGrade(shownGrade, exercise.suggested.gradeScale)}`
                          : displayPrescribedGrade(shownGrade, exercise.suggested.gradeScale)}
                      </span>
                      {shownSurface && (
                        <span className="text-muted-foreground"> on {shownSurface}</span>
                      )}
                    </p>
                  )}
                  {(exercise.suggested.attemptGuidance || exercise.suggested.restGuidance) && (
                    <div className="mt-1 space-y-0.5 text-xs text-muted-foreground">
                      {exercise.suggested.attemptGuidance && <p>{exercise.suggested.attemptGuidance}</p>}
                      {exercise.suggested.restGuidance && <p>Rest: {exercise.suggested.restGuidance}</p>}
                    </div>
                  )}
                  {exercise.suggested.loadWarning && (
                    <p className="text-xs text-orange-500 mt-1">
                      ⚠ Suggested load requires counterweight — consider re-testing your max hang.
                    </p>
                  )}
                  {(exercise.suggested.loadNotes ?? []).map((note) => (
                    <p key={note} className="text-xs text-muted-foreground mt-1">
                      {note}
                    </p>
                  ))}
                </div>
              </div>
            )}

            {/* A298: bodyweight ladder level (+ the custom promotion proposal) */}
            {exercise.suggested.ladder && (
              <LadderBadge ladder={exercise.suggested.ladder} customSessionId={exercise.suggested.customSessionId} />
            )}

            {/* A295: opt-in timed overhold of the LAST rep of the LAST set
                (max hangs only): the timer keeps running past the target, up
                to +6 s, and records how long you really held. */}
            {measure === "hang_margin" && (exercise.prescription.workSeconds ?? 0) > 0 && (
              <label className="flex min-h-[44px] items-center gap-3 rounded-md border border-border px-3 text-sm">
                <input
                  type="checkbox"
                  className="size-5 accent-primary"
                  checked={overhold}
                  onChange={(e) => setOverhold(e.target.checked)}
                />
                <span>
                  Overhold last rep
                  <span className="block text-[11px] text-muted-foreground">
                    Hold the final hang as long as you can (max +{OVERHOLD_CAP_S} s), tap the timer when you let go. No tap, nothing recorded.
                  </span>
                </span>
              </label>
            )}
            {hangHeldS != null && (
              <p className="text-xs text-muted-foreground">
                Last hang held: <span className="font-semibold text-foreground">{hangHeldS.toFixed(1)} s</span>
                {" "}
                <button type="button" className="underline underline-offset-4" onClick={() => setHangHeldS(undefined)}>
                  Clear
                </button>
              </p>
            )}

            {/* Repeater test: reps completed to failure + optional load */}
            {isRepeaterTest && (
              <div className="space-y-3 rounded-md border border-primary/30 bg-primary/5 p-3">
                <p className="text-xs font-medium text-primary">Record your test result</p>
                <div className="space-y-1.5">
                  <Label htmlFor="sets-input" className="text-sm text-muted-foreground">
                    Reps completed (full 7s hangs) *
                  </Label>
                  <Input
                    id="sets-input"
                    type="number"
                    inputMode="numeric"
                    step="1"
                    min="0"
                    value={setsInput}
                    onChange={(e) => {
                      setSetsInput(e.target.value);
                      const parsed = parseInt(e.target.value, 10);
                      if (!isNaN(parsed) && parsed >= 0 && onSetChange) {
                        onSetChange(parsed);
                      }
                    }}
                    className="w-full max-w-[10rem] h-11 text-lg md:text-lg tabular-nums"
                    placeholder="e.g. 12"
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="repeater-load-input" className="text-sm text-muted-foreground">
                    External load added (kg)
                  </Label>
                  <Input
                    id="repeater-load-input"
                    type="number"
                    inputMode="decimal"
                    step="0.5"
                    min="0"
                    value={loadInput}
                    onChange={(e) => setLoadInput(e.target.value)}
                    className="w-full max-w-[10rem] h-11 text-lg md:text-lg tabular-nums"
                    placeholder="e.g. 0"
                  />
                </div>
                {bodyweightKg != null && loadInput && !isNaN(parseFloat(loadInput)) && (
                  <p className="text-sm text-muted-foreground">
                    Total load:{" "}
                    <span className="font-semibold text-foreground">
                      {(bodyweightKg + parseFloat(loadInput)).toFixed(1)} kg
                    </span>
                    <span className="text-xs ml-1">
                      (your weight {bodyweightKg} kg + {loadInput} kg added)
                    </span>
                  </p>
                )}
              </div>
            )}

            {/* B133: LP repeater test — reps per hand + load per hand */}
            {isLpRepeaterTest && (
              <div className="space-y-3 rounded-md border border-primary/30 bg-primary/5 p-3">
                <p className="text-xs font-medium text-primary">Record your test result</p>
                {/* Suggested load per hand */}
                {(exercise.suggested.rightHand?.externalLoadKg != null || exercise.suggested.leftHand?.externalLoadKg != null) && (
                  <div className="flex items-start gap-2 rounded-md bg-primary/10 border border-primary/20 p-2">
                    <Lightbulb className="size-3.5 text-primary mt-0.5 shrink-0" />
                    <p className="text-xs text-muted-foreground">
                      Suggested load: L {exercise.suggested.leftHand?.externalLoadKg ?? 0} kg / R {exercise.suggested.rightHand?.externalLoadKg ?? 0} kg (60% of max)
                    </p>
                  </div>
                )}
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="lp-rep-reps-right" className="text-sm text-muted-foreground">
                      Right hand reps *
                    </Label>
                    <Input
                      id="lp-rep-reps-right"
                      type="number"
                      inputMode="numeric"
                      step="1"
                      min="0"
                      value={repsInputRight}
                      onChange={(e) => setRepsInputRight(e.target.value)}
                      className="h-11 text-lg md:text-lg tabular-nums"
                      placeholder="e.g. 14"
                      required
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="lp-rep-reps-left" className="text-sm text-muted-foreground">
                      Left hand reps *
                    </Label>
                    <Input
                      id="lp-rep-reps-left"
                      type="number"
                      inputMode="numeric"
                      step="1"
                      min="0"
                      value={repsInputLeft}
                      onChange={(e) => setRepsInputLeft(e.target.value)}
                      className="h-11 text-lg md:text-lg tabular-nums"
                      placeholder="e.g. 12"
                      required
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="lp-rep-load-right" className="text-sm text-muted-foreground">
                      Right hand load (kg)
                    </Label>
                    <Input
                      id="lp-rep-load-right"
                      type="number"
                      inputMode="decimal"
                      step="0.5"
                      min="0"
                      value={loadInputRight}
                      onChange={(e) => setLoadInputRight(e.target.value)}
                      className="h-11 text-lg md:text-lg tabular-nums"
                      placeholder="kg"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="lp-rep-load-left" className="text-sm text-muted-foreground">
                      Left hand load (kg)
                    </Label>
                    <Input
                      id="lp-rep-load-left"
                      type="number"
                      inputMode="decimal"
                      step="0.5"
                      min="0"
                      value={loadInputLeft}
                      onChange={(e) => setLoadInputLeft(e.target.value)}
                      className="h-11 text-lg md:text-lg tabular-nums"
                      placeholder="kg"
                    />
                  </div>
                </div>
              </div>
            )}

            {/* B120: unilateral test — dual R/L test result input */}
            {isUnilateralTest && (
              <div className="space-y-3 rounded-md border border-primary/30 bg-primary/5 p-3">
                <p className="text-xs font-medium text-primary">Record your test result</p>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="test-left" className="text-sm text-muted-foreground">
                      Left hand (kg) *
                    </Label>
                    <Input
                      id="test-left"
                      type="number"
                      inputMode="decimal"
                      step="0.5"
                      min="0"
                      value={loadInputLeft}
                      onChange={(e) => setLoadInputLeft(e.target.value)}
                      className="h-11 text-lg md:text-lg tabular-nums"
                      placeholder="e.g. 42"
                      required
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="test-right" className="text-sm text-muted-foreground">
                      Right hand (kg) *
                    </Label>
                    <Input
                      id="test-right"
                      type="number"
                      inputMode="decimal"
                      step="0.5"
                      min="0"
                      value={loadInputRight}
                      onChange={(e) => setLoadInputRight(e.target.value)}
                      className="h-11 text-lg md:text-lg tabular-nums"
                      placeholder="e.g. 47"
                      required
                    />
                  </div>
                </div>
              </div>
            )}

            {/* Feedback selector */}
            <div className="space-y-2">
              <Label className="text-sm text-muted-foreground">How did it feel?</Label>
              <FeedbackPills value={feedback} onChange={setFeedback} />
            </div>

            {/* A295: optional measure — last-set reps / seconds left on the last hang */}
            {!isTestSession && measure && (
              <MeasureInput
                id={`${exercise.exerciseId}-measure`}
                measure={measure}
                prescribedReps={typeof exercise.prescription.reps === "number" ? exercise.prescription.reps : undefined}
                targetReps={exercise.suggested.targetReps}
                lastSetReps={lastSetReps}
                hangMargin={hangMargin}
                onLastSetReps={setLastSetReps}
                onHangMargin={setHangMargin}
              />
            )}

            {/* A332: treadmill settings actually used (pre-filled with last time's) */}
            {cardioFields.length > 0 && (
              <CardioLogInputs
                idPrefix={exercise.exerciseId}
                fields={cardioFields}
                inputs={cardioInputs}
                onChange={(next) => {
                  setCardioTyped(next);
                  onCardioChange?.(parseCardioInputs(cardioFields, next));
                }}
                hint={
                  cardioLastLine && cardioTyped == null && !exercise.cardio
                    ? "Pre-filled from last time — edit if today was different."
                    : "Saved with the session and shown here next time."
                }
              />
            )}

            {/* Test session: external load input with auto-computed total */}
            {isTestLoadExercise && (
              <div className="space-y-3 rounded-md border border-primary/30 bg-primary/5 p-3">
                <p className="text-xs font-medium text-primary">Record your test result</p>
                <div className="space-y-1.5">
                  <Label htmlFor="external-load-input" className="text-sm text-muted-foreground">
                    External load added (kg) *
                  </Label>
                  <Input
                    id="external-load-input"
                    type="number"
                    inputMode="decimal"
                    step="0.5"
                    min="0"
                    value={loadInput}
                    onChange={(e) => setLoadInput(e.target.value)}
                    className="w-full max-w-[10rem] h-11 text-lg md:text-lg tabular-nums"
                    placeholder="e.g. 15"
                    required
                  />
                </div>
                {bodyweightKg != null && loadInput && !isNaN(parseFloat(loadInput)) && (
                  <p className="text-sm text-muted-foreground">
                    Total load:{" "}
                    <span className="font-semibold text-foreground">
                      {(bodyweightKg + parseFloat(loadInput)).toFixed(1)} kg
                    </span>
                    <span className="text-xs ml-1">
                      (your weight {bodyweightKg} kg + {loadInput} kg added)
                    </span>
                  </p>
                )}
              </div>
            )}

            {/* Editable load fields — per-hand (finger loading-pin), not shown for unilateral tests or bodyweight exercises */}
            {isPerHandLoad && !isTestMeasurement && !isUnilateralTest && exercise.loadModel !== "bodyweight_only" && (
              <div className="space-y-1.5">
                <Label className="text-sm text-muted-foreground">
                  Actual load used (kg)
                </Label>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="load-left" className="text-sm font-medium text-muted-foreground">Left hand</Label>
                    <Input
                      id="load-left"
                      type="number"
                      inputMode="decimal"
                      step="0.5"
                      value={loadInputLeft}
                      onChange={(e) => setLoadInputLeft(e.target.value)}
                      className="h-11 text-lg md:text-lg tabular-nums"
                      placeholder="kg"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="load-right" className="text-sm font-medium text-muted-foreground">Right hand</Label>
                    <Input
                      id="load-right"
                      type="number"
                      inputMode="decimal"
                      step="0.5"
                      value={loadInputRight}
                      onChange={(e) => setLoadInputRight(e.target.value)}
                      className="h-11 text-lg md:text-lg tabular-nums"
                      placeholder="kg"
                    />
                  </div>
                </div>
              </div>
            )}

            {/* Editable load field — single (bilateral + unilateral leg accessories, non-test) */}
            {hasLoadField && !isPerHandLoad && (
              <div className="space-y-1.5">
                <Label htmlFor="load-input" className="text-sm text-muted-foreground">
                  {exercise.allowLoadLogging
                    ? "Weight used (kg) — optional"
                    : loadInputLabel(exercise.loadUnit, "Actual load used (kg)")}
                </Label>
                <Input
                  id="load-input"
                  type="number"
                  inputMode="decimal"
                  step="0.5"
                  min={0}
                  value={loadInput}
                  onChange={(e) => setLoadInput(e.target.value)}
                  className="w-full max-w-[10rem] h-11 text-lg md:text-lg tabular-nums"
                  placeholder={exercise.allowLoadLogging ? "kg — leave empty if using a band" : "kg"}
                />
              </div>
            )}

            {/* A296: limit problem log (limit-boulder family) */}
            {hasProblemLog && (
              <LimitProblemLogger
                idPrefix={exercise.exerciseId}
                target={limit.target}
                targetLow={limit.targetLow}
                problems={problems}
                onChange={setProblems}
                surfaceOptions={exercise.suggested.surfaceOptions}
                surface={limit.surface}
                onSurfaceChange={exercise.suggested.surfaceOptions ? setSurface : undefined}
              />
            )}

            {/* Editable grade field */}
            {hasGradeField && !hasProblemLog && (
              <div className="space-y-1.5">
                <Label htmlFor="grade-input" className="text-sm text-muted-foreground">
                  Actual grade used
                </Label>
                <Input
                  id="grade-input"
                  type="text"
                  value={gradeInput}
                  onChange={(e) => setGradeInput(e.target.value)}
                  className="w-full max-w-[10rem] h-11 text-lg md:text-lg tabular-nums"
                  placeholder="e.g. 7A"
                />
              </div>
            )}
          </>
        )}

        {/* B156: Per-exercise notes */}
        <div className="pt-1">
          {!notesExpanded ? (
            <button
              type="button"
              className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground"
              onClick={() => setNotesExpanded(true)}
            >
              <MessageSquare className="size-3.5" />
              Add note
            </button>
          ) : (
            <div className="space-y-1">
              <textarea
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring resize-none"
                rows={2}
                maxLength={500}
                placeholder="How did it feel? Any details to remember..."
                value={notesInput}
                onChange={(e) => {
                  setNotesInput(e.target.value);
                  onNotesChange?.(e.target.value);
                }}
              />
              {notesInput.length > 400 && (
                <p className="text-[10px] text-muted-foreground text-right">{notesInput.length}/500</p>
              )}
            </div>
          )}
        </div>
      </CardContent>
      {/* B411: Skip / Done pinned to the bottom (fixed) — reachable without
          scrolling, so a tap never lands on a page that is still gliding. */}
      <GuidedActionBar
        onDone={handleDone}
        onSkip={onSkip}
        doneLabel={isAlreadyDone ? "Update" : "Done"}
        upNext={upNext}
      />
      <AlertDialog
        open={jumpConfirm != null}
        onOpenChange={(open) => {
          if (!open) {
            pendingDoneRef.current = null;
            setJumpConfirm(null);
          }
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Check the weight</AlertDialogTitle>
            <AlertDialogDescription>
              {jumpConfirm
                ? `You entered ${formatLoad(jumpConfirm.used, exercise.loadUnit)}: that is ${jumpConfirm.ratio}× the suggested ${formatLoad(jumpConfirm.suggested, exercise.loadUnit)}. Is that right?`
                : null}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Fix it</AlertDialogCancel>
            <AlertDialogAction onClick={confirmJump}>
              {jumpConfirm ? `Yes, ${formatLoad(jumpConfirm.used, exercise.loadUnit)}` : "Yes"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}

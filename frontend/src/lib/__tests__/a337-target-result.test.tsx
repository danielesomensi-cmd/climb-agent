/**
 * @vitest-environment jsdom
 *
 * A337 (D289-4 phase 2, option A) — the result of a row's target.
 *
 * A336 put the coach's measurable target («6 problems one grade above your
 * flash, at most 3 attempts») in a box under the prescription; the result had
 * nowhere to go but the free note. Every row that shows that box (a non-empty
 * `session_note`: custom rows with a coach target, planned rows with an A334
 * pinned note) now asks for «Sent X of N», sent as `target_result: {done, of}`
 * on the feedback item. Optional and record-only.
 */
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { useCallback, useEffect, useState } from "react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";

const { postFeedback, toast } = vi.hoisted(() => ({
  postFeedback: vi.fn(),
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), dismiss: vi.fn() }),
}));

vi.mock("@/lib/audio-unlock", () => ({
  unlockAudio: vi.fn(async () => {}),
  getAudioContext: vi.fn(() => ({ state: "running", resume: vi.fn() })),
}));
vi.mock("@/lib/haptics", () => ({
  tapFeedback: vi.fn(),
  confirmFeedback: vi.fn(),
  completeFeedback: vi.fn(),
}));
vi.mock("@/lib/beep", () => ({ countdownTick: vi.fn(), transitionBeep: vi.fn(), restOverCue: vi.fn(), longBeep: vi.fn() }));
vi.mock("@/lib/voice-cues", () => ({ speakPhaseTransition: vi.fn() }));
vi.mock("sonner", () => ({ toast }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  postFeedback: (...a: unknown[]) => postFeedback(...a),
}));
vi.mock("@/lib/guided-session-utils", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/guided-session-utils")>()),
  getKeyPrefix: () => "guided_session_user_A_",
}));

import { GuidedExerciseStep } from "@/components/guided/guided-exercise-step";
import { ExerciseCard } from "@/components/training/exercise-card";
import { FeedbackDialog } from "@/components/training/feedback-dialog";
import {
  TARGET_OF_MAX,
  defaultTargetOf,
  formatTargetResult,
  rowOccurrence,
  sanitizeTargetResult,
  setTargetOf,
  stepTargetDone,
  storedTargetResult,
  targetResultDraft,
  targetResultItemFields,
  targetResultOverflow,
} from "@/lib/target-result";
import {
  asksTargetResult,
  buildDialogFeedbackItems,
  buildGuidedFeedbackItems,
  extractFeedbackExercises,
  type FeedbackDialogExercise,
} from "@/lib/feedback-items";
import { buildGuidedStateFromExercises } from "@/lib/guided-session-utils";
import {
  buildGuidedFeedbackBody,
  flushPendingGuidedFeedback,
  pendingFeedbackBody,
  type PendingGuidedState,
} from "@/lib/guided-pending-feedback";
import { enqueue, flush as flushOutbox } from "@/lib/outbox";
import type { MeasureValues } from "@/lib/measured-feedback";
import type { GuidedExercise } from "@/lib/types";
import { stripComments } from "./helpers/source-scan";

const TARGET = "6 problems one grade above your flash. At most 3 attempts, then rest.";
const LEAD = "6 problems one grade above your flash.";

function tac(extra: Partial<GuidedExercise> = {}): GuidedExercise {
  return {
    exerciseId: "three_attempt_comp",
    name: "Three-Attempt Comp",
    category: "technique",
    blockUid: "",
    loadModel: "grade_relative",
    prescription: { sets: 1, reps: 6, restBetweenRepsSeconds: 180 },
    suggested: {},
    status: "pending",
    feedbackLabel: null,
    ...extra,
  };
}

const ofInput = (id = "three_attempt_comp") =>
  document.getElementById(`${id}-target-of`) as HTMLInputElement | null;
const plus = () => screen.getByRole("button", { name: "Target result: one more" });
const minus = () => screen.getByRole("button", { name: "Target result: one fewer" });
const doneShown = () => screen.getByTestId("target-result-done").textContent;

const read = (rel: string) => stripComments(readFileSync(join(process.cwd(), "src", rel), "utf8"));

afterEach(cleanup);

// ---------------------------------------------------------------------------
// lib
// ---------------------------------------------------------------------------

describe("A337 — default «of» from the prescription", () => {
  it("reps on one set (or no sets), sets × reps otherwise", () => {
    expect(defaultTargetOf({ sets: 1, reps: 6 })).toBe(6);
    expect(defaultTargetOf({ reps: 6 })).toBe(6);
    expect(defaultTargetOf({ sets: null, reps: 6 })).toBe(6);
    expect(defaultTargetOf({ sets: 3, reps: 4 })).toBe(12);
    expect(defaultTargetOf({ sets: 1, reps: "6" })).toBe(6);
  });

  it("no default when the count is not a whole number within 1..30", () => {
    expect(defaultTargetOf({ sets: 1, reps: "6-8" })).toBeUndefined();
    expect(defaultTargetOf({ sets: 1, reps: "max" })).toBeUndefined();
    expect(defaultTargetOf({ sets: 4, reps: 10 })).toBeUndefined();
    expect(defaultTargetOf({ sets: 3, reps: 10 })).toBe(30);
    expect(defaultTargetOf({ sets: 1, reps: 31 })).toBeUndefined();
    expect(defaultTargetOf({ sets: 1, reps: 0 })).toBeUndefined();
    expect(defaultTargetOf({ sets: 1, reps: 2.5 })).toBeUndefined();
    expect(defaultTargetOf({ sets: 4 })).toBeUndefined();
    expect(defaultTargetOf(null)).toBeUndefined();
  });
});

describe("A337 — sanitize mirrors the backend bounds", () => {
  it("keeps a valid pair and drops any other key", () => {
    expect(sanitizeTargetResult({ done: 4, of: 6 })).toEqual({ done: 4, of: 6 });
    expect(sanitizeTargetResult({ done: 0, of: 1 })).toEqual({ done: 0, of: 1 });
    expect(sanitizeTargetResult({ done: 30, of: 30 })).toEqual({ done: 30, of: 30 });
    expect(sanitizeTargetResult({ done: 4, of: 6, grade: "7B", note: "x" })).toEqual({ done: 4, of: 6 });
  });

  it("drops anything out of bounds, non-integer, boolean, string or malformed", () => {
    for (const bad of [
      { done: 7, of: 6 },
      { done: -1, of: 6 },
      { done: 0, of: 0 },
      { done: 1, of: 31 },
      { done: 4.5, of: 6 },
      { done: true, of: 6 },
      { done: 1, of: true },
      { done: "4", of: 6 },
      { done: 4 },
      { of: 6 },
      [4, 6],
      "4/6",
      null,
      undefined,
    ]) {
      expect(sanitizeTargetResult(bad)).toBeUndefined();
    }
  });

  it("formats the done-session line", () => {
    expect(formatTargetResult({ done: 4, of: 6 })).toBe("Target 4/6");
    expect(formatTargetResult(undefined)).toBe("");
  });

  it("the stepper: + from empty is the first send, − is none; never past «of» or below 0", () => {
    expect(stepTargetDone({ of: 6 }, 1)).toEqual({ of: 6, done: 1 });
    expect(stepTargetDone({ of: 6 }, -1)).toEqual({ of: 6, done: 0 });
    expect(stepTargetDone({ of: 6, done: 6 }, 1)).toEqual({ of: 6, done: 6 });
    expect(stepTargetDone({ of: 6, done: 0 }, -1)).toEqual({ of: 6, done: 0 });
    expect(stepTargetDone({ done: 29 }, 1)).toEqual({ done: TARGET_OF_MAX });
    // «done» above «of» (typed lower): − walks back one at a time, nothing jumps.
    expect(stepTargetDone({ of: 3, done: 5 }, -1)).toEqual({ of: 3, done: 4 });
  });

  it("«of» as typed: 1..30, empty clears it, «done» never touched", () => {
    expect(setTargetOf({ done: 4, of: 6 }, "8")).toEqual({ done: 4, of: 8 });
    expect(setTargetOf({ done: 4, of: 6 }, "3")).toEqual({ done: 4, of: 3 });
    expect(setTargetOf({ done: 4, of: 6 }, "45")).toEqual({ done: 4, of: 30 });
    expect(setTargetOf({ done: 4, of: 6 }, "0")).toEqual({ done: 4, of: 1 });
    expect(setTargetOf({ done: 4, of: 6 }, "")).toEqual({ done: 4, of: undefined });
    expect(setTargetOf({ of: 6 }, "5")).toEqual({ of: 5 });
  });

  it("review: typing a two-digit «of» keystroke by keystroke keeps «done» (4/12, not 1/12)", () => {
    // A controlled type=number fires once per key: "" → "1" → "12".
    let draft = { done: 4, of: 6 } as { done?: number; of?: number };
    for (const typed of ["", "1", "12"]) draft = setTargetOf(draft, typed);
    expect(draft).toEqual({ done: 4, of: 12 });
    expect(targetResultItemFields(true, draft)).toEqual({ target_result: { done: 4, of: 12 } });
    // "8" selected, "10" typed over it with done 7: through "1", ends at 7/10.
    draft = { done: 7, of: 8 };
    for (const typed of ["1", "10"]) draft = setTargetOf(draft, typed);
    expect(draft).toEqual({ done: 7, of: 10 });
    // In between (done above of) the value is not a result: nothing is sent.
    expect(targetResultOverflow({ done: 4, of: 1 })).toBe(true);
    expect(targetResultItemFields(true, { done: 4, of: 1 })).toEqual({});
    expect(targetResultOverflow({ done: 4, of: 4 })).toBe(false);
    expect(targetResultOverflow({ done: 4 })).toBe(false);
  });

  it("the item field: only a row that asks, only a complete valid value", () => {
    expect(targetResultItemFields(true, { done: 4, of: 6 })).toEqual({ target_result: { done: 4, of: 6 } });
    expect(targetResultItemFields(false, { done: 4, of: 6 })).toEqual({});
    expect(targetResultItemFields(true, { of: 6 })).toEqual({});
    expect(targetResultItemFields(true, { done: 4 })).toEqual({});
    expect(targetResultItemFields(true, undefined)).toEqual({});
    expect(targetResultDraft(undefined, 6)).toEqual({ of: 6 });
    expect(targetResultDraft(undefined, undefined)).toEqual({});
    expect(targetResultDraft({ done: 3, of: 6 }, 8)).toEqual({ done: 3, of: 6 });
  });

  it("reads the stored result of an exercise, whichever of its rows carries it", () => {
    const actuals = [
      { exercise_id: "plank", target_result: { done: 1, of: 1 } },
      { exercise_id: "lp", hand: "left" },
      { exercise_id: "lp", hand: "right", target_result: { done: 2, of: 3 } },
      { exercise_id: "bad", target_result: { done: 9, of: 3 } },
    ];
    expect(storedTargetResult(actuals, "lp")).toEqual({ done: 2, of: 3 });
    expect(storedTargetResult(actuals, "bad")).toBeUndefined();
    expect(storedTargetResult(actuals, "missing")).toBeUndefined();
    expect(storedTargetResult(undefined, "lp")).toBeUndefined();
  });

  it("review: the same exercise twice reads its own entry (k-th row, k-th entry)", () => {
    const ids = ["limit_bouldering", "plank", "limit_bouldering"];
    expect(rowOccurrence(ids, 0)).toEqual({ index: 0, count: 2 });
    expect(rowOccurrence(ids, 1)).toEqual({ index: 0, count: 1 });
    expect(rowOccurrence(ids, 2)).toEqual({ index: 1, count: 2 });
    const actuals = [
      { exercise_id: "limit_bouldering", target_result: { done: 3, of: 6 } },
      { exercise_id: "plank" },
      { exercise_id: "limit_bouldering", hand: "right", target_result: { done: 5, of: 6 } },
      { exercise_id: "limit_bouldering", hand: "left" },
    ];
    expect(storedTargetResult(actuals, "limit_bouldering", rowOccurrence(ids, 0))).toEqual({ done: 3, of: 6 });
    expect(storedTargetResult(actuals, "limit_bouldering", rowOccurrence(ids, 2))).toEqual({ done: 5, of: 6 });
    // The second row without a result of its own shows none (never the first's).
    const onlyFirst = [actuals[0], actuals[1], { exercise_id: "limit_bouldering" }];
    expect(storedTargetResult(onlyFirst, "limit_bouldering", rowOccurrence(ids, 2))).toBeUndefined();
    // Counts differ (an older session): the first valid one.
    expect(storedTargetResult([actuals[2]], "limit_bouldering", rowOccurrence(ids, 0))).toEqual({ done: 5, of: 6 });
  });
});

// ---------------------------------------------------------------------------
// item building, per surface
// ---------------------------------------------------------------------------

describe("A337 — guided player items", () => {
  it("a done row with a session note sends it; record-only next to the rest", () => {
    const [item] = buildGuidedFeedbackItems([
      tac({ status: "done", feedbackLabel: "hard", sessionNote: TARGET, targetResult: { done: 4, of: 6 } }),
    ]);
    expect(item).toMatchObject({
      exercise_id: "three_attempt_comp",
      completed: true,
      feedback_label: "hard",
      target_result: { done: 4, of: 6 },
    });
  });

  it("nothing when skipped with nothing done, when «Sent» was never set, or on a row without a note", () => {
    const skipped = buildGuidedFeedbackItems([
      tac({ status: "skipped", sessionNote: TARGET, targetResult: { done: 2, of: 6 } }),
    ])[0];
    expect(skipped.completed).toBe(false);
    expect(skipped).not.toHaveProperty("target_result");
    const skippedZero = buildGuidedFeedbackItems([
      tac({ status: "skipped", completedSets: 0, sessionNote: TARGET, targetResult: { done: 2, of: 6 } }),
    ])[0];
    expect(skippedZero).not.toHaveProperty("target_result");
    const untouched = buildGuidedFeedbackItems([tac({ status: "done", sessionNote: TARGET, targetResult: { of: 6 } })])[0];
    expect(untouched).not.toHaveProperty("target_result");
    const noNote = buildGuidedFeedbackItems([tac({ status: "done", targetResult: { done: 4, of: 6 } })])[0];
    expect(noNote).not.toHaveProperty("target_result");
  });

  it("a row closed with Skip once every set is counted is done, and keeps it (B414)", () => {
    const [item] = buildGuidedFeedbackItems([
      tac({
        status: "skipped",
        completedSets: 1,
        sessionNote: TARGET,
        targetResult: { done: 5, of: 6 },
      }),
    ]);
    expect(item.completed).toBe(true);
    expect(item.target_result).toEqual({ done: 5, of: 6 });
  });

  it("review: a row stopped part way (Skip or Finish early after some sets) keeps it, completed:false", () => {
    const row = { prescription: { sets: 3, reps: 4 }, sessionNote: TARGET, targetResult: { done: 2, of: 12 } };
    for (const status of ["skipped", "pending"] as const) {
      const [item] = buildGuidedFeedbackItems([tac({ ...row, status, completedSets: 2 })]);
      expect(item.completed).toBe(false);
      expect(item.completed_sets).toBe(2);
      expect(item.target_result).toEqual({ done: 2, of: 12 });
    }
    // Pending with nothing counted (never played): nothing.
    expect(buildGuidedFeedbackItems([tac({ ...row, status: "pending" })])[0]).not.toHaveProperty("target_result");
  });

  it("a per-hand row carries it once, on the right hand", () => {
    const items = buildGuidedFeedbackItems([
      tac({
        exerciseId: "lp_max_hang",
        unilateral: true,
        status: "done",
        sessionNote: TARGET,
        targetResult: { done: 2, of: 3 },
        usedLoadKgRight: 10,
        usedLoadKgLeft: 9,
      }),
    ]);
    expect(items.map((i) => i.hand)).toEqual(["right", "left"]);
    expect(items[0].target_result).toEqual({ done: 2, of: 3 });
    expect(items[1]).not.toHaveProperty("target_result");
  });

  it("a custom row read with its note gets it on the guided state (A336 session_note)", () => {
    const state = buildGuidedStateFromExercises("custom_cs_x", "Try hard", "2026-12-13", [
      { exercise_id: "three_attempt_comp", sets: 1, reps: 6, notes: TARGET, session_note: TARGET, category: "technique" },
      { exercise_id: "ab_wheel_rollout", sets: 3, reps: 8, notes: "Slow." },
    ]);
    expect(state?.exercises[0].sessionNote).toBe(TARGET);
    expect(state?.exercises[1].sessionNote).toBeUndefined();
  });
});

describe("A337 — post-session dialog items", () => {
  const session = {
    resolved: {
      resolved_session: {
        exercise_instances: [
          {
            exercise_id: "three_attempt_comp",
            name: "Three-Attempt Comp",
            category: "technique",
            prescription: { sets: 1, reps: 6, notes: TARGET },
            // A334: the coach pinned the target on this planned row.
            overrides: { notes: { value: TARGET, was: "6-8 problems just above flash level." } },
          },
          { exercise_id: "pull_up", name: "Pull-up", prescription: { sets: 4, reps: 10 } },
        ],
      },
    },
  };

  it("extract: the pinned note, the default «of» and nothing stored on a fresh session", () => {
    const [comp, pull] = extractFeedbackExercises(session);
    expect(comp.sessionNote).toBe(TARGET);
    expect(comp.category).toBe("technique");
    expect(comp.targetOf).toBe(6);
    expect(comp.storedTargetResult).toBeUndefined();
    expect(asksTargetResult(comp)).toBe(true);
    expect(pull.sessionNote).toBeUndefined();
    expect(pull.targetOf).toBeUndefined();
    expect(asksTargetResult(pull)).toBe(false);
  });

  it("extract: the result already stored on the session is the edit pre-fill", () => {
    const [comp] = extractFeedbackExercises({
      ...session,
      actual_exercises: [{ exercise_id: "three_attempt_comp", target_result: { done: 4, of: 6, junk: 1 } }],
    });
    expect(comp.storedTargetResult).toEqual({ done: 4, of: 6 });
  });

  it("builder: measures[id].targetResult becomes target_result, only on a row that asks", () => {
    const exercises = extractFeedbackExercises(session);
    const items = buildDialogFeedbackItems(exercises, {}, {}, {
      three_attempt_comp: { targetResult: { done: 4, of: 6 } },
      pull_up: { targetResult: { done: 2, of: 4 } },
    });
    expect(items[0]).toEqual({
      exercise_id: "three_attempt_comp",
      completed: true,
      target_result: { done: 4, of: 6 },
    });
    expect(items[1]).not.toHaveProperty("target_result");
  });
});

describe("A337 — custom session player items (session-builder play)", () => {
  const page = read("app/(guided)/session-builder/[id]/play/page.tsx");

  it("asks on the summary card of a row with session_note, not on a skipped one", () => {
    expect(page).toMatch(
      /rowAsksTargetResult\(exercise\.session_note, exercise\.category\) && !skipped && \(\s*<TargetResultInput/,
    );
    expect(page).toMatch(/onChange=\{\(next\) => onMeasuresChange\(\{ targetResult: next \}\)\}/);
  });

  it("sends it with the row's other measures — never on a row with no set done", () => {
    const skippedReturn = page.indexOf("if (internal === 0) return item;");
    const target = page.indexOf(
      "targetResultItemFields(rowAsksTargetResult(ex.session_note, ex.category), measuresByIndex[i]?.targetResult)",
    );
    expect(skippedReturn).toBeGreaterThan(-1);
    expect(target).toBeGreaterThan(skippedReturn);
  });

  it("the same helper the other players use decides what goes", () => {
    const rows: Array<{ session_note?: string }> = [{ session_note: TARGET }, {}];
    expect(targetResultItemFields(!!rows[0].session_note, { done: 3, of: 6 })).toEqual({
      target_result: { done: 3, of: 6 },
    });
    expect(targetResultItemFields(!!rows[1].session_note, { done: 3, of: 6 })).toEqual({});
  });
});

describe("A337 — wiring of the guided page and the done-session card", () => {
  it("the guided page keeps the result on the row as it is set", () => {
    const guided = read("app/(guided)/guided/[date]/[sessionId]/page.tsx");
    expect(guided).toMatch(/onTargetResultChange=\{handleTargetResultChange\}/);
    expect(guided).toMatch(/updateExercise\(state\.currentIndex, \{ targetResult \}\)/);
  });

  it("the session card shows it on planned and custom rows of a done session, each row its own", () => {
    const card = read("components/training/session-card.tsx");
    expect(card).toMatch(/targetResult=\{storedTargetResult\(session\.actual_exercises, exerciseId, row\) \?\? null\}/);
    expect(card).toMatch(/rowOccurrence\(exerciseIds, item\.visualPos\)/);
    expect(card).toMatch(
      /isDone\s*\?\s*formatTargetResult\(storedTargetResult\(\s*session\.actual_exercises,\s*ex\.exercise_id,\s*rowOccurrence\(/,
    );
  });

  it("the custom player summary gives each row's input its own ids", () => {
    const page = read("app/(guided)/session-builder/[id]/play/page.tsx");
    expect(page).toMatch(/<TargetResultInput\s+id=\{`\$\{exercise\.exercise_id\}-\$\{index\}`\}/);
    expect(page).toMatch(/index=\{i\}/);
  });
});

// ---------------------------------------------------------------------------
// offline queues
// ---------------------------------------------------------------------------

/** jsdom here has no working localStorage (Node's own shadows it): a Map stand-in. */
class MemoryStorage {
  private map = new Map<string, string>();
  get length() { return this.map.size; }
  key(i: number) { return Array.from(this.map.keys())[i] ?? null; }
  getItem(k: string) { return this.map.get(k) ?? null; }
  setItem(k: string, v: string) { this.map.set(k, v); }
  removeItem(k: string) { this.map.delete(k); }
  clear() { this.map.clear(); }
}

describe("A337 — the result survives the offline queues", () => {
  beforeEach(() => {
    const storage = new MemoryStorage();
    Object.defineProperty(window, "localStorage", { configurable: true, value: storage });
    vi.stubGlobal("localStorage", storage);
    vi.spyOn(console, "error").mockImplementation(() => {});
    postFeedback.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  const exercises = [
    tac({ status: "done", feedbackLabel: "ok", sessionNote: TARGET, targetResult: { done: 4, of: 6 } }),
  ];
  const session = {
    version: 1 as const,
    date: "2026-12-13",
    sessionId: "custom_cs_tryhard",
    sessionName: "Try hard",
    startedAt: "2026-12-13T17:00:00.000Z",
    currentIndex: 0,
    exercises,
    isCustom: true,
    submitStatus: "feedback_pending" as const,
  };

  function itemsOf(body: { log_entry: Record<string, unknown> }) {
    return (body.log_entry.actual as { exercise_feedback_v1: Array<Record<string, unknown>> }).exercise_feedback_v1;
  }

  it("guided: the saved body is replayed with target_result, through JSON", async () => {
    const saved: PendingGuidedState = { ...session, pendingFeedback: buildGuidedFeedbackBody(session, exercises, 3600) };
    localStorage.setItem("guided_session_user_A_2026-12-13_custom_cs_tryhard", JSON.stringify(saved));
    postFeedback.mockResolvedValue({ status: "ok" });
    const result = await flushPendingGuidedFeedback();
    expect(result.sent).toBe(1);
    const body = postFeedback.mock.calls[0][0] as { log_entry: Record<string, unknown> };
    expect(itemsOf(body)[0].target_result).toEqual({ done: 4, of: 6 });
  });

  it("guided: an entry saved without a body is rebuilt with it (it is on the row)", () => {
    const legacy = JSON.parse(JSON.stringify(session)) as PendingGuidedState;
    expect(itemsOf(pendingFeedbackBody(legacy))[0].target_result).toEqual({ done: 4, of: 6 });
  });

  it("dialog: the outbox replays the body as it was queued", async () => {
    const [row] = extractFeedbackExercises({
      resolved: {
        resolved_session: {
          exercise_instances: [
            {
              exercise_id: "three_attempt_comp",
              category: "technique",
              prescription: { sets: 1, reps: 6 },
              overrides: { notes: { value: TARGET } },
            },
          ],
        },
      },
    });
    const body = {
      log_entry: {
        date: "2026-12-13",
        session_id: "gym_technique",
        actual: {
          exercise_feedback_v1: buildDialogFeedbackItems([row], {}, {}, {
            three_attempt_comp: { targetResult: { done: 3, of: 6 } },
          }),
        },
      },
      status: "done",
    };
    expect(enqueue("feedback", body)).toBe(true);
    postFeedback.mockResolvedValue({ status: "ok" });
    const result = await flushOutbox();
    expect(result.sent).toBe(1);
    const sent = postFeedback.mock.calls[0][0] as { log_entry: Record<string, unknown> };
    expect(itemsOf(sent)[0].target_result).toEqual({ done: 3, of: 6 });
  });
});

// ---------------------------------------------------------------------------
// guided player UI
// ---------------------------------------------------------------------------

let latest: GuidedExercise;

function Harness({ initial }: { initial: GuidedExercise }) {
  const [exercise, setExercise] = useState(initial);
  useEffect(() => {
    latest = exercise;
  }, [exercise]);
  const onTargetResultChange = useCallback(
    (targetResult: GuidedExercise["targetResult"]) => setExercise((prev) => ({ ...prev, targetResult })),
    [],
  );
  const onDone = useCallback(
    (feedbackLabel: string | null) => setExercise((prev) => ({ ...prev, status: "done", feedbackLabel })),
    [],
  );
  return (
    <GuidedExerciseStep
      exercise={exercise}
      onDone={onDone}
      onSkip={() => {}}
      onTargetResultChange={onTargetResultChange}
    />
  );
}

describe("A337 — guided player input", () => {
  it("only on a row with a session note, right under the Target box", () => {
    render(<Harness initial={tac({ sessionNote: TARGET })} />);
    const box = screen.getByTestId("session-note");
    const input = screen.getByTestId("target-result-input");
    expect(box.compareDocumentPosition(input) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(input.textContent).toContain("Sent");
    expect(ofInput()?.value).toBe("6");
    expect(doneShown()).toBe("—");
    cleanup();
    render(<Harness initial={tac()} />);
    expect(screen.queryByTestId("target-result-input")).toBeNull();
  });

  it("+ after each send, kept on the row as set, sent on Done", () => {
    render(<Harness initial={tac({ sessionNote: TARGET })} />);
    fireEvent.click(plus());
    fireEvent.click(plus());
    fireEvent.click(plus());
    fireEvent.click(minus());
    expect(doneShown()).toBe("2");
    expect(latest.targetResult).toEqual({ of: 6, done: 2 });
    fireEvent.click(screen.getByRole("button", { name: /Done/ }));
    expect(latest.status).toBe("done");
    expect(buildGuidedFeedbackItems([latest])[0].target_result).toEqual({ done: 2, of: 6 });
  });

  it("«of» is editable; untouched «Sent» sends nothing", () => {
    render(<Harness initial={tac({ sessionNote: TARGET })} />);
    fireEvent.change(ofInput()!, { target: { value: "8" } });
    expect(latest.targetResult).toEqual({ of: 8, done: undefined });
    fireEvent.click(screen.getByRole("button", { name: /Done/ }));
    expect(buildGuidedFeedbackItems([latest])[0]).not.toHaveProperty("target_result");
  });

  it("no default «of» when the prescription has none: «Sent» alone is not saved", () => {
    render(<Harness initial={tac({ sessionNote: TARGET, prescription: { sets: 1, reps: "6-8" } })} />);
    expect(ofInput()?.value).toBe("");
    fireEvent.click(plus());
    expect(screen.getByText(/Add how many it was out of/)).toBeTruthy();
    expect(buildGuidedFeedbackItems([{ ...latest, status: "done" }])[0]).not.toHaveProperty("target_result");
    fireEvent.change(ofInput()!, { target: { value: "7" } });
    expect(buildGuidedFeedbackItems([{ ...latest, status: "done" }])[0].target_result).toEqual({ done: 1, of: 7 });
  });

  it("review: «of» typed lower than «Sent» keeps «Sent», warns, and sends nothing until fixed", () => {
    render(<Harness initial={tac({ sessionNote: TARGET })} />);
    for (let i = 0; i < 4; i++) fireEvent.click(plus());
    expect(doneShown()).toBe("4");
    // Clear the field, then type 1 and 2: one change event per keystroke.
    fireEvent.change(ofInput()!, { target: { value: "" } });
    fireEvent.change(ofInput()!, { target: { value: "1" } });
    expect(doneShown()).toBe("4");
    expect(screen.getByTestId("target-result-overflow").textContent).toContain("Sent 4 is more than 1");
    expect(plus()).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: /Done/ }));
    expect(buildGuidedFeedbackItems([latest])[0]).not.toHaveProperty("target_result");
    fireEvent.change(ofInput()!, { target: { value: "12" } });
    expect(screen.queryByTestId("target-result-overflow")).toBeNull();
    expect(latest.targetResult).toEqual({ done: 4, of: 12 });
    expect(buildGuidedFeedbackItems([{ ...latest, status: "done" }])[0].target_result).toEqual({ done: 4, of: 12 });
  });

  it("B423: a «Note» row (not a technique drill) shows no input and sends nothing", () => {
    render(<Harness initial={tac({ sessionNote: "Keep it smooth.", category: "main_strength" })} />);
    expect(screen.queryByTestId("target-result-input")).toBeNull();
    expect(
      buildGuidedFeedbackItems([{ ...latest, status: "done", targetResult: { done: 2, of: 6 } }])[0],
    ).not.toHaveProperty("target_result");
  });

  it("reopened from the summary (pencil): starts from what was set, Clear empties it", () => {
    render(
      <Harness initial={tac({ status: "done", sessionNote: TARGET, targetResult: { done: 4, of: 6 } })} />,
    );
    expect(doneShown()).toBe("4");
    expect(ofInput()?.value).toBe("6");
    fireEvent.click(screen.getByRole("button", { name: /^Clear target result/ }));
    expect(doneShown()).toBe("—");
    expect(latest.targetResult).toEqual({ of: 6 });
    expect(buildGuidedFeedbackItems([latest])[0]).not.toHaveProperty("target_result");
  });
});

// ---------------------------------------------------------------------------
// post-session dialog UI
// ---------------------------------------------------------------------------

describe("A337 — post-session dialog input", () => {
  const exercises: FeedbackDialogExercise[] = [
    { exercise_id: "three_attempt_comp", name: "Three-Attempt Comp", category: "technique", sessionNote: TARGET, targetOf: 6 },
    { exercise_id: "plank", name: "Plank", loadModel: "bodyweight_only" },
  ];

  it("only on the row that asks, with the target's first line as its label", () => {
    render(<FeedbackDialog open onClose={vi.fn()} onSubmit={vi.fn()} exercises={exercises} />);
    const inputs = screen.getAllByTestId("target-result-input");
    expect(inputs).toHaveLength(1);
    expect(inputs[0].textContent).toContain(LEAD);
    fireEvent.click(plus());
    // Clear names the row it clears (several target rows in one dialog).
    expect(screen.getByRole("button", { name: `Clear target result: ${LEAD}` })).toBeTruthy();
    expect(ofInput()?.value).toBe("6");
    expect(ofInput("plank")).toBeNull();
  });

  it("untouched: nothing in the measures", () => {
    const onSubmit = vi.fn();
    render(<FeedbackDialog open onClose={vi.fn()} onSubmit={onSubmit} exercises={exercises} />);
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(onSubmit.mock.calls[0][3]).toEqual({});
  });

  it("set: rides in measures[id].targetResult and becomes target_result", () => {
    const onSubmit = vi.fn();
    render(<FeedbackDialog open onClose={vi.fn()} onSubmit={onSubmit} exercises={exercises} />);
    for (let i = 0; i < 4; i++) fireEvent.click(plus());
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    const measures = onSubmit.mock.calls[0][3] as Record<string, MeasureValues>;
    expect(measures).toEqual({ three_attempt_comp: { targetResult: { done: 4, of: 6 } } });
    expect(buildDialogFeedbackItems(exercises, {}, {}, measures)[0].target_result).toEqual({ done: 4, of: 6 });
  });

  it("edit: pre-filled with the stored result (even once the note is gone), kept or cleared", () => {
    const stored: FeedbackDialogExercise[] = [
      { exercise_id: "three_attempt_comp", name: "Three-Attempt Comp", storedTargetResult: { done: 3, of: 6 } },
    ];
    const keep = vi.fn();
    render(<FeedbackDialog open onClose={vi.fn()} onSubmit={keep} exercises={stored} />);
    expect(doneShown()).toBe("3");
    expect(ofInput()?.value).toBe("6");
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(keep.mock.calls[0][3]).toEqual({ three_attempt_comp: { targetResult: { done: 3, of: 6 } } });
    cleanup();

    const clear = vi.fn();
    render(<FeedbackDialog open onClose={vi.fn()} onSubmit={clear} exercises={stored} />);
    fireEvent.click(screen.getByRole("button", { name: /^Clear target result/ }));
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(clear.mock.calls[0][3]).toEqual({});
    expect(buildDialogFeedbackItems(stored, {}, {}, clear.mock.calls[0][3])[0]).not.toHaveProperty("target_result");
  });
});

// ---------------------------------------------------------------------------
// done-session card
// ---------------------------------------------------------------------------

describe("A337 — done session card", () => {
  it("shows «Target 4/6» on the exercise", () => {
    render(
      <ExerciseCard
        exercise={{ exercise_id: "three_attempt_comp", name: "Three-Attempt Comp", sets: 1, reps: "6" }}
        actual={{ exercise_id: "three_attempt_comp", completed: true, target_result: { done: 4, of: 6 } }}
      />,
    );
    expect(screen.getByTestId("target-result-actual").textContent).toBe("Target 4/6");
  });

  it("a per-hand row's result comes from the caller", () => {
    render(
      <ExerciseCard
        exercise={{ exercise_id: "lp_max_hang", name: "LP max hang", sets: 3 }}
        targetResult={{ done: 2, of: 3 }}
      />,
    );
    expect(screen.getByTestId("target-result-actual").textContent).toBe("Target 2/3");
  });

  it("nothing for a row without one, or with a malformed one", () => {
    render(
      <ExerciseCard
        exercise={{ exercise_id: "plank", name: "Plank", sets: 3 }}
        actual={{ exercise_id: "plank", completed: true, target_result: { done: 9, of: 6 } }}
      />,
    );
    expect(screen.queryByTestId("target-result-actual")).toBeNull();
  });
});

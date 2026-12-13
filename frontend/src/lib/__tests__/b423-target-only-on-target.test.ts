/**
 * B423 — the target result is asked only under a «Target» box.
 *
 * Seen in prod on 2026-12-13 (custom «Boulder Forest — tecnica + try-hard»):
 * the warm-up row «Pulse Raise» has a coach note («4' facili: corsetta…»),
 * shown as «Note», and A337 still asked «Target result: Done − — + of ?».
 * A warm-up / cooldown / pinned reminder has nothing to count: only a
 * technique / try-hard drill (box «Target») asks for «Sent X of N».
 */
import { describe, it, expect } from "vitest";
import { rowAsksTargetResult, targetResultItemFields } from "@/lib/target-result";
import { asksTargetResult, type FeedbackDialogExercise } from "@/lib/feedback-items";
import { sessionNoteLabel } from "@/lib/session-note";

const WARMUP_NOTE = "4' facili: corsetta, braccia, squat a corpo libero.";
const TRY_HARD = "TRY-HARD. 6 blocchi un grado sopra il flash (7B/7B+).";

// The rows of the session that showed the defect (category as stamped at read).
const ROWS: Array<{ id: string; category: string; note: string }> = [
  { id: "general_pulse_raise", category: "warmup_general", note: WARMUP_NOTE },
  { id: "warmup_easy_boulders", category: "warmup_specific", note: "10' di blocchi facili." },
  { id: "hang_rampup_progressive", category: "warmup_specific", note: "Tacche grandi, 3-4 appese." },
  { id: "glued_feet_board", category: "technique", note: "TECNICA PIEDI (P2). 4 benchmark." },
  { id: "tech_barn_door_2000", category: "technique", note: "TECNICA POSIZIONE (Q1)." },
  { id: "three_attempt_comp", category: "technique", note: TRY_HARD },
  { id: "cooldown_forearm_wrist_stretch", category: "flexibility", note: "30 s per braccio." },
];

describe("B423 — rowAsksTargetResult", () => {
  it("asks exactly on the rows whose box reads «Target»", () => {
    for (const r of ROWS) {
      expect(rowAsksTargetResult(r.note, r.category)).toBe(sessionNoteLabel(r.category) === "Target");
    }
    expect(ROWS.filter((r) => rowAsksTargetResult(r.note, r.category)).map((r) => r.id)).toEqual([
      "glued_feet_board",
      "tech_barn_door_2000",
      "three_attempt_comp",
    ]);
  });

  it("never without a note (empty or blank), never without a category", () => {
    expect(rowAsksTargetResult(undefined, "technique")).toBe(false);
    expect(rowAsksTargetResult("", "technique")).toBe(false);
    expect(rowAsksTargetResult("   \n ", "technique")).toBe(false);
    expect(rowAsksTargetResult(TRY_HARD, undefined)).toBe(false);
    expect(rowAsksTargetResult(TRY_HARD, null)).toBe(false);
  });

  it("a «Note» row sends nothing even if a value was set", () => {
    const asks = rowAsksTargetResult(WARMUP_NOTE, "warmup_general");
    expect(targetResultItemFields(asks, { done: 2, of: 6 })).toEqual({});
  });
});

describe("B423 — feedback dialog rows", () => {
  const row = (over: Partial<FeedbackDialogExercise>): FeedbackDialogExercise =>
    ({ exercise_id: "x", name: "X", ...over }) as FeedbackDialogExercise;

  it("a pinned note on a warm-up does not ask; on a technique drill it does", () => {
    expect(asksTargetResult(row({ category: "warmup_general", sessionNote: WARMUP_NOTE }))).toBe(false);
    expect(asksTargetResult(row({ category: "technique", sessionNote: TRY_HARD }))).toBe(true);
  });

  it("a result already stored is still shown for editing, whatever the row", () => {
    expect(
      asksTargetResult(row({ category: "warmup_general", storedTargetResult: { done: 1, of: 2 } })),
    ).toBe(true);
  });
});

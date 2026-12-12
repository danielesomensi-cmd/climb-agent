/**
 * A335 (D289-3 b, f) — the feedback banner hides by itself once the account
 * has rated a few sessions (not per device), and one capitalised slot label.
 */
import { describe, it, expect } from "vitest";
import { FEEDBACK_EDU_HIDE_AFTER, ratedSessionCount, showFeedbackEdu } from "@/lib/feedback-edu";
import { slotLabel } from "@/lib/slot-label";
import type { WeekPlan } from "@/lib/types";

const plan = (sessions: Array<Record<string, unknown>>, date = "2026-12-12") =>
  ({ weeks: [{ days: [{ date, weekday: "saturday", sessions }] }] }) as unknown as WeekPlan;

describe("ratedSessionCount", () => {
  it("counts the server's feedback_log entries that carry a rating", () => {
    const log = [
      { date: "2026-12-01", session_id: "a", difficulty: "ok" },
      { date: "2026-12-03", session_id: "b", exercise_feedback: { max_hang: "hard" } },
      { date: "2026-12-05", session_id: "c" }, // A295: submitted, nothing rated
      { date: "2026-12-06", session_id: "d", exercise_feedback: {} },
      "garbage",
      null,
    ];
    expect(ratedSessionCount(log, null)).toBe(2);
  });

  it("adds this week's rated done sessions, each session once", () => {
    const log = [{ date: "2026-12-12", session_id: "strength_long", difficulty: "hard" }];
    const week = plan([
      { session_id: "strength_long", slot: "evening", status: "done", feedback_summary: "hard" },
      { session_id: "core", slot: "lunch", status: "done", exercise_feedback: { plank: "ok" } },
      { session_id: "tech", slot: "morning", status: "done" }, // done, not rated
      { session_id: "pe", slot: "morning", status: "planned", feedback_summary: "ok" },
    ]);
    expect(ratedSessionCount(log, week)).toBe(2);
  });

  it("no state yet, no plan → 0", () => {
    expect(ratedSessionCount(undefined, undefined)).toBe(0);
    expect(ratedSessionCount({ not: "a list" }, null)).toBe(0);
  });
});

describe("showFeedbackEdu", () => {
  it("after a done session, until dismissed", () => {
    expect(showFeedbackEdu({ hasDoneSession: true, dismissed: false, ratedCount: 0 })).toBe(true);
    expect(showFeedbackEdu({ hasDoneSession: false, dismissed: false, ratedCount: 0 })).toBe(false);
    expect(showFeedbackEdu({ hasDoneSession: true, dismissed: true, ratedCount: 0 })).toBe(false);
  });

  it("a long-time user on a new device (dismissal not on this device) does not see it", () => {
    expect(showFeedbackEdu({ hasDoneSession: true, dismissed: false, ratedCount: 7 })).toBe(false);
    expect(showFeedbackEdu({ hasDoneSession: true, dismissed: false, ratedCount: FEEDBACK_EDU_HIDE_AFTER })).toBe(false);
    expect(showFeedbackEdu({ hasDoneSession: true, dismissed: false, ratedCount: FEEDBACK_EDU_HIDE_AFTER - 1 })).toBe(true);
  });
});

describe("slotLabel", () => {
  it("lunch is capitalised like its neighbours", () => {
    expect(["morning", "lunch", "afternoon", "evening"].map(slotLabel)).toEqual(["Morning", "Lunch", "Afternoon", "Evening"]);
  });
  it("an unknown slot is capitalised, never raw; nothing for no slot", () => {
    expect(slotLabel("late_night")).toBe("Late night");
    expect(slotLabel(null)).toBe("");
    expect(slotLabel(undefined)).toBe("");
  });
});

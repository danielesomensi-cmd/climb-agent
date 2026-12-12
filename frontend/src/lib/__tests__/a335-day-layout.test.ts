/**
 * A335 (D289-3 c, d) — the past-day collapse rule and its one-line summary,
 * the highlighted row, and the ?date= focus of /week.
 */
import { describe, it, expect } from "vitest";
import {
  isDayCollapsed,
  isPastDay,
  nextActionableIndex,
  pastDaySummary,
  weekFocusStep,
} from "@/lib/day-layout";
import type { DayPlan, SessionSlot } from "@/lib/types";

const TODAY = "2026-12-12";

function s(over: Partial<SessionSlot> = {}): SessionSlot {
  return { session_id: "strength_long", location: "gym", slot: "evening", status: "planned", ...over } as SessionSlot;
}
const day = (over: Partial<DayPlan>): DayPlan => ({ date: "2026-12-08", weekday: "tuesday", sessions: [], ...over }) as DayPlan;

describe("collapse rule", () => {
  it("days before today fold; today and the days ahead stay open", () => {
    expect(isPastDay("2026-12-11", TODAY)).toBe(true);
    expect(isPastDay(TODAY, TODAY)).toBe(false);
    expect(isPastDay("2026-12-13", TODAY)).toBe(false);
    expect(isDayCollapsed("2026-12-11", TODAY, {})).toBe(true);
    expect(isDayCollapsed(TODAY, TODAY, {})).toBe(false);
    expect(isDayCollapsed("2026-12-14", TODAY, {})).toBe(false);
  });

  it("a past day the athlete opened stays open (until folded again)", () => {
    expect(isDayCollapsed("2026-12-11", TODAY, { "2026-12-11": true })).toBe(false);
    expect(isDayCollapsed("2026-12-11", TODAY, { "2026-12-11": false })).toBe(true);
  });
});

describe("nextActionableIndex — the one highlighted row", () => {
  it("today's first session not done or skipped", () => {
    expect(nextActionableIndex([s({ status: "done" }), s({ status: "planned" }), s({ status: "planned" })], true)).toBe(1);
  });
  it("none once today is closed, and none on any other day", () => {
    expect(nextActionableIndex([s({ status: "done" }), s({ status: "skipped" })], true)).toBe(-1);
    expect(nextActionableIndex([s({ status: "planned" })], false)).toBe(-1);
  });
});

describe("pastDaySummary — weekday date · status · sessions", () => {
  it("done: names with the measured minutes", () => {
    const sum = pastDaySummary(day({
      sessions: [
        s({ status: "done", session_duration_seconds: 62 * 60, resolved: { session: { session_name: "Strength Long" } } }),
        s({ slot: "lunch", status: "done", is_custom: true, name: "Casa — core" }),
      ],
    }));
    expect(sum.label).toBe("Tue 8 Dec");
    expect(sum.status).toBe("done");
    expect(sum.statusLabel).toBe("Done");
    expect(sum.items).toEqual(["Strength Long 62 min", "Casa — core"]);
  });

  it("a wall clock left running overnight is not a duration (A325)", () => {
    const sum = pastDaySummary(day({ sessions: [s({ status: "done", session_duration_seconds: 9 * 3600 })] }));
    expect(sum.items).toEqual(["Strength Long"]);
  });

  it("partial, skipped (named after the skipped session, B407), not logged, rest", () => {
    const skipStub = s({
      session_id: "regeneration_easy", status: "skipped",
      skipped_original: s({ session_id: "technique_focus_gym", resolved: { session: { session_name: "Technique Focus" } } }),
    });
    const partial = pastDaySummary(day({ sessions: [s({ status: "done" }), skipStub] }));
    expect(partial.status).toBe("partial");
    expect(partial.statusLabel).toBe("1/2 done");
    expect(partial.items[1]).toBe("Technique Focus");

    expect(pastDaySummary(day({ sessions: [skipStub] })).statusLabel).toBe("Skipped");
    expect(pastDaySummary(day({ sessions: [s()] })).statusLabel).toBe("Not logged");
    const rest = pastDaySummary(day({}));
    expect(rest.status).toBe("rest");
    expect(rest.items).toEqual([]);
  });

  it("outdoor, other activities and free sessions count", () => {
    const sum = pastDaySummary(
      day({
        outdoor_spot_name: "Arco", outdoor_session_status: "done",
        other_activities: [{ slot: "morning", name: "Run", status: "completed", duration_minutes: 40 }],
      }),
      { outdoorMinutes: 180, freeSessions: [{ surface: "gym_boulder", duration_minutes: 50 }] },
    );
    expect(sum.status).toBe("done");
    expect(sum.items).toEqual(["Outdoor: Arco 180 min", "Run 40 min", "Free session 50 min"]);
  });
});

describe("weekFocusStep — /week?date=", () => {
  const days = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"].map((date) => ({ date }));
  const base = { days, weekNum: 0, serverWeekNum: 14, totalWeeks: 16 };

  it("a day of the week shown → scroll to it", () => {
    expect(weekFocusStep({ ...base, focusDate: "2026-12-13" })).toEqual({ kind: "scroll" });
  });

  it("tomorrow in the next week (from Sunday) → one step forward", () => {
    expect(weekFocusStep({ ...base, focusDate: "2026-12-14" })).toEqual({ kind: "go", weekNum: 15 });
  });

  it("the day just before the week → one step back", () => {
    expect(weekFocusStep({ ...base, focusDate: "2026-12-06" })).toEqual({ kind: "go", weekNum: 13 });
  });

  it("nothing further than the adjacent week, past the macrocycle, or twice", () => {
    expect(weekFocusStep({ ...base, focusDate: "2026-12-30" })).toEqual({ kind: "none" });
    expect(weekFocusStep({ ...base, focusDate: "2026-12-14", serverWeekNum: 16 })).toEqual({ kind: "none" });
    expect(weekFocusStep({ ...base, focusDate: "2026-12-21", weekNum: 15 })).toEqual({ kind: "none" });
    expect(weekFocusStep({ ...base, focusDate: "not-a-date" })).toEqual({ kind: "none" });
  });
});

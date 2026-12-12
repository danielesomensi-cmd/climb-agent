/**
 * B422 (D289 U3) — one weekly load. Today read «Load 294 / 535» while the
 * weekly report read «Total Load 191» for the same week: the progress bar
 * summed `session_load_score ?? estimated_load_score` off the slot. The number
 * is now the server's `load_done` (report_engine.week_done_load); the browser
 * sums it only until the next GET, with a mirror pinned to the Python test's
 * own fixture.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "fs";
import path from "path";
import { effectiveSessionLoad, planDoneLoad, weekDoneLoad } from "@/lib/week-load";
import type { LoadDone, SessionSlot, WeekPlan } from "@/lib/types";

const FIXTURE = JSON.parse(
  readFileSync(
    path.resolve(__dirname, "../../../../backend/tests/fixtures/b422_done_load_week.json"),
    "utf8",
  ),
) as { week_plan: WeekPlan; expected: { sessions: number; other_activities: number } };

const slot = (over: Partial<SessionSlot> & Record<string, unknown>): SessionSlot =>
  ({ session_id: "x", location: "gym", slot: "evening", ...over }) as SessionSlot;

describe("effectiveSessionLoad — mirror of load_score.effective_session_load", () => {
  it("actual first, 0 included (every exercise skipped)", () => {
    expect(effectiveSessionLoad(slot({ session_load_actual: 31, resolved: { session_load_score: 54 } }))).toBe(31);
    expect(effectiveSessionLoad(slot({ session_load_actual: 0, estimated_load_score: 40 }))).toBe(0);
  });

  it("then the prescribed score on the resolved payload — the field the old bar never found", () => {
    expect(effectiveSessionLoad(slot({ estimated_load_score: 80, resolved: { session_load_score: 47 } }))).toBe(47);
  });

  it("a prescribed 0 (failed resolution) falls through to the estimate", () => {
    expect(effectiveSessionLoad(slot({ estimated_load_score: 60, resolved: { session_load_score: 0 } }))).toBe(60);
  });

  it("no number at all → 0", () => {
    expect(effectiveSessionLoad(slot({ resolved: null }))).toBe(0);
    expect(effectiveSessionLoad(undefined)).toBe(0);
  });
});

describe("planDoneLoad — the Python fixture's numbers", () => {
  it("done sessions + other activities, as week_done_load counts them", () => {
    expect(planDoneLoad(FIXTURE.week_plan)).toEqual(FIXTURE.expected);
  });
});

function plan(revision: number): WeekPlan {
  return { ...FIXTURE.week_plan, plan_revision: revision };
}

const LOAD_DONE: LoadDone = {
  total: 263.5,
  sessions: 205,
  other_activities: 21,
  outdoor: 25,
  free_sessions: 12.5,
  plan_revision: 4,
};

describe("weekDoneLoad", () => {
  it("serves the server's number when it was computed on this plan", () => {
    const local = { freeSessions: [{ load_score: 999, finished_at: "x" }], outdoorLoad: 999 };
    expect(weekDoneLoad(plan(4), LOAD_DONE, local)).toEqual({ value: 264, source: "server" });
  });

  it("the plan moved (a tap since the GET): plan part summed here, outdoor + free from the server", () => {
    const moved = plan(5);
    const p = planDoneLoad(moved);
    expect(weekDoneLoad(moved, LOAD_DONE)).toEqual({
      value: Math.round(p.sessions + p.other_activities + 25 + 12.5),
      source: "server_plan_moved",
    });
  });

  it("a mark-done after the GET moves the number at once", () => {
    const moved = structuredClone(plan(5)) as WeekPlan;
    const planned = moved.weeks[0].days[2].sessions[1];
    planned.status = "done"; // prehab: prescribed 15 on resolved
    const before = weekDoneLoad(plan(5), LOAD_DONE).value;
    expect(weekDoneLoad(moved, LOAD_DONE).value).toBe(before + 15);
  });

  it("no load_done (a week cached before B422): local sum, finished free sessions only", () => {
    const local = {
      freeSessions: [
        { load_score: 12.5, finished_at: "2026-12-09T20:00:00" },
        { load_score: null, finished_at: null },
        { load_score: 30, finished_at: null },
      ],
      outdoorLoad: 25,
    };
    expect(weekDoneLoad(plan(4), undefined, local)).toEqual({
      value: Math.round(191 + 21 + 12.5 + 25),
      source: "local",
    });
  });

  it("the old bar's reading of the same plan was the estimate on every done session", () => {
    // What the bar summed before B422 (slot.session_load_score ?? estimate):
    const days = FIXTURE.week_plan.weeks[0].days;
    const old = days
      .flatMap((d) => d.sessions)
      .filter((s) => s.status === "done")
      .reduce((sum, s) => sum + ((s.session_load_score as number | undefined) ?? s.estimated_load_score ?? 0), 0);
    expect(old).not.toBe(FIXTURE.expected.sessions);
    expect(planDoneLoad(FIXTURE.week_plan).sessions).toBe(FIXTURE.expected.sessions);
  });
});

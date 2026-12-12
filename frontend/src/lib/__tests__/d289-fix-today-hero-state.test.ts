/**
 * D289-fix (F6) — the rest-day hero after the week's last session.
 *
 * `empty_week` («No sessions planned this week / Review availability») fired
 * whenever no session was left AFTER today: a Sunday rest after Saturday's
 * session told the athlete their availability was too tight, next to the new
 * «Tomorrow» card. Now it is only for a week with no session at all.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { todayHeroState, weekHasSessions } from "@/lib/today-hero-state";
import type { DayPlan, SessionSlot, WeekPlan } from "@/lib/types";
import { stripComments } from "./helpers/source-scan";

const s = (status: SessionSlot["status"] = "done"): SessionSlot =>
  ({ session_id: "strength_long", location: "gym", slot: "evening", status }) as SessionSlot;
const day = (date: string, sessions: SessionSlot[] = [], extra: Partial<DayPlan> = {}): DayPlan =>
  ({ date, weekday: "x", sessions, ...extra }) as DayPlan;
const plan = (...days: DayPlan[]): WeekPlan => ({ weeks: [{ days }] }) as WeekPlan;

const args = (weekPlan: WeekPlan, dayPlan: DayPlan | undefined) => ({
  isViewingToday: true,
  weekPlan,
  isPreStart: false,
  dayPlan,
  hasNonEngineContent: false,
});

describe("todayHeroState", () => {
  it("Sunday rest after the week's last session → offday, not empty_week", () => {
    const sun = day("2026-12-13");
    const p = plan(day("2026-12-07", [s()]), day("2026-12-12", [s()]), sun);
    expect(todayHeroState(args(p, sun))).toBe("offday");
  });

  it("rest day with a session still ahead → offday (as before)", () => {
    const wed = day("2026-12-09");
    expect(todayHeroState(args(plan(wed, day("2026-12-10", [s("planned")])), wed))).toBe("offday");
  });

  it("a week with no session at all → empty_week", () => {
    const wed = day("2026-12-09");
    expect(todayHeroState(args(plan(day("2026-12-07"), wed, day("2026-12-13")), wed))).toBe("empty_week");
    // A day missing from the plan, same answer.
    expect(todayHeroState(args(plan(day("2026-12-07")), undefined))).toBe("empty_week");
  });

  it("an outdoor day counts as planned", () => {
    expect(weekHasSessions(plan(day("2026-12-12", [], { outdoor_spot_name: "Arco" })))).toBe(true);
  });

  it("sessions today, non-engine content, pre-start, another day: as before", () => {
    const today = day("2026-12-09", [s("planned")]);
    expect(todayHeroState(args(plan(today), today))).toBeNull();
    const rest = day("2026-12-09");
    expect(todayHeroState({ ...args(plan(rest), rest), hasNonEngineContent: true })).toBeNull();
    expect(todayHeroState({ ...args(plan(rest), rest), isPreStart: true })).toBe("pre_start");
    expect(todayHeroState({ ...args(plan(rest), rest), isViewingToday: false })).toBeNull();
  });
});

describe("/today wiring", () => {
  it("the page asks todayHeroState, no more «no next training day» rule", () => {
    const today = stripComments(readFileSync(join(process.cwd(), "src", "app/(main)/today/page.tsx"), "utf8"));
    expect(today).toMatch(/const heroState = todayHeroState\(\{/);
    expect(today).not.toMatch(/nextTrainingDay \? "offday" : "empty_week"/);
  });
});

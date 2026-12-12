/**
 * A335 (D289-3 e) — on /week each alert is said once: inline on its session
 * card, or (no session card carries it) in the week card. Mirror of what
 * A308 did on /today with alertsOffSessions.
 */
import { describe, it, expect } from "vitest";
import { alertsForSession, sessionAlertsOfDay, splitWeekAlerts } from "@/lib/week-alerts";
import type { GuardWarning, WeekPlan } from "@/lib/types";

const g = (over: Partial<GuardWarning>): GuardWarning =>
  ({ code: "hard_back_to_back", severity: "warning", message: "m", with: [], ...over }) as GuardWarning;

const plan = {
  weeks: [{
    days: [
      { date: "2026-12-12", weekday: "saturday", sessions: [
        { session_id: "custom_cs_51b1b0cf", slot: "morning", location: "home", status: "done" },
      ] },
      { date: "2026-12-13", weekday: "sunday", sessions: [
        { session_id: "boulder_forest", slot: "evening", location: "gym", status: "planned" },
        { session_id: "core_lunch", slot: "lunch", location: "home", status: "planned" },
      ] },
      { date: "2026-12-14", weekday: "monday", sessions: [] },
    ],
  }],
  secondary_warnings: [
    { date: "2026-12-13", slot: "lunch", session_id: "core_lunch", focus: "legs", code: "legs_before_limit", with: [] },
  ],
} as unknown as WeekPlan;

const onSession = g({ code: "finger_gap", date: "2026-12-13", slot: "evening", session_id: "boulder_forest" });
const onDoneSession = g({ code: "hard_back_to_back", date: "2026-12-12", slot: "morning", session_id: "custom_cs_51b1b0cf" });
const onEmptyDay = g({ code: "pre_trip", date: "2026-12-14", slot: null, session_id: null });
const dayWide = g({ code: "post_outdoor", date: "2026-12-13", slot: null, session_id: null });

describe("splitWeekAlerts", () => {
  it("alerts shown on a session card stay inline only; the rest go to the week card", () => {
    const { onSessions, offSessions } = splitWeekAlerts([onSession, onDoneSession, onEmptyDay], plan);
    expect(onSessions.map((a) => a.code).sort()).toEqual(["finger_gap", "legs_before_limit"]);
    // A done session shows no alert inline (alertsForSession), and a day with
    // no session has no card to carry it: both are listed once in the card.
    expect(offSessions.map((a) => a.code).sort()).toEqual(["hard_back_to_back", "pre_trip"]);
  });

  it("every alert lands in exactly one of the two lists", () => {
    const all = [onSession, onDoneSession, onEmptyDay, dayWide];
    const { onSessions, offSessions } = splitWeekAlerts(all, plan);
    // 4 guards + 1 lunch rule
    expect(onSessions.length + offSessions.length).toBe(5);
    const keys = [...onSessions, ...offSessions].map((a) => `${a.code}|${a.date}|${a.slot}`);
    expect(new Set(keys).size).toBe(keys.length);
  });

  it("nothing to split without alerts or a plan", () => {
    expect(splitWeekAlerts(null, null)).toEqual({ onSessions: [], offSessions: [] });
  });
});

describe("sessionAlertsOfDay", () => {
  it("a day-wide alert matches every session of its day but counts once", () => {
    const perSession = plan.weeks[0].days[1].sessions.map((s) => alertsForSession([dayWide], plan, "2026-12-13", s).length);
    // evening: the day-wide one; lunch: the day-wide one + its lunch rule
    expect(perSession).toEqual([1, 2]);
    const ofDay = sessionAlertsOfDay([dayWide, onSession], plan, "2026-12-13");
    expect(ofDay.map((a) => a.code).sort()).toEqual(["finger_gap", "legs_before_limit", "post_outdoor"]);
  });

  it("a logged day has none inline", () => {
    expect(sessionAlertsOfDay([onDoneSession], plan, "2026-12-12")).toEqual([]);
  });
});

/**
 * A335 (D289-3 a) — the «Tomorrow» card on /today: when it shows, which week
 * tomorrow is read from (the week boundary on Sunday), and that a copy which
 * is not fresh, or a week that does not hold tomorrow, never shows anything.
 */
import { describe, it, expect } from "vitest";
import {
  NEXT_WEEK_MAX_AGE_MS,
  dayHasOpenWork,
  nextWeekNum,
  nextWeekUsable,
  pickTomorrow,
  tomorrowCardVisible,
  tomorrowOf,
  tomorrowSource,
  tomorrowSummary,
  weekHrefFor,
} from "@/lib/tomorrow";
import type { DayPlan, GuardWarning, KeyStatus, SessionSlot, WeekPlan } from "@/lib/types";

const WEEK_A = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"];
const WEEK_B = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20"];

function session(over: Partial<SessionSlot> = {}): SessionSlot {
  return { session_id: "strength_long", location: "gym", slot: "evening", status: "planned", ...over } as SessionSlot;
}

function week(dates: string[], byDate: Record<string, Partial<DayPlan>> = {}): WeekPlan {
  return {
    weeks: [{ days: dates.map((date) => ({ date, weekday: "x", sessions: [], ...byDate[date] })) }],
  } as unknown as WeekPlan;
}

const day = (over: Partial<DayPlan>): DayPlan => ({ date: "2026-12-12", weekday: "saturday", sessions: [], ...over }) as DayPlan;

describe("dayHasOpenWork — is today closed?", () => {
  it("open while a session is planned; closed once every session is done or skipped", () => {
    expect(dayHasOpenWork(day({ sessions: [session({ status: "done" }), session({ status: "planned", slot: "lunch" })] }))).toBe(true);
    expect(dayHasOpenWork(day({ sessions: [session({ status: "done" }), session({ status: "skipped", slot: "lunch" })] }))).toBe(false);
  });

  it("a rest day is closed", () => {
    expect(dayHasOpenWork(day({}))).toBe(false);
  });

  it("an other activity not completed, or an outdoor day not logged, keeps it open", () => {
    expect(dayHasOpenWork(day({ other_activities: [{ slot: "evening", name: "Yoga" }] }))).toBe(true);
    expect(dayHasOpenWork(day({ other_activities: [{ slot: "evening", name: "Yoga", status: "completed" }] }))).toBe(false);
    expect(dayHasOpenWork(day({ outdoor_spot_name: "Arco", outdoor_session_status: "planned" }))).toBe(true);
    expect(dayHasOpenWork(day({ outdoor_spot_name: "Arco", outdoor_session_status: "done" }))).toBe(false);
    expect(dayHasOpenWork(day({ outdoor_slot: true }))).toBe(true);
  });
});

describe("tomorrowCardVisible", () => {
  const closed = day({ sessions: [session({ status: "done" })] });
  const base = { isViewingToday: true, isPaused: false, heroState: null as null, today: closed };

  it("shows on the live day once it is closed", () => {
    expect(tomorrowCardVisible(base)).toBe(true);
  });

  it("shows on a rest day (the hero says rest, the card says what comes next)", () => {
    expect(tomorrowCardVisible({ ...base, heroState: "offday" as never, today: day({}) })).toBe(true);
  });

  it("never while today has work left, for another date, paused, or before the plan starts", () => {
    expect(tomorrowCardVisible({ ...base, today: day({ sessions: [session()] }) })).toBe(false);
    expect(tomorrowCardVisible({ ...base, isViewingToday: false })).toBe(false);
    expect(tomorrowCardVisible({ ...base, isPaused: true })).toBe(false);
    expect(tomorrowCardVisible({ ...base, heroState: "pre_start" as never })).toBe(false);
    expect(tomorrowCardVisible({ ...base, today: undefined })).toBe(false);
  });
});

describe("tomorrowSource — the week boundary", () => {
  it("tomorrow in the loaded week → current", () => {
    expect(tomorrowOf("2026-12-12")).toBe("2026-12-13");
    expect(tomorrowSource("2026-12-12", week(WEEK_A))).toBe("current");
  });

  it("today is the last day of the week (Sunday) → next", () => {
    expect(tomorrowSource("2026-12-13", week(WEEK_A))).toBe("next");
  });

  it("month and year boundaries stay on the local calendar", () => {
    expect(tomorrowOf("2026-12-31")).toBe("2027-01-01");
    expect(tomorrowOf("2027-02-28")).toBe("2027-03-01");
  });

  it("nothing readable otherwise (no plan, a week that is not today's)", () => {
    expect(tomorrowSource("2026-12-13", null)).toBeNull();
    expect(tomorrowSource("2026-12-02", week(WEEK_A))).toBeNull();
  });
});

describe("nextWeekNum", () => {
  it("n + 1 inside the macrocycle, null past its end", () => {
    expect(nextWeekNum(5, 12)).toBe(6);
    expect(nextWeekNum(12, 12)).toBeNull();
    expect(nextWeekNum(5, undefined)).toBe(6);
    expect(nextWeekNum(undefined, 12)).toBeNull();
    expect(nextWeekNum(0, 12)).toBeNull();
  });
});

describe("nextWeekUsable — never a stale copy", () => {
  const now = 1_800_000_000_000;

  it("a copy fetched recently is used", () => {
    expect(nextWeekUsable({ data: {}, isError: false, dataUpdatedAt: now - 30_000 }, now)).toBe(true);
  });

  it("an old persisted copy (offline, Clerk not up, refetch in flight) is not", () => {
    expect(nextWeekUsable({ data: {}, isError: false, dataUpdatedAt: now - NEXT_WEEK_MAX_AGE_MS - 1 }, now)).toBe(false);
    expect(nextWeekUsable({ data: {}, isError: false, dataUpdatedAt: 0 }, now)).toBe(false);
  });

  it("a failed refetch or no data hides the card", () => {
    expect(nextWeekUsable({ data: {}, isError: true, dataUpdatedAt: now }, now)).toBe(false);
    expect(nextWeekUsable({ data: undefined, isError: false, dataUpdatedAt: now }, now)).toBe(false);
  });
});

describe("pickTomorrow — matched by date, from the week that holds it", () => {
  const current = { week_plan: week(WEEK_A, { "2026-12-13": { sessions: [session({ session_id: "boulder_forest" })] } }) };
  const next = { week_plan: week(WEEK_B, { "2026-12-14": { sessions: [session({ session_id: "finger_max" })] } }) };

  it("Saturday → Sunday from the current week", () => {
    const p = pickTomorrow("2026-12-12", current, null);
    expect(p?.day.date).toBe("2026-12-13");
    expect(p?.day.sessions[0].session_id).toBe("boulder_forest");
  });

  it("Sunday → Monday from the next week's response", () => {
    const p = pickTomorrow("2026-12-13", null, next);
    expect(p?.day.date).toBe("2026-12-14");
    expect(p?.day.sessions[0].session_id).toBe("finger_max");
  });

  it("Sunday without the next week (not loaded / not fresh) → nothing, never another day", () => {
    expect(pickTomorrow("2026-12-13", current, null)).toBeNull();
  });

  it("a 'next week' that does not hold tomorrow is ignored", () => {
    const wrong = { week_plan: week(WEEK_A) };
    expect(pickTomorrow("2026-12-13", null, wrong)).toBeNull();
  });
});

describe("tomorrowSummary — what the card says", () => {
  const keyStatus = {
    sessions: [{ date: "2026-12-13", slot: "evening", role: "key", keys: ["technique"], status: "planned" }],
  } as unknown as KeyStatus;
  const guard = {
    code: "hard_back_to_back", severity: "warning", date: "2026-12-13", slot: "evening",
    session_id: "boulder_forest", message: "back-to-back", with: [],
  } as unknown as GuardWarning;
  const plan = week(WEEK_A, {
    "2026-12-13": {
      sessions: [
        session({
          session_id: "boulder_forest", slot: "evening", gym_id: "bf",
          resolved: { session: { session_name: "Boulder Forest", target_duration_min: 84 } },
        }),
        session({ session_id: "custom_cs_1", slot: "lunch", location: "home", is_custom: true, name: "Casa — core", target_duration_min: 30 }),
      ],
    },
  });

  it("names, slot order, place, ~minutes, key badge and the alert count", () => {
    const pick = pickTomorrow("2026-12-12", { week_plan: plan, key_status: keyStatus, guard_warnings: [guard] }, null)!;
    const s = tomorrowSummary(pick, [{ gym_id: "bf", name: "Boulder Forest Gym", equipment: [] }]);
    expect(s.rest).toBe(false);
    expect(s.alerts).toBe(1);
    expect(s.items.map((i) => i.name)).toEqual(["Casa — core", "Boulder Forest"]);
    expect(s.items[0]).toMatchObject({ slot: "lunch", location: "Home", minutes: 30, key: false });
    expect(s.items[1]).toMatchObject({ slot: "evening", location: "Boulder Forest Gym", minutes: 84, key: true });
  });

  it("an outdoor day and an other activity are listed; nothing at all is a rest day", () => {
    const outdoor = week(WEEK_A, {
      "2026-12-13": { outdoor_spot_name: "Arco", other_activities: [{ slot: "morning", name: "Run", duration_minutes: 40 }] },
    });
    const s = tomorrowSummary(pickTomorrow("2026-12-12", { week_plan: outdoor }, null)!);
    expect(s.items.map((i) => [i.kind, i.name])).toEqual([["activity", "Run"], ["outdoor", "Arco"]]);
    const rest = tomorrowSummary(pickTomorrow("2026-12-12", { week_plan: week(WEEK_A) }, null)!);
    expect(rest.rest).toBe(true);
    expect(rest.alerts).toBe(0);
  });

  it("the link focuses /week on that day", () => {
    expect(weekHrefFor("2026-12-14")).toBe("/week?date=2026-12-14");
  });
});

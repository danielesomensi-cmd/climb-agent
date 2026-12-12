/**
 * A335 (D289-3 a) — the «Tomorrow» card on /today. Pure, no React.
 *
 * Once today has nothing left to do (every session done or skipped, or a rest
 * day), everything below the day card asked nothing of the athlete. What is
 * useful in the evening is what comes next: tomorrow's sessions, slot, place,
 * ~minutes, the key badge and how many alerts the day carries.
 *
 * Tomorrow is read from the week that holds it: the current week, or — on the
 * last day of the week — the next one (`GET /api/week/{n+1}`, the same query
 * key /week uses). A copy that is not this session's (an old persisted one, a
 * failed refetch) is never shown: the card hides instead.
 */
import type { DayPlan, GuardWarning, KeyStatus, WeekPlan } from "@/lib/types";
import { findDay } from "@/lib/day-slots";
import { shiftISODate } from "@/lib/dates";
import { sessionEstimatedMinutes } from "@/lib/feedback-items";
import { keyRoleFor } from "@/lib/key-sessions";
import { normalizeOtherActivities } from "@/lib/other-activity";
import { sessionLocationLabel, sessionTitle, shownSession, type GymRef } from "@/lib/session-title";
import { weekAlerts } from "@/lib/week-alerts";

const finalized = (status: string | undefined) => status === "done" || status === "skipped";

/**
 * Is anything still to do on this day? A planned session, an other activity
 * not completed, an outdoor day not logged. A rest day has nothing.
 */
export function dayHasOpenWork(day: DayPlan): boolean {
  if ((day.sessions ?? []).some((s) => !finalized(s.status))) return true;
  if (normalizeOtherActivities(day).some((a) => a.status !== "completed")) return true;
  if ((day.outdoor_spot_name || day.outdoor_slot) && day.outdoor_session_status !== "done") return true;
  return false;
}

/** When /today shows the card: the live day, closed (or rest), plan running. */
export function tomorrowCardVisible(args: {
  isViewingToday: boolean;
  isPaused: boolean;
  heroState: "pre_start" | "offday" | "empty_week" | null;
  today: DayPlan | null | undefined;
}): boolean {
  if (!args.isViewingToday || args.isPaused) return false;
  if (args.heroState === "pre_start") return false;
  if (!args.today) return false;
  return !dayHasOpenWork(args.today);
}

/** The day after `today` (local calendar, no timezone shift). */
export function tomorrowOf(today: string): string {
  return shiftISODate(today, 1);
}

function planDates(plan: WeekPlan | null | undefined): string[] {
  return (plan?.weeks ?? []).flatMap((w) => (w.days ?? []).map((d) => d.date)).sort();
}

/**
 * Where tomorrow lives: in the week already loaded ("current"), right after
 * it ("next": today is the last day of the week), or nowhere we can read.
 */
export function tomorrowSource(
  today: string,
  current: WeekPlan | null | undefined,
): "current" | "next" | null {
  const tomorrow = tomorrowOf(today);
  if (current && findDay(current, tomorrow)) return "current";
  const dates = planDates(current);
  const last = dates[dates.length - 1];
  if (last && last === today) return "next";
  return null;
}

/** The next week's number, or null past the end of the macrocycle. */
export function nextWeekNum(currentWeekNum: number | null | undefined, totalWeeks: number | null | undefined): number | null {
  if (currentWeekNum == null || !Number.isFinite(currentWeekNum) || currentWeekNum < 1) return null;
  if (totalWeeks && totalWeeks > 0 && currentWeekNum >= totalWeeks) return null;
  return currentWeekNum + 1;
}

/** A next-week copy older than this is not shown (the refetch replaces it). */
export const NEXT_WEEK_MAX_AGE_MS = 60 * 60_000;

/**
 * Can the card read the next week's cached response? Only a copy fetched
 * recently and not followed by a failed refetch: an old persisted one (days
 * old, offline, Clerk not up) hides the card until the fresh one lands.
 */
export function nextWeekUsable(
  q: { data?: unknown; isError?: boolean; dataUpdatedAt?: number },
  now: number = Date.now(),
): boolean {
  if (!q.data || q.isError) return false;
  const at = q.dataUpdatedAt ?? 0;
  return at > 0 && now - at <= NEXT_WEEK_MAX_AGE_MS;
}

/** The week response pieces the card reads. */
export interface WeekSlice {
  week_plan?: WeekPlan | null;
  key_status?: KeyStatus | null;
  guard_warnings?: GuardWarning[] | null;
}

export interface TomorrowPick {
  day: DayPlan;
  plan: WeekPlan;
  keyStatus: KeyStatus | null;
  guardWarnings: GuardWarning[] | null;
}

/**
 * Tomorrow's day and the week it belongs to. Always matched by date: a week
 * that does not hold tomorrow gives null, never another day.
 */
export function pickTomorrow(
  today: string,
  current: WeekSlice | null | undefined,
  next: WeekSlice | null | undefined,
): TomorrowPick | null {
  const tomorrow = tomorrowOf(today);
  for (const src of [current, next]) {
    const plan = src?.week_plan;
    if (!plan) continue;
    const day = findDay(plan, tomorrow);
    if (day) {
      return { day, plan, keyStatus: src?.key_status ?? null, guardWarnings: src?.guard_warnings ?? null };
    }
  }
  return null;
}

export interface TomorrowItem {
  kind: "session" | "outdoor" | "activity";
  name: string;
  slot: string | null;
  location: string | null;
  minutes?: number;
  key: boolean;
}

export interface TomorrowSummary {
  date: string;
  items: TomorrowItem[];
  /** Alerts of the day (recovery guards + lunch rules), each counted once. */
  alerts: number;
  rest: boolean;
}

const SLOT_ORDER: Record<string, number> = { morning: 0, lunch: 1, afternoon: 2, evening: 3 };

/** What the card says about tomorrow. */
export function tomorrowSummary(pick: TomorrowPick, gyms?: GymRef[]): TomorrowSummary {
  const { day, plan, keyStatus, guardWarnings } = pick;
  const items: TomorrowItem[] = [];
  for (const raw of day.sessions ?? []) {
    const s = shownSession(raw);
    const role = keyRoleFor(keyStatus, day.date, raw.slot);
    items.push({
      kind: "session",
      name: sessionTitle(s),
      slot: raw.slot ?? null,
      location: sessionLocationLabel(s, gyms),
      minutes: sessionEstimatedMinutes(s),
      key: role?.role === "key",
    });
  }
  if (day.outdoor_spot_name || day.outdoor_slot) {
    items.push({
      kind: "outdoor",
      name: day.outdoor_spot_name ? day.outdoor_spot_name : "Outdoor day",
      slot: null,
      location: day.outdoor_spot_name ? "Outdoor" : null,
      key: false,
    });
  }
  for (const a of normalizeOtherActivities(day)) {
    items.push({
      kind: "activity",
      name: a.name ?? "Other activity",
      slot: a.slot ?? null,
      location: null,
      minutes: a.duration_minutes,
      key: false,
    });
  }
  items.sort((x, y) => (SLOT_ORDER[x.slot ?? ""] ?? 9) - (SLOT_ORDER[y.slot ?? ""] ?? 9));
  return {
    date: day.date,
    items,
    alerts: weekAlerts(guardWarnings, plan, day.date).length,
    rest: items.length === 0,
  };
}

/** /week focused on that day (A335: /week reads `?date=`). */
export function weekHrefFor(date: string): string {
  return `/week?date=${encodeURIComponent(date)}`;
}

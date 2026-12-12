/**
 * A335 (D289-3 c, d) — how the day cards are laid out on /today and /week.
 * Pure, no React.
 *
 * - /week was ~4,700 px tall at 390 px: every day expanded with all its cards.
 *   Days before today now collapse to one line (weekday date · status ·
 *   sessions) that opens on tap; today and the days ahead stay expanded.
 * - Inside a day the sessions are rows split by a divider (they were cards
 *   inside the day card). Only the next thing to do today keeps a highlight.
 */
import type { DayPlan, SessionSlot } from "@/lib/types";
import { normalizeOtherActivities } from "@/lib/other-activity";
import { plausibleDuration } from "@/lib/session-duration";
import { sessionTitle, shownSession } from "@/lib/session-title";
import { shortDay } from "@/lib/key-sessions";
import { shiftISODate } from "@/lib/dates";
import { mondayOf } from "@/lib/week-freshness";

/** A day before today: collapsed on /week until the athlete opens it. */
export function isPastDay(date: string, today: string): boolean {
  return date < today;
}

/** Collapsed unless the athlete opened it (or a link / the grid focused it). */
export function isDayCollapsed(date: string, today: string, opened: Readonly<Record<string, boolean>>): boolean {
  return isPastDay(date, today) && !opened[date];
}

const finalized = (s: Pick<SessionSlot, "status">) => s.status === "done" || s.status === "skipped";

/**
 * The session that gets the highlight: today's first one not done or skipped.
 * -1 on any other day, or when today is closed.
 */
export function nextActionableIndex(sessions: Pick<SessionSlot, "status">[], isToday: boolean): number {
  if (!isToday) return -1;
  return sessions.findIndex((s) => !finalized(s));
}

/**
 * D289-fix — the day-level badge (DayCard header), derived from what the day
 * holds instead of the stored `day.status`, which some writes leave at
 * "planned" on a day whose sessions are all done or skipped. Mirror of the
 * backend `replanner_v1._recompute_day_status`:
 * - every session / logged outdoor day / other activity done → "done";
 * - all skipped → "skipped";
 * - done and skipped only → "done" (the day is closed and something was done);
 * - anything still open → "planned".
 * A day with nothing on it keeps the stored status (rest day).
 */
export function dayBadgeStatus(day: DayPlan): "planned" | "done" | "skipped" {
  const items: (string | null)[] = (day.sessions ?? []).map((s) => s.status ?? null);
  if (day.outdoor_session_status === "done") items.push("done");
  else if (day.outdoor_session_status != null) items.push(null);
  for (const a of normalizeOtherActivities(day)) {
    items.push(a.status === "completed" || (a.status as string | undefined) === "done" ? "done" : null);
  }
  if (items.length === 0) return day.status ?? "planned";
  if (items.every((x) => x === "done")) return "done";
  if (items.every((x) => x === "skipped")) return "skipped";
  if (items.every((x) => x === "done" || x === "skipped")) return "done";
  return "planned";
}

export type PastDayStatus = "done" | "partial" | "skipped" | "not_logged" | "rest";

export interface PastDaySummary {
  /** "Mon 7 Dec" */
  label: string;
  status: PastDayStatus;
  statusLabel: string;
  /** "Strength Long 62 min", "Technique Focus", "Outdoor: Arco 180 min" … */
  items: string[];
}

export interface FreeSessionLike {
  surface?: string;
  duration_minutes?: number;
}

function minutes(seconds: number | null | undefined): number | undefined {
  const s = plausibleDuration(seconds);
  return s && s > 0 ? Math.round(s / 60) : undefined;
}

function withMinutes(name: string, min: number | undefined): string {
  return min && min > 0 ? `${name} ${min} min` : name;
}

/**
 * The one line a collapsed past day shows. Durations only when measured
 * (B217: "Completed" alone is the honest signal otherwise).
 */
export function pastDaySummary(
  day: DayPlan,
  extra: { freeSessions?: FreeSessionLike[]; outdoorMinutes?: number } = {},
): PastDaySummary {
  const items: string[] = [];
  let done = 0;
  let skipped = 0;
  let total = 0;

  for (const raw of day.sessions ?? []) {
    const s = shownSession(raw);
    total++;
    if (raw.status === "done") done++;
    else if (raw.status === "skipped") skipped++;
    items.push(withMinutes(sessionTitle(s), raw.status === "done" ? minutes(raw.session_duration_seconds) : undefined));
  }
  if (day.outdoor_spot_name || day.outdoor_slot) {
    total++;
    const outdoorDone = day.outdoor_session_status === "done";
    if (outdoorDone) done++;
    const name = day.outdoor_spot_name ? `Outdoor: ${day.outdoor_spot_name}` : "Outdoor day";
    items.push(withMinutes(name, outdoorDone ? extra.outdoorMinutes : undefined));
  }
  for (const a of normalizeOtherActivities(day)) {
    total++;
    const completed = a.status === "completed";
    if (completed) done++;
    items.push(withMinutes(a.name ?? "Other activity", completed ? a.duration_minutes : undefined));
  }
  for (const fs of extra.freeSessions ?? []) {
    total++;
    done++;
    items.push(withMinutes("Free session", fs.duration_minutes));
  }

  let status: PastDayStatus;
  let statusLabel: string;
  if (total === 0) {
    status = "rest";
    statusLabel = "Rest";
  } else if (done === total) {
    status = "done";
    statusLabel = "Done";
  } else if (skipped === total) {
    status = "skipped";
    statusLabel = "Skipped";
  } else if (done === 0 && skipped === 0) {
    status = "not_logged";
    statusLabel = "Not logged";
  } else {
    status = "partial";
    statusLabel = `${done}/${total} done`;
  }
  return { label: shortDay(day.date), status, statusLabel, items };
}

export type WeekFocusStep =
  | { kind: "scroll" }
  | { kind: "go"; weekNum: number }
  | { kind: "none" };

/**
 * A335 — `/week?date=YYYY-MM-DD` (the «Tomorrow» card, the pre-start hero):
 * scroll to that day when the week shown holds it; from the current week,
 * one step to the next (or previous) week when the date lies just past it;
 * otherwise nothing (the page stays on today, as before).
 *
 * D289-fix: with `today`, a date before today's week is ignored — the links
 * point forward, so such a date is a stale link (history, a bookmark) and
 * must not reopen last week with a past day unfolded.
 */
export function weekFocusStep(args: {
  focusDate: string;
  days: Pick<DayPlan, "date">[];
  weekNum: number;
  serverWeekNum: number | null | undefined;
  totalWeeks: number;
  today?: string;
}): WeekFocusStep {
  const { focusDate, days, weekNum, serverWeekNum, totalWeeks, today } = args;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(focusDate) || days.length === 0) return { kind: "none" };
  if (today && /^\d{4}-\d{2}-\d{2}$/.test(today) && focusDate < mondayOf(today)) return { kind: "none" };
  if (days.some((d) => d.date === focusDate)) return { kind: "scroll" };
  if (weekNum !== 0 || serverWeekNum == null) return { kind: "none" };
  const dates = days.map((d) => d.date).sort();
  const first = dates[0];
  const last = dates[dates.length - 1];
  // Only the adjacent week: a date further away leaves the page on today.
  if (focusDate > last && focusDate <= shiftISODate(last, 7) && (totalWeeks <= 0 || serverWeekNum < totalWeeks)) {
    return { kind: "go", weekNum: serverWeekNum + 1 };
  }
  if (focusDate < first && focusDate >= shiftISODate(first, -7) && serverWeekNum > 1) {
    return { kind: "go", weekNum: serverWeekNum - 1 };
  }
  return { kind: "none" };
}

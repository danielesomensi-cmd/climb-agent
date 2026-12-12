/**
 * The hero /today shows instead of the day card (A-ACTIVATION-TIMING Day 3).
 * Pure, no React.
 *
 * pre_start   : today < macrocycle.start_date (the plan has not begun)
 * offday      : today has no session, the week has some (before or after)
 * empty_week  : the week has no session at all — availability too tight
 * null        : today has sessions (DayCard), non-engine content (A217:
 *               DayCard too), or it is not the live day
 *
 * D289-fix: `empty_week` asked "no session AFTER today", so a rest day after
 * the week's last session read «No sessions planned this week / Review
 * availability» next to the new «Tomorrow» card. A week that had sessions is
 * a rest day: `offday` (its "Next session" box shows only when one is left
 * this week; the Tomorrow card says what comes next).
 */
import type { DayPlan, WeekPlan } from "@/lib/types";

export type TodayHeroState = "pre_start" | "offday" | "empty_week" | null;

/** Any session (or outdoor day) planned on any day of the week shown. */
export function weekHasSessions(plan: WeekPlan | null | undefined): boolean {
  return (plan?.weeks ?? []).some((w) =>
    (w.days ?? []).some((d) => (d.sessions ?? []).length > 0 || !!d.outdoor_spot_name || !!d.outdoor_slot),
  );
}

export function todayHeroState(args: {
  isViewingToday: boolean;
  weekPlan: WeekPlan | null | undefined;
  isPreStart: boolean;
  dayPlan: DayPlan | null | undefined;
  hasNonEngineContent: boolean;
}): TodayHeroState {
  if (!args.isViewingToday || !args.weekPlan) return null;
  if (args.isPreStart) return "pre_start";
  const dayEmpty = !args.dayPlan || (args.dayPlan.sessions ?? []).length === 0;
  if (!dayEmpty) return null; // DayCard handles it
  if (args.hasNonEngineContent) return null; // A217: defer to DayCard for non-engine days
  return weekHasSessions(args.weekPlan) ? "offday" : "empty_week";
}

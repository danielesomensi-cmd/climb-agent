/**
 * A335 — structural guards on /today and /week (the pages are too large to
 * render here; the behaviour behind each guard is pinned in the a335-* suites).
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { stripComments } from "./helpers/source-scan";

const read = (rel: string) => stripComments(readFileSync(join(process.cwd(), "src", rel), "utf8"));
const today = read("app/(main)/today/page.tsx");
const week = read("app/(main)/week/page.tsx");

describe("/today — «Tomorrow» card", () => {
  it("sits right under the day card / rest-day hero", () => {
    const hero = today.indexOf("<TodayHeroCTA");
    const card = today.indexOf("<TomorrowCard");
    const fallback = today.indexOf("No sessions on this day");
    expect(hero).toBeGreaterThan(-1);
    expect(card).toBeGreaterThan(hero);
    expect(card).toBeLessThan(fallback);
    expect(today.indexOf("<DayCard")).toBeLessThan(card);
  });

  it("asks for the next week only when tomorrow is in it (B386: no extra GET on a cold open)", () => {
    expect(today).toMatch(/useWeekPlan\(tomorrowWeekNum \?\? 0, authReady && tomorrowWeekNum != null\)/);
    expect(today).toMatch(/tomorrowWhere === "next"/);
    // a next-week copy is used only when fresh
    expect(today).toMatch(/nextWeekUsable\(nextWeekQuery\)/);
  });

  it("the feedback banner goes by the account's rated sessions, not only the device's dismissal", () => {
    expect(today).toMatch(/ratedSessionCount\(stateQuery\.data\?\.feedback_log, weekPlan\)/);
    expect(today).toMatch(/feedbackEduVisible && \(/);
  });
});

describe("/week", () => {
  it("reads ?date= behind a Suspense boundary (prerender-safe)", () => {
    expect(week).toMatch(/useSearchParams\(\)\.get\("date"\)/);
    expect(week).toMatch(/<Suspense[\s\S]*<WeekContent \/>[\s\S]*<\/Suspense>/);
  });

  it("folds the days before today, and keeps A323's re-tap", () => {
    expect(week).toMatch(/isDayCollapsed\(day\.date, today, openedPast\)/);
    expect(week).toMatch(/<PastDayRow/);
    expect(week).toMatch(/useTabReselect\("\/week"/);
  });

  it("says each alert once (inline on its session, the card points to it)", () => {
    expect(week).toMatch(/<WeekAlertsCard guardWarnings=\{guardWarnings\} weekPlan=\{weekPlan\} excludeSessionAlerts \/>/);
  });
});

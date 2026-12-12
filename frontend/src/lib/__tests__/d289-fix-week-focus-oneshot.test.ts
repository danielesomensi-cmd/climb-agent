/**
 * D289-fix (review of A335, F5) — `/week?date=` is one-shot.
 *
 * The param was never cleared: a stale link (history, a bookmark) reopened
 * last week with its Monday unfolded, and while a jump was pending a tap on
 * the Week tab could not get back to the current week (the effect jumped
 * again). Now a date before today's week is ignored, and once the focus is
 * resolved — or the tab is tapped — the param leaves the URL.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { weekFocusStep } from "@/lib/day-layout";
import { stripComments } from "./helpers/source-scan";

const days = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20"].map(
  (date) => ({ date }),
);
const base = { days, weekNum: 0, serverWeekNum: 15, totalWeeks: 16 };

describe("weekFocusStep — a date before today's week is a stale link", () => {
  it("last week's Monday from a link → nothing (no step back, no past day unfolded)", () => {
    expect(weekFocusStep({ ...base, focusDate: "2026-12-07", today: "2026-12-15" })).toEqual({ kind: "none" });
    expect(weekFocusStep({ ...base, focusDate: "2026-12-13", today: "2026-12-15" })).toEqual({ kind: "none" });
  });

  it("today's week (also a day before today) and the next week still work", () => {
    expect(weekFocusStep({ ...base, focusDate: "2026-12-14", today: "2026-12-15" })).toEqual({ kind: "scroll" });
    expect(weekFocusStep({ ...base, focusDate: "2026-12-16", today: "2026-12-15" })).toEqual({ kind: "scroll" });
    expect(weekFocusStep({ ...base, focusDate: "2026-12-21", today: "2026-12-20" })).toEqual({ kind: "go", weekNum: 16 });
  });

  it("without today the A335 behaviour is unchanged", () => {
    expect(weekFocusStep({ ...base, focusDate: "2026-12-13" })).toEqual({ kind: "go", weekNum: 14 });
  });
});

describe("/week wiring", () => {
  const week = stripComments(readFileSync(join(process.cwd(), "src", "app/(main)/week/page.tsx"), "utf8"));

  it("passes today to weekFocusStep", () => {
    expect(week).toMatch(/weekFocusStep\(\{[^}]*\btoday\b[^}]*\}\)/);
  });

  it("strips ?date= once resolved, without scrolling", () => {
    expect(week).toMatch(/const clearFocusParam = useCallback\(\(\) => \{[\s\S]*?setFocusDone\(focusDate\)[\s\S]*?weekRouter\.replace\("\/week", \{ scroll: false \}\)/);
    // After the "go" step returns, the resolution clears the param.
    const effect = week.slice(week.indexOf("const step = weekFocusStep("));
    expect(effect.indexOf("clearFocusParam()")).toBeGreaterThan(effect.indexOf('step.kind === "go"'));
    expect(effect.indexOf("clearFocusParam()")).toBeLessThan(effect.indexOf('step.kind !== "scroll"'));
  });

  it("a tap on the Week tab drops a pending jump first", () => {
    const reselect = week.slice(week.indexOf('useTabReselect("/week"'));
    expect(reselect.indexOf("clearFocusParam()")).toBeGreaterThan(-1);
    expect(reselect.indexOf("clearFocusParam()")).toBeLessThan(reselect.indexOf("weekReselectAction("));
  });
});

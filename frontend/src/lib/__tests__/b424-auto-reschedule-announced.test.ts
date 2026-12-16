/**
 * B424 — every write of /today and /week that can lose a key session announces
 * the automatic re-schedule (A315: toast + Undo). Five handlers dropped
 * `auto_reschedules`: the session came back somewhere and nothing said so.
 * Read on the source, like the other page-wiring guards.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const PAGES = ["today", "week"] as const;
const HANDLERS = [
  "handleRemoveSession",
  "handleMoveApply",
  "handleQuickAddCustomApply",
  "handleChangeGymApply",
  "handleApplyOutdoor",
  "handleReplanApply",
] as const;

function handlerBody(source: string, name: string): string {
  const start = source.indexOf(`async function ${name}(`);
  expect(start, name).toBeGreaterThan(-1);
  const next = source.indexOf("\n  async function ", start + 1);
  return source.slice(start, next === -1 ? undefined : next);
}

describe.each(PAGES)("/%s", (page) => {
  const source = readFileSync(join(process.cwd(), "src/app/(main)", page, "page.tsx"), "utf8");

  it.each(HANDLERS)("%s announces the automatic re-schedules", (name) => {
    expect(handlerBody(source, name)).toContain("showAutoReschedules(result.auto_reschedules, runWeekEvents)");
  });

  it("a move names the session, not only its slot", () => {
    expect(handlerBody(source, "handleMoveApply")).toContain("session_ref: moveSession.sessionId");
  });
});

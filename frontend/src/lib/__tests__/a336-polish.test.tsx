/**
 * @vitest-environment jsdom
 *
 * A336 (D289 §3, §5) — small polish seen at 390 px on 2026-12-12:
 * - /plan timeline: a 1-week deload printed «Del / oad» (break-words);
 * - /plan: «Regenerate Macrocycle», the most invasive action of the app, was
 *   the second element of the page — now at the bottom;
 * - a wrong URL showed Next's white 404 — now an app-styled not-found;
 * - the chip scrollers (coach, settings) used `scrollbar-none`, a class no
 *   stylesheet defines, so desktop showed the scrollbar — `no-scrollbar` is
 *   the utility globals.css gets from shadcn/tailwind.css;
 * - Settings printed raw enums («Discipline: lead», «boulder» spot badges).
 */
import { describe, it, expect, afterEach } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { render, screen, cleanup } from "@testing-library/react";
import { MacrocycleTimeline, timelinePhaseLabel } from "@/components/training/macrocycle-timeline";
import NotFound from "@/app/not-found";
import type { Macrocycle } from "@/lib/types";

const SRC = join(process.cwd(), "src");
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");
const stripComments = (code: string) =>
  code.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "").replace(/\{\/\*[\s\S]*?\*\/\}/g, "");

afterEach(() => {
  cleanup();
});

function macro(durations: Array<[string, number]>): Macrocycle {
  const total = durations.reduce((s, [, d]) => s + d, 0);
  return {
    total_weeks: total,
    start_date: "2026-10-05",
    phases: durations.map(([phase_id, duration_weeks]) => ({
      phase_id,
      phase_name: phase_id,
      duration_weeks,
      session_pool: [],
      domain_weights: {},
    })),
  } as unknown as Macrocycle;
}

describe("A336 — timeline labels never break mid-word", () => {
  it("a 1-week deload in 12 weeks is abbreviated, wide phases keep their short name", () => {
    expect(timelinePhaseLabel("deload", "lead", (1 / 12) * 100)).toEqual({ label: "DL", abbreviated: true });
    expect(timelinePhaseLabel("base", "lead", (4 / 12) * 100)).toEqual({ label: "Base", abbreviated: false });
    expect(timelinePhaseLabel("power_endurance", "lead", (3 / 12) * 100)).toEqual({
      label: "Power End.",
      abbreviated: false,
    });
    expect(timelinePhaseLabel("performance", "lead", (2 / 12) * 100)).toEqual({ label: "Perf", abbreviated: true });
    expect(timelinePhaseLabel("performance", "boulder", (2 / 12) * 100).label).toBe("Proj");
  });

  it("the ✓ of a completed phase is counted", () => {
    // "Strength" (8) fits 16 % without the ✓ (8.9 chars), not with it (7.9).
    expect(timelinePhaseLabel("strength_power", "lead", 16).abbreviated).toBe(false);
    expect(timelinePhaseLabel("strength_power", "lead", 16, 1)).toEqual({ label: "Str", abbreviated: true });
  });

  it("renders the abbreviation with the full name, truncating instead of break-words", () => {
    render(
      <MacrocycleTimeline
        macrocycle={macro([["base", 4], ["strength_power", 3], ["power_endurance", 2], ["performance", 2], ["deload", 1]])}
        currentWeek={12}
        showProgress
      />,
    );
    const labels = screen.getAllByTestId("timeline-label");
    expect(labels).toHaveLength(5);
    for (const l of labels) {
      expect(l.className).not.toContain("break-words");
      expect(l.className).toContain("truncate");
    }
    const dl = labels[4].querySelector("abbr");
    expect(dl?.textContent).toBe("DL");
    expect(dl?.getAttribute("title")).toBe("Deload");
    expect(labels.map((l) => l.textContent)).not.toContain("Deload");
    // The "1 wk" under a 1-week segment stays on one line.
    expect(screen.getByText("1 wk").className).toContain("whitespace-nowrap");
  });
});

describe("A336 — /plan: Regenerate Macrocycle at the bottom", () => {
  const code = stripComments(read("app/(main)/plan/page.tsx"));

  it("one regenerate button, after the phase details and the milestones", () => {
    expect(code.match(/Regenerate Macrocycle/g)).toHaveLength(1);
    const regen = code.indexOf('data-testid="regen-section"');
    expect(regen).toBeGreaterThan(code.indexOf("Phase details"));
    expect(regen).toBeGreaterThan(code.indexOf("<MilestonesCard />"));
    // The timeline card no longer has the button right under it.
    const timeline = code.indexOf("<MacrocycleTimeline");
    const radar = code.indexOf("<RadarChart");
    expect(code.slice(timeline, radar)).not.toContain("setRegenDialogOpen(true)");
  });

  it("keeps the explanation and the dialog", () => {
    expect(code).toContain("Completed phases are preserved.");
    expect(code).toContain("<RegeneratePlanSheet");
  });
});

describe("A336 — app-styled 404", () => {
  it("not-found offers the way back to Today", () => {
    render(<NotFound />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to Today" }).getAttribute("href")).toBe("/today");
  });
});

describe("A336 — horizontal chip scrollers hide the scrollbar", () => {
  function walk(dir: string): string[] {
    return readdirSync(dir).flatMap((name) => {
      const p = join(dir, name);
      if (statSync(p).isDirectory()) return name === "__tests__" ? [] : walk(p);
      return /\.(tsx|ts)$/.test(name) ? [p] : [];
    });
  }

  it("no component uses the undefined `scrollbar-none` class", () => {
    const offenders = walk(SRC).filter((p) => /["'\s]scrollbar-none["'\s]/.test(readFileSync(p, "utf8")));
    expect(offenders).toEqual([]);
  });

  it("coach and settings chips use `no-scrollbar`, which globals.css provides", () => {
    expect(read("app/(main)/coach/page.tsx")).toMatch(/className="no-scrollbar [^"]*overflow-x-auto/);
    expect(read("app/(main)/settings/page.tsx")).toMatch(/className="no-scrollbar [^"]*overflow-x-auto/);
    expect(read("app/globals.css")).toContain('@import "shadcn/tailwind.css"');
    const shadcn = readFileSync(join(process.cwd(), "node_modules/shadcn/dist/tailwind.css"), "utf8");
    expect(shadcn).toMatch(/@utility no-scrollbar \{[\s\S]*scrollbar-width: none/);
  });
});

describe("A336 — Settings shows no raw enum", () => {
  const code = stripComments(read("app/(main)/settings/page.tsx"));

  it("goal discipline, spot discipline, equipment and slots go through the label helpers", () => {
    expect(code).toContain("disciplineLabel(goal.discipline as string, { verbose: true })");
    expect(code).toContain("{disciplineLabel(spot.discipline)}");
    expect(code).not.toMatch(/\{spot\.discipline\}/);
    expect(code).not.toContain('{item.replace(/_/g, " ")}');
    expect(code).toContain("slotLabel(slotName)");
  });
});

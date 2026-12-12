/**
 * B421 (D289-1) — the weekly report and the lunch-rule alerts in words.
 *
 * Seen in production on 2026-12-12: «custom cs 7be1cd8c» and «regeneration
 * easy» in «Day by Day», «back squat 30 → 32» (no unit) in Progression with a
 * decrease painted red, and lunch alerts saying «on 2026-10-07».
 */
import { readFileSync } from "fs";
import path from "path";
import { describe, it, expect } from "vitest";
import {
  progressionName,
  progressionTone,
  progressionValues,
  reportSessionName,
} from "@/lib/report-format";
import { structureAlert } from "@/lib/week-alerts";
import type { SecondaryWarning, WeeklyReportProgression } from "@/lib/types";

function row(over: Partial<WeeklyReportProgression>): WeeklyReportProgression {
  return {
    exercise_id: "back_squat",
    previous_load: 30,
    current_load: 32,
    change_pct: 6.7,
    direction: "up",
    ...over,
  };
}

describe("reportSessionName", () => {
  it("shows the name the backend sends", () => {
    expect(reportSessionName({ session_id: "custom_cs_7be1cd8c", name: "Casa — trave + addominali" }))
      .toBe("Casa — trave + addominali");
  });

  it("falls back to the id made readable (an older backend)", () => {
    expect(reportSessionName({ session_id: "technique_focus_gym" })).toBe("Technique focus gym");
    expect(reportSessionName({ session_id: "strength_long", name: "  " })).toBe("Strength long");
  });
});

describe("progressionName", () => {
  it("prefers the catalog name, else the id made readable", () => {
    expect(progressionName(row({ exercise_name: "Back Squat" }))).toBe("Back Squat");
    expect(progressionName(row({ exercise_id: "max_hang_7s" }))).toBe("Max hang 7s");
  });
});

describe("progressionValues", () => {
  it("weight added to the body is signed", () => {
    const v = progressionValues(row({ unit: "kg", load_kind: "added", previous_load: 18, current_load: 16 }));
    expect(v).toEqual({ previous: "+18", current: "+16", unit: "kg" });
    // assistance (negative added weight) keeps its own sign
    expect(progressionValues(row({ unit: "kg", load_kind: "added", previous_load: -10, current_load: -7.5 })))
      .toEqual({ previous: "-10", current: "-7.5", unit: "kg" });
  });

  it("an implement or a bar is plain kg, per dumbbell when it is a pair", () => {
    expect(progressionValues(row({ unit: "kg", load_kind: "load", load_unit: "total" })))
      .toEqual({ previous: "30", current: "32", unit: "kg" });
    expect(progressionValues(row({ unit: "kg", load_kind: "load", load_unit: "per_dumbbell",
      previous_load: 16, current_load: 17 })))
      .toEqual({ previous: "16", current: "17", unit: "kg per dumbbell" });
  });

  it("a total entry says it is the total", () => {
    expect(progressionValues(row({ unit: "kg", load_kind: "total", previous_load: 100, current_load: 102.5 })))
      .toEqual({ previous: "100", current: "102.5", unit: "kg total" });
  });

  it("grades: boulder in the athlete's preference, sport as stored", () => {
    // D289-fix: the scale comes with the row (grade_scale), not from the casing.
    const boulder = row({ unit: "grade", direction: "grade_change", previous_load: "7A", current_load: "7A+", change_pct: null, grade_scale: "font" });
    expect(progressionValues(boulder, "font")).toEqual({ previous: "7A", current: "7A+", unit: "" });
    expect(progressionValues(boulder, "v_scale")).toEqual({ previous: "V6", current: "V7", unit: "" });
    const sport = row({ unit: "grade", direction: "grade_change", previous_load: "7a", current_load: "7a+", change_pct: null, grade_scale: "french" });
    expect(progressionValues(sport, "v_scale")).toEqual({ previous: "7a", current: "7a+", unit: "" });
  });

  it("an older backend (no unit) shows the raw values", () => {
    expect(progressionValues(row({}))).toEqual({ previous: "30", current: "32", unit: "" });
  });
});

describe("progressionTone", () => {
  it("an increase is green", () => {
    expect(progressionTone("up").value).toContain("text-success");
    expect(progressionTone("up").badge).toContain("text-success");
  });

  it("a decrease is muted, never red", () => {
    for (const d of ["down", "same", "grade_change"] as const) {
      const t = progressionTone(d);
      expect(`${t.value} ${t.badge}`).not.toMatch(/danger|destructive|red/);
      expect(t.badge).toContain("text-muted-foreground");
    }
    expect(progressionTone("down").value).toBe("text-muted-foreground");
  });
});

describe("lunch-rule alerts in words", () => {
  const sw = (over: Partial<SecondaryWarning>): SecondaryWarning => ({
    date: "2026-10-07",
    slot: "lunch",
    session_id: "treadmill_hiit_4x4",
    focus: "hiit",
    code: "hiit_near_max",
    with: ["2026-10-08 finger_max"],
    ...over,
  });

  it("says the day and the sessions, not ISO dates and ids", () => {
    expect(structureAlert(sw({})).message)
      .toBe("Treadmill hiit 4x4 on Wed 7 Oct is HIIT less than 24 h before a max session (Finger max on Thu 8 Oct).");
    expect(structureAlert(sw({ code: "pretrip_no_hard", session_id: null, focus: "legs", with: [] })).message)
      .toBe("Legs on Wed 7 Oct is a demanding lunch on a pre-trip easy day.");
  });

  it.each(["hiit_near_max", "biceps_before_heavy_pull", "legs_before_limit", "pretrip_no_hard", "hiit_weekly_cap", "other"])(
    "%s has no ISO date and no raw id",
    (code) => {
      const msg = structureAlert(sw({ code })).message;
      expect(msg).not.toMatch(/\d{4}-\d{2}-\d{2}/);
      expect(msg).not.toContain("_");
    },
  );
});

describe("the report page renders names, not ids", () => {
  const code = readFileSync(path.resolve(__dirname, "../../app/(main)/reports/weekly/page.tsx"), "utf8");

  it("no session or exercise id is shown with underscores replaced", () => {
    expect(code).not.toContain("session_id.replace(");
    expect(code).not.toContain("exercise_id.replace(");
    expect(code).toContain("reportSessionName(s)");
    expect(code).toContain("progressionName(p)");
  });
});

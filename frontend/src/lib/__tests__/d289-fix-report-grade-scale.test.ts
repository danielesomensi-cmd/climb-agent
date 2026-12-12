/**
 * D289-fix (review of B421, F3) — a grade row of the Progression card is shown
 * on its own scale. Both scales are stored upper case ("6C+" French, "7A+"
 * Font), so the casing cannot tell them apart: a lead row «6C+ → 7A» came out
 * as V-grades (v_scale) or as upper-case Font.
 */
import { describe, it, expect } from "vitest";
import { progressionValues } from "@/lib/report-format";
import type { WeeklyReportProgression } from "@/lib/types";

function gradeRow(over: Partial<WeeklyReportProgression>): WeeklyReportProgression {
  return {
    exercise_id: "route_intervals",
    previous_load: "6C+",
    current_load: "7A",
    change_pct: null,
    direction: "grade_change",
    unit: "grade",
    ...over,
  };
}

describe("progressionValues — grade_scale", () => {
  it("french: lower case, never a V-grade, whatever the boulder preference", () => {
    const lead = gradeRow({ grade_scale: "french" });
    expect(progressionValues(lead, "v_scale")).toEqual({ previous: "6c+", current: "7a", unit: "" });
    expect(progressionValues(lead, "font")).toEqual({ previous: "6c+", current: "7a", unit: "" });
  });

  it("font: the athlete's boulder preference", () => {
    const boulder = gradeRow({ exercise_id: "limit_bouldering", previous_load: "7A", current_load: "7A+", grade_scale: "font" });
    expect(progressionValues(boulder, "v_scale")).toEqual({ previous: "V6", current: "V7", unit: "" });
    expect(progressionValues(boulder, "font")).toEqual({ previous: "7A", current: "7A+", unit: "" });
  });

  it("no grade_scale (an older backend): the values as sent", () => {
    expect(progressionValues(gradeRow({}), "v_scale")).toEqual({ previous: "6C+", current: "7A", unit: "" });
    expect(progressionValues(gradeRow({ grade_scale: null }), "v_scale")).toEqual({ previous: "6C+", current: "7A", unit: "" });
  });
});

describe("progressionValues — bodyweight side (F2)", () => {
  it("+0 → +2.5 kg for weight added from bodyweight", () => {
    const r: WeeklyReportProgression = {
      exercise_id: "weighted_pullup", previous_load: 0, current_load: 2.5, change_pct: null,
      direction: "up", unit: "kg", load_kind: "added",
    };
    expect(progressionValues(r)).toEqual({ previous: "+0", current: "+2.5", unit: "kg" });
  });
});

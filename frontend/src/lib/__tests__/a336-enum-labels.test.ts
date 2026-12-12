/**
 * A336 (D289 §2) — no raw enum in front of the athlete: «warmup general» under
 * an exercise name, «Discipline: lead» in Settings.
 */
import { describe, it, expect } from "vitest";
import {
  disciplineLabel,
  exerciseCategoryLabel,
  humanizeEnum,
  slotLabel,
} from "@/lib/enum-labels";

describe("exerciseCategoryLabel", () => {
  it("the categories seen raw in the player", () => {
    expect(exerciseCategoryLabel("warmup_general")).toBe("Warm-up · general");
    expect(exerciseCategoryLabel("warmup_specific")).toBe("Warm-up · specific");
    expect(exerciseCategoryLabel("technique")).toBe("Technique");
  });

  it("other catalog categories and instruction-block types", () => {
    expect(exerciseCategoryLabel("main_strength")).toBe("Main strength");
    expect(exerciseCategoryLabel("test_measurement")).toBe("Test");
    expect(exerciseCategoryLabel("cooldown_prehab")).toBe("Cool-down · prehab");
    expect(exerciseCategoryLabel("main_set")).toBe("Main set");
  });

  it("unknown values are humanised, never raw; empty stays empty", () => {
    expect(exerciseCategoryLabel("some_new_thing")).toBe("Some new thing");
    expect(exerciseCategoryLabel("")).toBe("");
    expect(exerciseCategoryLabel(undefined)).toBe("");
  });

  it("every category of the exercise catalog (2026-12) has a label without an underscore", () => {
    const catalogCategories = [
      "core", "technique", "strength_accessory", "main_strength", "endurance", "prehab",
      "flexibility", "conditioning", "complementary", "warmup_specific", "power_endurance",
      "test_measurement", "test", "warmup_general", "mobility",
    ];
    for (const c of catalogCategories) {
      const label = exerciseCategoryLabel(c);
      expect(label, c).not.toContain("_");
      expect(label.charAt(0), c).toBe(label.charAt(0).toUpperCase());
    }
  });
});

describe("disciplineLabel", () => {
  it("goal and spot disciplines", () => {
    expect(disciplineLabel("lead")).toBe("Lead");
    expect(disciplineLabel("boulder")).toBe("Boulder");
    expect(disciplineLabel("both")).toBe("Both");
    expect(disciplineLabel("both", { verbose: true })).toBe("Both (Lead + Boulder)");
    expect(disciplineLabel("all_round")).toBe("All-round");
    expect(disciplineLabel(undefined)).toBe("");
  });
});

describe("slotLabel / humanizeEnum", () => {
  it("slots are capitalised", () => {
    expect(slotLabel("lunch")).toBe("Lunch");
    expect(slotLabel("morning")).toBe("Morning");
    expect(slotLabel("evening")).toBe("Evening");
  });

  it("humanizeEnum", () => {
    expect(humanizeEnum("pullup_bar")).toBe("Pullup bar");
    expect(humanizeEnum("monitor")).toBe("Monitor");
    expect(humanizeEnum("  ")).toBe("");
    expect(humanizeEnum(null)).toBe("");
  });
});

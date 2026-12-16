import { describe, it, expect } from "vitest";
import { describeStaleExercises } from "@/lib/stale-exercises";

describe("B425 — the «loads not updated» notice", () => {
  it("names the exercises left out, by name", () => {
    expect(describeStaleExercises([{ exercise_id: "dumbbell_bench_press", name: "Dumbbell Bench Press" }])).toEqual({
      title: "Loads not updated",
      description: "Dumbbell Bench Press is no longer in this session: saved as done, but no load was moved from it.",
    });
    expect(describeStaleExercises([{ exercise_id: "back_squat" }, { exercise_id: "dips", name: "Dips" }])?.description).toBe(
      "back squat, Dips are no longer in this session: saved as done, but no load was moved from them.",
    );
  });

  it("nothing for an empty or malformed field", () => {
    expect(describeStaleExercises(undefined)).toBeNull();
    expect(describeStaleExercises([])).toBeNull();
    expect(describeStaleExercises([{ name: "x" }, null, "y"])).toBeNull();
  });
});

/**
 * @vitest-environment jsdom
 *
 * B425 (INBOX-2026-11-09, point 3) — 70 kg typed on a dumbbell exercise
 * suggested at 34 kg per dumbbell is asked about before Done closes it.
 */
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup, act, fireEvent } from "@testing-library/react";

vi.mock("@/lib/audio-unlock", () => ({
  unlockAudio: vi.fn(async () => {}),
  getAudioContext: vi.fn(() => ({ state: "running", resume: vi.fn() })),
}));
vi.mock("@/lib/haptics", () => ({ tapFeedback: vi.fn(), confirmFeedback: vi.fn(), completeFeedback: vi.fn() }));
vi.mock("@/lib/beep", () => ({ countdownTick: vi.fn(), transitionBeep: vi.fn(), restOverCue: vi.fn() }));
vi.mock("@/lib/voice-cues", () => ({ speakPhaseTransition: vi.fn() }));

import { GuidedExerciseStep } from "@/components/guided/guided-exercise-step";
import { loadJump } from "@/lib/load-jump";
import type { GuidedExercise } from "@/lib/types";

const bench = (extra: Partial<GuidedExercise> = {}): GuidedExercise => ({
  exerciseId: "dumbbell_bench_press",
  name: "Dumbbell Bench Press",
  category: "strength",
  blockUid: "main",
  loadModel: "external_load",
  loadUnit: "per_dumbbell",
  prescription: { sets: 4, reps: 8 },
  suggested: { externalLoadKg: 34 },
  status: "pending",
  feedbackLabel: null,
  ...extra,
});

function setLoad(value: string) {
  const input = document.getElementById("load-input") as HTMLInputElement;
  expect(input).toBeTruthy();
  fireEvent.change(input, { target: { value } });
}

async function click(name: RegExp) {
  await act(async () => {
    fireEvent.click(screen.getAllByRole("button", { name })[0]);
  });
}

afterEach(() => cleanup());

describe("B425 — loadJump", () => {
  it("asks above 1.5× AND at least 5 kg more", () => {
    expect(loadJump(70, 34)).toEqual({ used: 70, suggested: 34, ratio: 2.1 });
    expect(loadJump(51, 34)).toBeNull(); // exactly 1.5×
    expect(loadJump(4, 2)).toBeNull(); // 2× but only 2 kg
    expect(loadJump(16, 10)).toEqual({ used: 16, suggested: 10, ratio: 1.6 });
  });

  it("never without a suggestion, never downwards, never on a non-number", () => {
    expect(loadJump(70, undefined)).toBeNull();
    expect(loadJump(70, 0)).toBeNull();
    expect(loadJump(10, 34)).toBeNull();
    expect(loadJump(undefined, 34)).toBeNull();
    expect(loadJump(Number.NaN, 34)).toBeNull();
  });
});

describe("B425 — Done with a load far above the suggestion", () => {
  it("70 per dumbbell on 34: asks first; «Fix it» closes nothing", async () => {
    const onDone = vi.fn();
    render(<GuidedExerciseStep exercise={bench()} onDone={onDone} onSkip={() => {}} />);
    setLoad("70");
    await click(/^done$/i);
    expect(onDone).not.toHaveBeenCalled();
    expect(screen.getByText("Check the weight")).toBeTruthy();
    expect(
      screen.getByText("You entered 70 kg per dumbbell: that is 2.1× the suggested 34 kg per dumbbell. Is that right?"),
    ).toBeTruthy();
    await click(/^fix it$/i);
    expect(onDone).not.toHaveBeenCalled();
    expect(screen.queryByText("Check the weight")).toBeNull();
  });

  it("«Yes» closes the exercise with the load typed", async () => {
    const onDone = vi.fn();
    render(<GuidedExerciseStep exercise={bench()} onDone={onDone} onSkip={() => {}} />);
    setLoad("70");
    await click(/^done$/i);
    await click(/^yes, 70 kg per dumbbell$/i);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(onDone.mock.calls[0][1]).toBe(70);
  });

  it("the suggested load, or a normal step up, closes at once", async () => {
    const onDone = vi.fn();
    render(<GuidedExerciseStep exercise={bench()} onDone={onDone} onSkip={() => {}} />);
    setLoad("36");
    await click(/^done$/i);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Check the weight")).toBeNull();
  });

  it("a record-only weight (allow_load_logging) is never asked about", async () => {
    const onDone = vi.fn();
    const pallof = bench({ exerciseId: "pallof_press", name: "Pallof Press", loadModel: "bodyweight_only",
      loadUnit: undefined, allowLoadLogging: true, suggested: { externalLoadKg: 5 } });
    render(<GuidedExerciseStep exercise={pallof} onDone={onDone} onSkip={() => {}} />);
    setLoad("20");
    await click(/^done$/i);
    expect(onDone).toHaveBeenCalledTimes(1);
  });
});

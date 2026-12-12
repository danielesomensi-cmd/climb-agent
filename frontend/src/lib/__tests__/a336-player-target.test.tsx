/**
 * @vitest-environment jsdom
 *
 * A336 (D289-4) — seen at 390 px on 2026-12-12: in a custom «Three-Attempt
 * Comp» (1×6, rest 3:00) the measurable target sat in grey italic inside the
 * collapsible «How to · 3 cues». It is now a «Target» block right under the
 * prescription, outside the collapsible; the catalog's cues stay in How to.
 * Same in the custom player. And the raw category under the name
 * («warmup general») is a human label.
 */
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";

vi.mock("@/lib/audio-unlock", () => ({
  unlockAudio: vi.fn(async () => {}),
  getAudioContext: vi.fn(() => ({ state: "running", resume: vi.fn() })),
}));
vi.mock("@/lib/haptics", () => ({
  tapFeedback: vi.fn(),
  confirmFeedback: vi.fn(),
  completeFeedback: vi.fn(),
}));
vi.mock("@/lib/beep", () => ({
  countdownTick: vi.fn(),
  transitionBeep: vi.fn(),
  restOverCue: vi.fn(),
  longBeep: vi.fn(),
}));
vi.mock("@/lib/voice-cues", () => ({ speakPhaseTransition: vi.fn() }));

import { GuidedExerciseStep } from "@/components/guided/guided-exercise-step";
import { CustomExerciseStep } from "@/components/session-play/custom-exercise-step";
import type { CustomSessionExercise, GuidedExercise } from "@/lib/types";

const TARGET = "6 blocchi un grado sopra il flash (7B/7B+). Max 3 tentativi, poi riposo.";
const CATALOG = "6-8 problems just above flash level.";

function tac(extra: Partial<GuidedExercise> = {}): GuidedExercise {
  return {
    exerciseId: "three_attempt_comp",
    name: "Three-Attempt Comp",
    category: "technique",
    blockUid: "",
    loadModel: "grade_relative",
    prescription: { sets: 1, reps: 6, restBetweenRepsSeconds: 180 },
    suggested: {},
    cues: ["Pre-attempt routine", "Only fall while moving", "One more move"],
    status: "pending",
    feedbackLabel: null,
    ...extra,
  };
}

afterEach(() => {
  cleanup();
});

describe("A336 — guided player: the session's target is outside How to", () => {
  it("a Target block, first sentence emphasised, not inside the collapsible", () => {
    const { container } = render(
      <GuidedExerciseStep exercise={tac({ sessionNote: TARGET })} onDone={vi.fn()} onSkip={vi.fn()} />,
    );
    const block = screen.getByTestId("session-note");
    expect(block.textContent).toContain("Target");
    expect(block.textContent).toContain("6 blocchi un grado sopra il flash (7B/7B+).");
    expect(block.textContent).toContain("Max 3 tentativi, poi riposo.");
    // The first sentence is its own emphasised line.
    const lead = Array.from(block.querySelectorAll("p")).find((p) =>
      p.textContent === "6 blocchi un grado sopra il flash (7B/7B+).",
    );
    expect(lead?.className).toContain("font-medium");
    // Outside How to, which keeps the catalog cues.
    const details = container.querySelector("details");
    expect(details).not.toBeNull();
    expect(details!.contains(block)).toBe(false);
    expect(details!.textContent).toContain("How to · 3 cues");
    expect(details!.textContent).not.toContain("6 blocchi");
    // Right under the prescription: the hero comes before it in the document.
    const hero = screen.getByText("1 × 6");
    expect(hero.compareDocumentPosition(block) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("the catalog's generic note stays in How to, and no Target block appears", () => {
    const { container } = render(
      <GuidedExerciseStep
        exercise={tac({ prescription: { sets: 1, reps: 6, restBetweenRepsSeconds: 180, notes: CATALOG } })}
        onDone={vi.fn()}
        onSkip={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("session-note")).toBeNull();
    expect(container.querySelector("details")!.textContent).toContain(CATALOG);
  });

  it("a non-technique row's own note is a «Note»", () => {
    render(
      <GuidedExerciseStep
        exercise={tac({ category: "main_strength", sessionNote: "Stay on 6c+" })}
        onDone={vi.fn()}
        onSkip={vi.fn()}
      />,
    );
    const block = screen.getByTestId("session-note");
    expect(block.textContent).toMatch(/^Note/);
    expect(block.textContent).not.toContain("Target");
  });

  it("the category under the name is a human label, never the raw enum", () => {
    render(<GuidedExerciseStep exercise={tac()} onDone={vi.fn()} onSkip={vi.fn()} />);
    expect(screen.getByText("Technique")).toBeTruthy();
    cleanup();
    render(
      <GuidedExerciseStep
        exercise={tac({ category: "warmup_general", name: "Easy jog" })}
        onDone={vi.fn()}
        onSkip={vi.fn()}
      />,
    );
    expect(screen.getByText("Warm-up · general")).toBeTruthy();
    expect(screen.queryByText("warmup general")).toBeNull();
  });

  it("an instruction-only warm-up step shows the human label too", () => {
    render(
      <GuidedExerciseStep
        exercise={tac({
          category: "warmup_specific",
          name: "Warmup Specific",
          isInstructionOnly: true,
          instructionNotes: ["Easy boulders"],
        })}
        onDone={vi.fn()}
        onSkip={vi.fn()}
      />,
    );
    expect(screen.getByText("Warm-up · specific")).toBeTruthy();
  });
});

describe("A336 — custom player: same Target block", () => {
  function row(extra: Partial<CustomSessionExercise> = {}): CustomSessionExercise {
    return {
      exercise_id: "three_attempt_comp",
      sets: 1,
      reps: 6,
      work_seconds: null,
      rest_between_sets_seconds: null,
      rest_between_reps_seconds: 180,
      load_kg: 0,
      notes: TARGET,
      category: "technique",
      ...extra,
    };
  }

  it("session_note → emphasised Target block, no grey italic duplicate", () => {
    const { container } = render(
      <CustomExerciseStep
        exercise={row({ session_note: TARGET })}
        exerciseName="Three-Attempt Comp"
        currentSet={1}
        currentRep={1}
        onSetDone={vi.fn()}
      />,
    );
    const block = screen.getByTestId("session-note");
    expect(block.textContent).toContain("Target");
    expect(block.textContent).toContain("Max 3 tentativi");
    expect(container.querySelectorAll("p.italic")).toHaveLength(0);
  });

  it("without session_note (catalog default) the small italic line stays", () => {
    const { container } = render(
      <CustomExerciseStep
        exercise={row({ notes: CATALOG })}
        exerciseName="Three-Attempt Comp"
        currentSet={1}
        currentRep={1}
        onSetDone={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("session-note")).toBeNull();
    const italic = container.querySelector("p.italic");
    expect(italic?.textContent).toBe(CATALOG);
  });
});

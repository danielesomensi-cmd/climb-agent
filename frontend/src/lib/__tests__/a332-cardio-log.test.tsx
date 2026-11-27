/**
 * @vitest-environment jsdom
 *
 * A332 — treadmill settings (incline / speed) on the cardio rows.
 *
 * Daniele, 4×4 on the treadmill (27/11): the screen showed the heart-rate
 * band and the cues, and nowhere to write the incline and the speed he ran
 * at — «altrimenti come mi ricordo?». The rows that ask for them now show
 * last time's settings, pre-fill the inputs with them and send what is left
 * in the fields with the session's feedback.
 */
import { describe, it, expect, vi, afterEach } from "vitest";
import { useCallback, useEffect, useState } from "react";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";

vi.mock("@/lib/audio-unlock", () => ({
  unlockAudio: vi.fn(async () => {}),
  getAudioContext: vi.fn(() => ({ state: "running", resume: vi.fn() })),
}));
vi.mock("@/lib/haptics", () => ({
  tapFeedback: vi.fn(),
  confirmFeedback: vi.fn(),
  completeFeedback: vi.fn(),
}));
vi.mock("@/lib/beep", () => ({ countdownTick: vi.fn(), transitionBeep: vi.fn(), restOverCue: vi.fn() }));
vi.mock("@/lib/voice-cues", () => ({ speakPhaseTransition: vi.fn() }));

import { GuidedExerciseStep } from "@/components/guided/guided-exercise-step";
import { ExerciseCard } from "@/components/training/exercise-card";
import { FeedbackDialog } from "@/components/training/feedback-dialog";
import {
  asCardioValues,
  cardioFieldsOf,
  cardioInputsFrom,
  cardioItemFields,
  cardioLastLabel,
  cardioLogOrUndefined,
  formatCardio,
  formatDaysAgo,
  parseCardioInputs,
  type CardioLast,
  type CardioValues,
} from "@/lib/cardio-log";
import {
  buildDialogFeedbackItems,
  buildGuidedFeedbackItems,
  extractFeedbackExercises,
  type FeedbackDialogExercise,
} from "@/lib/feedback-items";
import { buildGuidedStateFromExercises } from "@/lib/guided-session-utils";
import type { MeasureValues } from "@/lib/measured-feedback";
import type { GuidedExercise } from "@/lib/types";

afterEach(cleanup);

const HIIT_FIELDS = ["incline_pct", "speed_kmh", "recovery_speed_kmh"] as const;
const LAST: CardioLast = { date: "2026-11-20", incline_pct: 6, speed_kmh: 10.5, recovery_speed_kmh: 7 };

function hiit(extra: Partial<GuidedExercise> = {}): GuidedExercise {
  return {
    exerciseId: "treadmill_hiit_4x4",
    name: "Treadmill 4x4 Intervals (VO2max)",
    category: "conditioning",
    blockUid: "hiit",
    loadModel: "bodyweight_only",
    prescription: { sets: 4, workSeconds: 240, restSeconds: 180 },
    suggested: {},
    hrTarget: { basis: "hr_max", work_pct: [90, 95], recovery_pct: [65, 75] },
    cardioLog: [...HIIT_FIELDS],
    status: "pending",
    feedbackLabel: null,
    ...extra,
  };
}

const input = (field: string) =>
  document.getElementById(`treadmill_hiit_4x4-cardio-${field}`) as HTMLInputElement | null;

// ---------------------------------------------------------------------------
// lib
// ---------------------------------------------------------------------------

describe("A332 — which rows ask for the settings", () => {
  it("reads attributes.cardio_log on a resolved instance and cardio_log on a custom row", () => {
    expect(cardioFieldsOf({ attributes: { cardio_log: ["incline_pct", "speed_kmh"] } })).toEqual([
      "incline_pct",
      "speed_kmh",
    ]);
    expect(cardioFieldsOf({ cardio_log: [...HIIT_FIELDS] })).toEqual([...HIIT_FIELDS]);
  });

  it("drops unknown names, duplicates and malformed values", () => {
    expect(cardioFieldsOf({ cardio_log: ["speed_kmh", "watts", "speed_kmh", 3] })).toEqual(["speed_kmh"]);
    expect(cardioFieldsOf({ cardio_log: "speed_kmh" })).toEqual([]);
    expect(cardioFieldsOf({ attributes: { intensity_pct: 0.9 } })).toEqual([]);
    expect(cardioFieldsOf(null)).toEqual([]);
    expect(cardioLogOrUndefined({})).toBeUndefined();
  });

  it("the guided state carries the fields for a resolved row and for a custom row", () => {
    const custom = buildGuidedStateFromExercises("custom_cs_x", "Cardio", "2026-11-27", [
      { exercise_id: "treadmill_hiit_4x4", sets: 4, work_seconds: 240, cardio_log: [...HIIT_FIELDS] },
      { exercise_id: "ab_wheel_rollout", sets: 3, reps: 8 },
    ]);
    expect(custom?.exercises[0].cardioLog).toEqual([...HIIT_FIELDS]);
    expect(custom?.exercises[1].cardioLog).toBeUndefined();
  });
});

describe("A332 — parsing and formatting", () => {
  it("keeps valid numbers of the asked fields, one decimal, comma accepted", () => {
    expect(
      parseCardioInputs(HIIT_FIELDS, { incline_pct: "6", speed_kmh: "10,54", recovery_speed_kmh: " 7.0 " }),
    ).toEqual({ incline_pct: 6, speed_kmh: 10.5, recovery_speed_kmh: 7 });
    // 0 % is flat running; a belt at 0 km/h is not a setting.
    expect(parseCardioInputs(HIIT_FIELDS, { incline_pct: "0", speed_kmh: "0" })).toEqual({ incline_pct: 0 });
  });

  it("drops what is empty, out of range, not a number or not asked for", () => {
    expect(parseCardioInputs(HIIT_FIELDS, { incline_pct: "", speed_kmh: "99", recovery_speed_kmh: "x" })).toBeUndefined();
    expect(parseCardioInputs(["incline_pct"], { incline_pct: "5", speed_kmh: "10" })).toEqual({ incline_pct: 5 });
    expect(parseCardioInputs(undefined, { speed_kmh: "10" })).toBeUndefined();
    expect(parseCardioInputs(HIIT_FIELDS, undefined)).toBeUndefined();
  });

  it("turns stored values back into input strings", () => {
    expect(cardioInputsFrom(HIIT_FIELDS, LAST)).toEqual({
      incline_pct: "6",
      speed_kmh: "10.5",
      recovery_speed_kmh: "7",
    });
    expect(cardioInputsFrom(["incline_pct", "speed_kmh"], LAST)).toEqual({ incline_pct: "6", speed_kmh: "10.5" });
    expect(cardioInputsFrom(HIIT_FIELDS, null)).toEqual({});
  });

  it("formats the settings on one line", () => {
    expect(formatCardio(LAST)).toBe("6% · 10.5 km/h · recovery 7 km/h");
    expect(formatCardio({ incline_pct: 10, speed_kmh: 5 })).toBe("10% · 5 km/h");
    expect(formatCardio({})).toBe("");
    expect(formatCardio(null)).toBe("");
  });

  it("reads the stored actual row defensively", () => {
    expect(asCardioValues({ incline_pct: 6, speed_kmh: "10", junk: 1 })).toEqual({ incline_pct: 6 });
    expect(asCardioValues("6%")).toBeUndefined();
    expect(asCardioValues(undefined)).toBeUndefined();
  });

  it("says how long ago, on calendar days", () => {
    const now = new Date(2026, 10, 27, 12, 37);
    expect(formatDaysAgo("2026-11-27", now)).toBe("today");
    expect(formatDaysAgo("2026-11-26", now)).toBe("yesterday");
    expect(formatDaysAgo("2026-11-20", now)).toBe("7 days ago");
    expect(formatDaysAgo("2026-11-06", now)).toBe("3 weeks ago");
    expect(formatDaysAgo("2026-07-27", now)).toBe("4 months ago");
    expect(formatDaysAgo("2025-06-01", now)).toBe("1 year ago");
    expect(formatDaysAgo("not a date", now)).toBe("");
  });

  it("builds the 'Last time' line, or nothing when never logged", () => {
    const now = new Date(2026, 10, 27, 12, 37);
    expect(cardioLastLabel(LAST, now)).toBe("Last time: 6% · 10.5 km/h · recovery 7 km/h · 7 days ago");
    expect(cardioLastLabel(null, now)).toBeNull();
    expect(cardioLastLabel({ date: "2026-11-20" }, now)).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// payload
// ---------------------------------------------------------------------------

describe("A332 — the settings travel on the feedback item", () => {
  it("cardioItemFields sends only the asked fields, and nothing when empty", () => {
    expect(cardioItemFields(["incline_pct", "speed_kmh"], LAST)).toEqual({
      cardio: { incline_pct: 6, speed_kmh: 10.5 },
    });
    expect(cardioItemFields(HIIT_FIELDS, {})).toEqual({});
    expect(cardioItemFields(HIIT_FIELDS, undefined)).toEqual({});
    expect(cardioItemFields(undefined, LAST)).toEqual({});
    expect(cardioItemFields([], LAST)).toEqual({});
  });

  it("guided: a done row sends them; a skipped row does not", () => {
    const cardio: CardioValues = { incline_pct: 6, speed_kmh: 11, recovery_speed_kmh: 7 };
    const [done] = buildGuidedFeedbackItems([hiit({ status: "done", feedbackLabel: "hard", cardio })]);
    expect(done).toMatchObject({ exercise_id: "treadmill_hiit_4x4", completed: true, feedback_label: "hard", cardio });
    const [skipped] = buildGuidedFeedbackItems([hiit({ status: "skipped", cardio })]);
    expect(skipped.completed).toBe(false);
    expect(skipped).not.toHaveProperty("cardio");
  });

  it("guided: typed settings survive a row closed without Done once every set is counted (B414)", () => {
    const cardio: CardioValues = { incline_pct: 6, speed_kmh: 11 };
    const [item] = buildGuidedFeedbackItems([hiit({ status: "skipped", completedSets: 4, cardio })]);
    expect(item.completed).toBe(true);
    expect(item.cardio).toEqual(cardio);
  });

  it("guided: a row that asks for nothing never sends them", () => {
    const [item] = buildGuidedFeedbackItems([
      hiit({ status: "done", cardioLog: undefined, cardio: { speed_kmh: 10 } }),
    ]);
    expect(item).not.toHaveProperty("cardio");
  });

  it("dialog: extract carries the fields, the builder sends measures[id].cardio", () => {
    const session = {
      resolved: {
        resolved_session: {
          exercise_instances: [
            { exercise_id: "treadmill_incline_walk", name: "Incline Walk", load_model: "bodyweight_only",
              attributes: { cardio_log: ["incline_pct", "speed_kmh"] } },
            { exercise_id: "plank", name: "Plank", load_model: "bodyweight_only" },
          ],
        },
      },
    };
    const exercises = extractFeedbackExercises(session);
    expect(exercises[0].cardioLog).toEqual(["incline_pct", "speed_kmh"]);
    expect(exercises[1].cardioLog).toBeUndefined();
    const items = buildDialogFeedbackItems(exercises, {}, {}, {
      treadmill_incline_walk: { cardio: { incline_pct: 10, speed_kmh: 5.2, recovery_speed_kmh: 7 } },
      plank: { cardio: { speed_kmh: 9 } },
    });
    expect(items[0]).toEqual({
      exercise_id: "treadmill_incline_walk",
      completed: true,
      cardio: { incline_pct: 10, speed_kmh: 5.2 },
    });
    expect(items[1]).toEqual({ exercise_id: "plank", completed: true });
  });
});

// ---------------------------------------------------------------------------
// guided player
// ---------------------------------------------------------------------------

let latest: GuidedExercise;
let doneMeasures: MeasureValues | undefined;

function Harness({ initial, last }: { initial: GuidedExercise; last?: CardioLast | null }) {
  const [exercise, setExercise] = useState(initial);
  useEffect(() => {
    latest = exercise;
  }, [exercise]);
  const onCardioChange = useCallback(
    (cardio: CardioValues | undefined) => setExercise((prev) => ({ ...prev, cardio })),
    [],
  );
  const onDone = useCallback(
    (
      feedbackLabel: string | null,
      _load?: number,
      _grade?: string,
      _total?: number,
      _test?: number,
      _perHand?: unknown,
      measures?: MeasureValues,
    ) => {
      doneMeasures = measures;
      setExercise((prev) => ({ ...prev, status: "done", feedbackLabel, cardio: measures?.cardio }));
    },
    [],
  );
  return (
    <GuidedExerciseStep
      exercise={exercise}
      hrMax={190}
      cardioLast={last}
      onDone={onDone}
      onSkip={() => {}}
      onCardioChange={onCardioChange}
    />
  );
}

describe("A332 — guided player", () => {
  it("shows last time's settings and pre-fills the inputs with them", () => {
    render(<Harness initial={hiit()} last={LAST} />);
    expect(screen.getByTestId("cardio-last").textContent).toMatch(
      /^Last time: 6% · 10\.5 km\/h · recovery 7 km\/h · /,
    );
    expect(input("incline_pct")?.value).toBe("6");
    expect(input("speed_kmh")?.value).toBe("10.5");
    expect(input("recovery_speed_kmh")?.value).toBe("7");
    expect(screen.getByText(/Pre-filled from last time/)).toBeTruthy();
  });

  it("Done untouched records the same settings as last time", () => {
    render(<Harness initial={hiit()} last={LAST} />);
    fireEvent.click(screen.getByRole("button", { name: /Done/ }));
    expect(doneMeasures?.cardio).toEqual({ incline_pct: 6, speed_kmh: 10.5, recovery_speed_kmh: 7 });
    expect(buildGuidedFeedbackItems([latest])[0].cardio).toEqual({
      incline_pct: 6,
      speed_kmh: 10.5,
      recovery_speed_kmh: 7,
    });
  });

  it("an edited field is kept on the row as typed and sent on Done", () => {
    render(<Harness initial={hiit()} last={LAST} />);
    fireEvent.change(input("speed_kmh")!, { target: { value: "11" } });
    // Kept before Done (like the notes): not lost if the row is closed another way.
    expect(latest.cardio).toEqual({ incline_pct: 6, speed_kmh: 11, recovery_speed_kmh: 7 });
    expect(input("speed_kmh")?.value).toBe("11");
    fireEvent.click(screen.getByRole("button", { name: /Done/ }));
    expect(doneMeasures?.cardio).toEqual({ incline_pct: 6, speed_kmh: 11, recovery_speed_kmh: 7 });
  });

  it("never logged: no 'Last time' line, empty inputs, nothing sent unless typed", () => {
    render(<Harness initial={hiit()} last={null} />);
    expect(screen.queryByTestId("cardio-last")).toBeNull();
    expect(input("incline_pct")?.value).toBe("");
    expect(input("speed_kmh")?.value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: /Done/ }));
    expect(doneMeasures?.cardio).toBeUndefined();
    expect(buildGuidedFeedbackItems([latest])[0]).not.toHaveProperty("cardio");
  });

  it("first time: what is typed is sent", () => {
    render(<Harness initial={hiit()} last={null} />);
    fireEvent.change(input("incline_pct")!, { target: { value: "5" } });
    fireEvent.change(input("speed_kmh")!, { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: /Done/ }));
    expect(doneMeasures?.cardio).toEqual({ incline_pct: 5, speed_kmh: 10 });
  });

  it("the 'last time' read landing late fills the untouched inputs, never a typed one", () => {
    const { rerender } = render(<Harness initial={hiit()} last={null} />);
    expect(input("speed_kmh")?.value).toBe("");
    rerender(<Harness initial={hiit()} last={LAST} />);
    expect(input("speed_kmh")?.value).toBe("10.5");
    fireEvent.change(input("speed_kmh")!, { target: { value: "12" } });
    rerender(<Harness initial={hiit()} last={{ ...LAST, speed_kmh: 9 }} />);
    expect(input("speed_kmh")?.value).toBe("12");
  });

  it("coming back to a row already logged shows what was logged, not last time's", () => {
    render(
      <Harness
        initial={hiit({ status: "done", completedSets: 4, cardio: { incline_pct: 8, speed_kmh: 9.5 } })}
        last={LAST}
      />,
    );
    expect(input("incline_pct")?.value).toBe("8");
    expect(input("speed_kmh")?.value).toBe("9.5");
    expect(input("recovery_speed_kmh")?.value).toBe("");
  });

  it("a walk asks for incline and speed only", () => {
    render(
      <Harness
        initial={hiit({
          exerciseId: "treadmill_incline_walk",
          cardioLog: ["incline_pct", "speed_kmh"],
          prescription: { sets: 1, workSeconds: 1800 },
        })}
        last={null}
      />,
    );
    expect(document.getElementById("treadmill_incline_walk-cardio-incline_pct")).toBeTruthy();
    expect(document.getElementById("treadmill_incline_walk-cardio-speed_kmh")).toBeTruthy();
    expect(document.getElementById("treadmill_incline_walk-cardio-recovery_speed_kmh")).toBeNull();
  });

  it("a row that asks for nothing shows no inputs and no line", () => {
    render(<Harness initial={hiit({ cardioLog: undefined })} last={LAST} />);
    expect(screen.queryByTestId("cardio-log-inputs")).toBeNull();
    expect(screen.queryByTestId("cardio-last")).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// post-session dialog and done-session card
// ---------------------------------------------------------------------------

describe("A332 — post-session dialog", () => {
  const exercises: FeedbackDialogExercise[] = [
    { exercise_id: "treadmill_hiit_4x4", name: "Treadmill 4x4", loadModel: "bodyweight_only", cardioLog: [...HIIT_FIELDS] },
    { exercise_id: "plank", name: "Plank", loadModel: "bodyweight_only" },
  ];

  it("pre-fills with last time's settings and submits what is left in the fields", () => {
    const onSubmit = vi.fn();
    render(
      <FeedbackDialog
        open
        onClose={vi.fn()}
        onSubmit={onSubmit}
        exercises={exercises}
        cardioLast={{ treadmill_hiit_4x4: LAST }}
      />,
    );
    expect(input("incline_pct")?.value).toBe("6");
    expect(screen.getByText(/^Last time: 6% · 10\.5 km\/h · recovery 7 km\/h/)).toBeTruthy();
    fireEvent.change(input("speed_kmh")!, { target: { value: "11" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    const measures = onSubmit.mock.calls[0][3] as Record<string, MeasureValues>;
    expect(measures).toEqual({
      treadmill_hiit_4x4: { cardio: { incline_pct: 6, speed_kmh: 11, recovery_speed_kmh: 7 } },
    });
  });

  it("never logged and nothing typed: no cardio in the measures", () => {
    const onSubmit = vi.fn();
    render(<FeedbackDialog open onClose={vi.fn()} onSubmit={onSubmit} exercises={exercises} />);
    expect(input("incline_pct")?.value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(onSubmit.mock.calls[0][3]).toEqual({});
  });
});

describe("A332 — done session card", () => {
  it("shows the settings the row was run at", () => {
    render(
      <ExerciseCard
        exercise={{ exercise_id: "treadmill_hiit_4x4", name: "Treadmill 4x4", sets: 4 }}
        actual={{ exercise_id: "treadmill_hiit_4x4", completed: true, cardio: { incline_pct: 6, speed_kmh: 10.5 } }}
      />,
    );
    expect(screen.getByTestId("cardio-actual").textContent).toBe("Treadmill: 6% · 10.5 km/h");
  });

  it("shows nothing for a row with no settings logged", () => {
    render(
      <ExerciseCard
        exercise={{ exercise_id: "plank", name: "Plank", sets: 3 }}
        actual={{ exercise_id: "plank", completed: true }}
      />,
    );
    expect(screen.queryByTestId("cardio-actual")).toBeNull();
  });
});

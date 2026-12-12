/**
 * A336 (D289-4) — the note of THIS session (a try-hard block's measurable
 * target, a coach's pinned note) is told apart from the catalog's generic
 * text, so the player can show it under the prescription instead of grey
 * italic inside "How to".
 */
import { describe, it, expect } from "vitest";
import {
  customRowNotes,
  plannedRowNotes,
  sessionNoteLabel,
  splitNote,
} from "@/lib/session-note";
import { buildGuidedStateFromExercises } from "@/lib/guided-session-utils";

const TARGET = "6 blocchi un grado sopra il flash (7B/7B+), max 3 tentativi";
const CATALOG = "6-8 problems just above flash level. At most 3 attempts.";

describe("plannedRowNotes — resolver rows", () => {
  it("without an A334 override the catalog note stays in How to", () => {
    expect(plannedRowNotes({ prescription: { notes: CATALOG } })).toEqual({ howToNote: CATALOG });
  });

  it("an A334 pinned note is the session note, the text it replaced goes back to How to", () => {
    const inst = {
      prescription: { notes: "Max one route and a half at 7a: stay on 6c+." },
      overrides: { notes: { value: "Max one route and a half at 7a: stay on 6c+.", was: CATALOG } },
    };
    expect(plannedRowNotes(inst)).toEqual({
      sessionNote: "Max one route and a half at 7a: stay on 6c+.",
      howToNote: CATALOG,
    });
  });

  it("a pinned note that replaced nothing leaves How to empty", () => {
    expect(plannedRowNotes({ overrides: { notes: { value: "x", was: null } } })).toEqual({
      sessionNote: "x",
      howToNote: undefined,
    });
  });

  it("a grade-only override, blank notes or no prescription give no session note", () => {
    expect(plannedRowNotes({ overrides: { suggested_grade: { value: "6C+", was: "7A" } } })).toEqual({
      howToNote: undefined,
    });
    expect(plannedRowNotes({ prescription: { notes: "   " } })).toEqual({ howToNote: undefined });
    expect(plannedRowNotes({})).toEqual({ howToNote: undefined });
  });
});

describe("customRowNotes — custom / ad-hoc rows", () => {
  it("session_note from the server is the session note; How to does not repeat it", () => {
    expect(customRowNotes({ notes: TARGET, session_note: TARGET })).toEqual({
      sessionNote: TARGET,
      howToNote: undefined,
    });
  });

  it("without session_note (catalog default, older payload) the notes stay in How to", () => {
    expect(customRowNotes({ notes: CATALOG })).toEqual({ howToNote: CATALOG });
    expect(customRowNotes({ notes: "" })).toEqual({ howToNote: undefined });
    expect(customRowNotes({ notes: CATALOG, session_note: "  " })).toEqual({ howToNote: CATALOG });
  });

  it("notes that differ from the session note still reach How to", () => {
    expect(customRowNotes({ notes: CATALOG, session_note: TARGET })).toEqual({
      sessionNote: TARGET,
      howToNote: CATALOG,
    });
  });
});

describe("buildGuidedStateFromExercises carries the session note", () => {
  it("a noted row gets sessionNote and no prescription.notes; a plain row keeps its notes", () => {
    const state = buildGuidedStateFromExercises("custom_cs_1", "Try-hard", "2026-12-13", [
      { exercise_id: "three_attempt_comp", sets: 1, reps: 6, notes: TARGET, session_note: TARGET, category: "technique" },
      { exercise_id: "three_attempt_comp", sets: 1, reps: 6, notes: CATALOG, category: "technique" },
    ]);
    expect(state).not.toBeNull();
    const [noted, plain] = state!.exercises;
    expect(noted.sessionNote).toBe(TARGET);
    expect(noted.prescription.notes).toBeUndefined();
    expect(plain.sessionNote).toBeUndefined();
    expect(plain.prescription.notes).toBe(CATALOG);
  });
});

describe("splitNote — first line emphasised", () => {
  it("a newline splits first", () => {
    expect(splitNote("Send 4/6\nfeet quiet, hips in")).toEqual({ lead: "Send 4/6", rest: "feet quiet, hips in" });
  });

  it("otherwise the first sentence", () => {
    expect(splitNote("6 blocks one grade above flash. Max 3 attempts each.")).toEqual({
      lead: "6 blocks one grade above flash.",
      rest: "Max 3 attempts each.",
    });
  });

  it("a single sentence, a decimal or a too-short first part stay whole", () => {
    expect(splitNote(TARGET)).toEqual({ lead: TARGET, rest: "" });
    expect(splitNote("Hang at 7.5 kg for 10 s")).toEqual({ lead: "Hang at 7.5 kg for 10 s", rest: "" });
    expect(splitNote("Es. 7B. Then rest")).toEqual({ lead: "Es. 7B. Then rest", rest: "" });
  });

  it("trims", () => {
    expect(splitNote("  hello  ")).toEqual({ lead: "hello", rest: "" });
  });
});

describe("sessionNoteLabel", () => {
  it("technique / try-hard drills carry a Target (A293), the rest a Note", () => {
    expect(sessionNoteLabel("technique")).toBe("Target");
    expect(sessionNoteLabel("main_strength")).toBe("Note");
    expect(sessionNoteLabel(undefined)).toBe("Note");
  });
});

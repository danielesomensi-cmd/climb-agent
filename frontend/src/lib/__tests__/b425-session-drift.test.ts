/**
 * @vitest-environment jsdom
 *
 * B425 (INBOX-2026-11-09) — what the player compares and what «Update» does.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { QueryClient } from "@tanstack/react-query";

const getWeek = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ getWeek: (n: number) => getWeek(n) }));

import { diffGuidedSession, fetchFreshSession, mergeFreshSession, sessionFingerprint } from "@/lib/session-drift";
import { queryKeys } from "@/lib/query-keys";
import type { GuidedExercise, GuidedSessionState } from "@/lib/types";

const DATE = "2026-11-09";
const ex = (exerciseId: string, extra: Partial<GuidedExercise> = {}): GuidedExercise => ({
  exerciseId,
  name: exerciseId.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
  category: "strength",
  blockUid: "main",
  loadModel: "external_load",
  prescription: {},
  suggested: {},
  status: "pending",
  feedbackLabel: null,
  ...extra,
});
const session = (exercises: GuidedExercise[], extra: Partial<GuidedSessionState> = {}): GuidedSessionState => ({
  version: 1,
  date: DATE,
  sessionId: "upper_push_arms_lunch",
  sessionName: "Upper push",
  startedAt: "2026-11-09T11:43:00.000Z",
  currentIndex: 0,
  exercises,
  ...extra,
});

describe("B425 — diffGuidedSession", () => {
  it("the 09/11 swap: one in, one out, by name", () => {
    const played = session([ex("general_pulse_raise"), ex("dumbbell_bench_press")]);
    const fresh = session([ex("general_pulse_raise"), ex("bench_press")]);
    const drift = diffGuidedSession(played, fresh);
    expect(drift?.added).toEqual(["Bench Press"]);
    expect(drift?.removed).toEqual(["Dumbbell Bench Press"]);
    expect(drift?.fingerprint).toBe("bench_press|general_pulse_raise");
  });

  it("order, prescription and instruction-only steps are not a change", () => {
    const played = session([ex("a", { prescription: { sets: 3 } }), ex("b"), ex("instruction_x", { isInstructionOnly: true })]);
    const fresh = session([ex("b"), ex("a", { prescription: { sets: 4 } })]);
    expect(diffGuidedSession(played, fresh)).toBeNull();
  });

  it("a repeated exercise counts as many times as it appears", () => {
    const drift = diffGuidedSession(session([ex("a")]), session([ex("a"), ex("a")]));
    expect(drift?.added).toEqual(["A"]);
    expect(drift?.removed).toEqual([]);
  });

  it("not asked again for the version already answered", () => {
    const fresh = session([ex("bench_press")]);
    const played = session([ex("dumbbell_bench_press")], { driftAck: sessionFingerprint(fresh.exercises) });
    expect(diffGuidedSession(played, fresh)).toBeNull();
    // …but a further change is asked about.
    expect(diffGuidedSession(played, session([ex("dips")]))).not.toBeNull();
  });
});

describe("B425 — mergeFreshSession («Update session»)", () => {
  it("keeps the work done, takes the plan's new exercises, moves to the first one to do", () => {
    const played = session([
      ex("general_pulse_raise", { status: "done" }),
      ex("dumbbell_bench_press", { status: "done", usedLoadKg: 70 }),
      ex("triceps_pushdown", { completedSets: 0 }),
      ex("skipped_one", { status: "skipped" }),
    ], { currentIndex: 2 });
    const fresh = session([ex("general_pulse_raise"), ex("bench_press", { suggested: { externalLoadKg: 75 } }), ex("triceps_pushdown", { prescription: { sets: 4 } })]);
    const drift = diffGuidedSession(played, fresh)!;
    const merged = mergeFreshSession(played, drift);
    expect(merged.exercises.map((e) => [e.exerciseId, e.status])).toEqual([
      ["dumbbell_bench_press", "done"], // done, no longer planned: kept, first
      ["general_pulse_raise", "done"], // carried over
      ["bench_press", "pending"], // new
      ["triceps_pushdown", "pending"], // not started: the plan's prescription
    ]);
    expect(merged.exercises[0].usedLoadKg).toBe(70);
    expect(merged.exercises[3].prescription.sets).toBe(4);
    expect(merged.currentIndex).toBe(2);
    expect(merged.driftAck).toBe(drift.fingerprint);
    expect(merged.startedAt).toBe(played.startedAt);
    // And it is not asked again.
    expect(diffGuidedSession(merged, fresh)).toBeNull();
  });

  it("a started exercise still planned keeps its sets", () => {
    const played = session([ex("a", { completedSets: 2 }), ex("gone")]);
    const merged = mergeFreshSession(played, diffGuidedSession(played, session([ex("a"), ex("b")]))!);
    expect(merged.exercises.map((e) => [e.exerciseId, e.completedSets ?? 0])).toEqual([["a", 2], ["b", 0]]);
  });
});

describe("B425 — fetchFreshSession", () => {
  let qc: QueryClient;
  const week = (sessions: unknown[]) => ({ week_plan: { weeks: [{ days: [{ date: DATE, sessions }] }] } });
  const slot = (extra: Record<string, unknown> = {}) => ({
    session_id: "upper_push_arms_lunch",
    slot: "lunch",
    status: "planned",
    resolved: { resolved_session: { exercise_instances: [{ exercise_id: "bench_press", name: "Bench Press" }], blocks: [] } },
    ...extra,
  });

  beforeEach(() => {
    qc = new QueryClient();
    getWeek.mockReset();
    Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  });

  it("re-reads the week holding the day and builds the plan's session", async () => {
    qc.setQueryData(queryKeys.week(11), week([slot({ resolved: { resolved_session: { exercise_instances: [{ exercise_id: "dumbbell_bench_press" }], blocks: [] } } })]));
    getWeek.mockResolvedValue(week([slot()]));
    const fresh = await fetchFreshSession(qc, DATE, "upper_push_arms_lunch");
    expect(getWeek).toHaveBeenCalledWith(11);
    expect(fresh?.exercises.map((e) => e.exerciseId)).toEqual(["bench_press"]);
  });

  it("a custom slot is built from its flat exercises", async () => {
    qc.setQueryData(queryKeys.week(11), week([]));
    getWeek.mockResolvedValue(week([{ session_id: "custom_cs_1", slot: "lunch", is_custom: true, name: "Gambe",
      exercises: [{ exercise_id: "back_squat", name: "Back Squat", sets: 3, reps: 5 }] }]));
    const fresh = await fetchFreshSession(qc, DATE, "custom_cs_1");
    expect(fresh?.exercises.map((e) => e.exerciseId)).toEqual(["back_squat"]);
  });

  it("nothing to compare: no cached week, offline, an error, gone, done or skipped", async () => {
    expect(await fetchFreshSession(qc, DATE, "upper_push_arms_lunch")).toBeNull(); // no cached week
    expect(getWeek).not.toHaveBeenCalled();
    qc.setQueryData(queryKeys.week(11), week([slot()]));
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    expect(await fetchFreshSession(qc, DATE, "upper_push_arms_lunch")).toBeNull();
    Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
    getWeek.mockRejectedValueOnce(new Error("500"));
    expect(await fetchFreshSession(qc, DATE, "upper_push_arms_lunch")).toBeNull();
    getWeek.mockResolvedValueOnce(week([]));
    expect(await fetchFreshSession(qc, DATE, "upper_push_arms_lunch")).toBeNull();
    getWeek.mockResolvedValueOnce(week([slot({ status: "done" })]));
    expect(await fetchFreshSession(qc, DATE, "upper_push_arms_lunch")).toBeNull();
    getWeek.mockResolvedValueOnce(week([slot({ status: "skipped" })]));
    expect(await fetchFreshSession(qc, DATE, "upper_push_arms_lunch")).toBeNull();
  });
});

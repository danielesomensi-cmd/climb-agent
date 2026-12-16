/**
 * @vitest-environment jsdom
 *
 * B425 (INBOX-2026-11-09) — the player and a session changed in the plan
 * while it was open. 09/11: dumbbell bench swapped for the barbell at 12:48,
 * the player (open since 12:43) kept the old copy without a word and saved
 * it. Now it re-reads its session (on open, back in the foreground, before
 * the save) and asks: take the plan's version, or keep going.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { createElement } from "react";
import { render, screen, cleanup, act, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { GuidedExercise, GuidedSessionState } from "@/lib/types";

const { router, toast, postFeedback, fetchFresh } = vi.hoisted(() => ({
  router: { replace: vi.fn(), push: vi.fn() },
  toast: Object.assign(vi.fn(() => "toast-id"), { success: vi.fn(), error: vi.fn(), warning: vi.fn(), dismiss: vi.fn() }),
  postFeedback: vi.fn<(body: unknown) => Promise<unknown>>(),
  fetchFresh: vi.fn<(...a: unknown[]) => Promise<unknown>>(),
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ date: "2026-11-09", sessionId: "upper_push_arms_lunch" }),
  useRouter: () => router,
}));
vi.mock("@clerk/nextjs", () => ({ useAuth: () => ({ isLoaded: true, userId: "user_A" }) }));
vi.mock("sonner", () => ({ toast }));
vi.mock("@/lib/api", () => ({
  ApiError: class extends Error {},
  postFeedback: (body: unknown) => postFeedback(body),
  getState: vi.fn(),
  getWeek: vi.fn(),
  apiErrorDetail: (_e: unknown, fallback: string) => fallback,
}));
vi.mock("@/lib/session-drift", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/session-drift")>();
  return { ...real, fetchFreshSession: (...a: unknown[]) => fetchFresh(...a) };
});
vi.mock("@/lib/hooks/use-subscription", () => ({
  useSubscription: () => ({ canInteract: true, loading: false }),
  useServerRuling: () => "unknown",
  readServerRuling: () => "unknown",
}));
vi.mock("@/lib/hooks/use-wake-lock", () => ({ useWakeLock: () => {} }));
vi.mock("@/lib/hooks/use-state", () => ({ useUserState: () => ({ state: null }) }));
vi.mock("@/lib/audio-unlock", () => ({
  unlockAudio: vi.fn(),
  getAudioContext: vi.fn(() => ({ state: "running", resume: vi.fn() })),
}));
vi.mock("@/components/guided/guided-exercise-step", () => ({
  GuidedExerciseStep: ({ exercise }: { exercise: { name: string } }) =>
    createElement("h2", { "data-testid": "exercise" }, exercise.name),
}));

import GuidedSessionPage from "@/app/(guided)/guided/[date]/[sessionId]/page";

class MemoryStorage {
  private map = new Map<string, string>();
  get length() { return this.map.size; }
  key(i: number) { return Array.from(this.map.keys())[i] ?? null; }
  getItem(k: string) { return this.map.get(k) ?? null; }
  setItem(k: string, v: string) { this.map.set(k, v); }
  removeItem(k: string) { this.map.delete(k); }
  clear() { this.map.clear(); }
}

const KEY = "guided_session_user_A_2026-11-09_upper_push_arms_lunch";
let storage: MemoryStorage;
const stored = () => JSON.parse(storage.getItem(KEY) ?? "null") as GuidedSessionState | null;

const ex = (exerciseId: string, name: string, extra: Partial<GuidedExercise> = {}): GuidedExercise => ({
  exerciseId, name, category: "strength", blockUid: "main", loadModel: "external_load",
  prescription: { sets: 4 }, suggested: {}, status: "pending", feedbackLabel: null, ...extra,
});
const PLAYED: GuidedSessionState = {
  version: 1,
  date: "2026-11-09",
  sessionId: "upper_push_arms_lunch",
  sessionName: "Upper push",
  startedAt: "2026-11-09T11:43:00.000Z",
  currentIndex: 1,
  exercises: [
    ex("general_pulse_raise", "Pulse raise", { status: "done", feedbackLabel: "ok" }),
    ex("dumbbell_bench_press", "Dumbbell Bench Press", { status: "done", feedbackLabel: "ok", usedLoadKg: 70 }),
  ],
};
const FRESH: GuidedSessionState = {
  ...PLAYED,
  currentIndex: 0,
  exercises: [ex("general_pulse_raise", "Pulse raise"), ex("bench_press", "Bench Press")],
};

async function flush() {
  for (let i = 0; i < 6; i++) {
    await act(async () => {
      await Promise.resolve();
    });
  }
}

function renderPage() {
  return render(createElement(QueryClientProvider, { client: new QueryClient() }, createElement(GuidedSessionPage)));
}

const submit = async () => {
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: /submit & finish/i }));
  });
  await flush();
};

beforeEach(() => {
  storage = new MemoryStorage();
  Object.defineProperty(window, "localStorage", { configurable: true, value: storage });
  vi.stubGlobal("localStorage", storage);
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  (window as unknown as { Clerk?: unknown }).Clerk = { session: {}, user: { id: "user_A" }, loaded: true };
  vi.spyOn(console, "error").mockImplementation(() => {});
  router.replace.mockClear();
  toast.mockClear();
  postFeedback.mockReset();
  postFeedback.mockResolvedValue({ status: "ok" });
  fetchFresh.mockReset();
  storage.setItem(KEY, JSON.stringify(PLAYED));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("B425 — the player and a session changed in the plan", () => {
  it("on open: says what changed", async () => {
    fetchFresh.mockResolvedValue(FRESH);
    renderPage();
    await flush();
    expect(fetchFresh).toHaveBeenCalledWith(expect.anything(), "2026-11-09", "upper_push_arms_lunch");
    const box = screen.getByText("This session was changed in your plan").closest("[role=alert]");
    expect(box?.textContent).toContain("New: Bench Press");
    expect(box?.textContent).toContain("No longer in it: Dumbbell Bench Press");
  });

  it("Submit on a changed session sends nothing and asks; «Keep going» then sends it as played", async () => {
    fetchFresh.mockResolvedValue(FRESH);
    renderPage();
    await flush();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /keep going/i }));
    });
    expect(stored()?.driftAck).toBe("bench_press|general_pulse_raise");
    expect(screen.queryByText("This session was changed in your plan")).toBeNull();
    await submit();
    expect(postFeedback).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(postFeedback.mock.calls[0][0])).toContain("dumbbell_bench_press");
    expect(router.replace).toHaveBeenCalledWith("/today?date=2026-11-09");
  });

  it("the change found at Submit: the box, and no POST until answered", async () => {
    fetchFresh.mockResolvedValueOnce(null); // on open: nothing to compare
    renderPage();
    await flush();
    expect(screen.queryByText("This session was changed in your plan")).toBeNull();
    fetchFresh.mockResolvedValue(FRESH); // changed meanwhile
    await submit();
    expect(postFeedback).not.toHaveBeenCalled();
    expect(screen.getByText("This session was changed in your plan")).toBeTruthy();
  });

  it("«Update session»: the new exercise to do, the work done kept", async () => {
    fetchFresh.mockResolvedValue(FRESH);
    renderPage();
    await flush();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /update session/i }));
    });
    const s = stored()!;
    expect(s.exercises.map((e) => [e.exerciseId, e.status])).toEqual([
      ["dumbbell_bench_press", "done"],
      ["general_pulse_raise", "done"],
      ["bench_press", "pending"],
    ]);
    expect(s.currentIndex).toBe(2);
    expect(screen.getByTestId("exercise").textContent).toBe("Bench Press");
    expect(screen.queryByText("This session was changed in your plan")).toBeNull();
  });

  it("nothing to compare (offline, error, no cached week): the save goes through as before", async () => {
    fetchFresh.mockResolvedValue(null);
    renderPage();
    await flush();
    await submit();
    expect(postFeedback).toHaveBeenCalledTimes(1);
  });
});

/**
 * @vitest-environment jsdom
 *
 * D289-fix (A335 follow-up, F8) — the day badge on /week follows its sessions.
 *
 * It read the stored `day.status`, which some writes leave at "planned": a day
 * whose sessions were all done or skipped still said «Planned». Now it is
 * derived (mirror of backend `_recompute_day_status`), and a skipped day is
 * muted, not red.
 */
import { describe, it, expect, afterEach, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }) }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));
vi.mock("@clerk/nextjs", () => ({ useAuth: () => ({ isLoaded: true, isSignedIn: true }) }));
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), dismiss: vi.fn() }) }));
vi.mock("@/lib/api", () => ({
  ApiError: class extends Error {},
  getSubscriptionStatus: vi.fn(),
  removeExerciseFromSession: vi.fn(),
  setSessionSurface: vi.fn(),
  apiErrorDetail: vi.fn(),
  getQuaderno: vi.fn(),
  quadernoPageUrl: vi.fn(),
  getState: vi.fn(async () => ({})),
}));

import { DayCard } from "../day-card";
import { dayBadgeStatus } from "@/lib/day-layout";
import type { DayPlan, SessionSlot, WeekPlan } from "@/lib/types";

afterEach(cleanup);

const s = (status: SessionSlot["status"], id = "strength_long"): SessionSlot =>
  ({ session_id: id, slot: "evening", location: "home", status }) as SessionSlot;
const day = (sessions: SessionSlot[], extra: Partial<DayPlan> = {}): DayPlan =>
  ({ date: "2026-12-09", weekday: "wednesday", sessions, status: "planned", ...extra }) as DayPlan;

describe("dayBadgeStatus", () => {
  it("all done → done, even with a stale stored 'planned'", () => {
    expect(dayBadgeStatus(day([s("done"), s("done", "core")]))).toBe("done");
  });

  it("done + skipped → done; all skipped → skipped", () => {
    expect(dayBadgeStatus(day([s("done"), s("skipped", "core")]))).toBe("done");
    expect(dayBadgeStatus(day([s("skipped"), s("skipped", "core")]))).toBe("skipped");
  });

  it("anything still open → planned (also a stale stored 'done')", () => {
    expect(dayBadgeStatus(day([s("done"), s("planned", "core")]))).toBe("planned");
    expect(dayBadgeStatus(day([s("done"), s(undefined, "core")], { status: "done" }))).toBe("planned");
  });

  it("an outdoor day and other activities count, like the backend", () => {
    expect(dayBadgeStatus(day([s("done")], { outdoor_session_status: "planned" }))).toBe("planned");
    expect(dayBadgeStatus(day([s("done")], { outdoor_session_status: "done" }))).toBe("done");
    expect(dayBadgeStatus(day([], { other_activities: [{ slot: "morning", name: "Yoga", status: "completed" }] }))).toBe("done");
    expect(dayBadgeStatus(day([s("done")], { other_activities: [{ slot: "morning", name: "Yoga" }] }))).toBe("planned");
    // Legacy scalar fields (pre-B276 days).
    expect(dayBadgeStatus(day([], { other_activity: true, other_activity_status: "completed" }))).toBe("done");
  });

  it("a rest day keeps the stored status", () => {
    expect(dayBadgeStatus(day([], { status: undefined }))).toBe("planned");
  });
});

describe("DayCard header badge", () => {
  function renderDay(d: DayPlan) {
    return render(
      <QueryClientProvider client={new QueryClient()}>
        <DayCard day={d} weekPlan={{ weeks: [{ days: [d] }] } as unknown as WeekPlan} />
      </QueryClientProvider>,
    );
  }

  it("«Completed» on a day whose sessions are done and skipped, stored 'planned'", () => {
    renderDay(day([s("done"), s("skipped", "core")]));
    const badge = screen.getAllByText("Completed").find((el) => el.getAttribute("data-slot") === "badge");
    expect(badge).toBeTruthy();
    expect(screen.queryByText("Planned")).toBeNull();
  });

  it("«Skipped» muted, not red, on an all-skipped day", () => {
    renderDay(day([s("skipped"), s("skipped", "core")]));
    const badge = screen.getAllByText("Skipped").find((el) => el.getAttribute("data-slot") === "badge" && el.className.includes("text-[10px]"));
    expect(badge).toBeTruthy();
    expect(badge!.className).toContain("text-muted-foreground");
    expect(badge!.className).not.toMatch(/(^|\s)(bg|text|border)-(destructive|danger|red)/);
    expect(badge!.getAttribute("data-variant")).not.toBe("destructive");
  });
});

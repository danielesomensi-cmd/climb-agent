/**
 * @vitest-environment jsdom
 *
 * A335 (D289-3) — /today and /week, leaner:
 * - the «Tomorrow» card (a link to /week on that day);
 * - a past day folded to one line on /week;
 * - each alert once on /week (inline on its session, the card points to it);
 * - the sessions of a day as rows split by a divider, not cards inside the
 *   day card, with every action still there and one highlighted row.
 */
import { describe, it, expect, afterEach, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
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
  // the exercise sheet of an expanded row reads the state (HR bands)
  getState: vi.fn(async () => ({})),
}));

import { TomorrowCard } from "../tomorrow-card";
import { PastDayRow } from "../past-day-row";
import { WeekAlertsCard } from "../week-alerts-card";
import { DayCard } from "../day-card";
import { localToday } from "@/lib/key-sessions";
import { pastDaySummary } from "@/lib/day-layout";
import type { DayPlan, GuardWarning, SessionSlot, WeekPlan } from "@/lib/types";

afterEach(cleanup);

describe("TomorrowCard", () => {
  it("names tomorrow's sessions with slot, place, ~minutes, key badge and alerts, and links to /week", () => {
    render(
      <TomorrowCard
        summary={{
          date: "2026-12-13",
          rest: false,
          alerts: 2,
          items: [
            { kind: "session", name: "Boulder Forest", slot: "lunch", location: "Boulder Forest Gym", minutes: 84, key: true },
          ],
        }}
      />,
    );
    const card = screen.getByTestId("tomorrow-card");
    expect(card.getAttribute("href")).toBe("/week?date=2026-12-13");
    expect(card.textContent).toContain("Tomorrow · Sun 13 Dec");
    expect(screen.getByText("Boulder Forest")).toBeTruthy();
    expect(screen.getByText("Lunch · Boulder Forest Gym · ~84 min")).toBeTruthy();
    expect(screen.getByText("Key")).toBeTruthy();
    expect(screen.getByTestId("tomorrow-alerts").textContent).toBe("2 alerts");
  });

  it("a rest day says so, with no alert count", () => {
    render(<TomorrowCard summary={{ date: "2026-12-14", rest: true, alerts: 0, items: [] }} />);
    expect(screen.getByText("Rest day")).toBeTruthy();
    expect(screen.queryByTestId("tomorrow-alerts")).toBeNull();
  });
});

describe("PastDayRow", () => {
  it("one line: weekday date · status · sessions; a tap opens it", () => {
    const onExpand = vi.fn();
    const day = {
      date: "2026-12-08", weekday: "tuesday",
      sessions: [{ session_id: "strength_long", slot: "evening", location: "gym", status: "done", session_duration_seconds: 3720 }],
    } as unknown as DayPlan;
    render(<PastDayRow summary={pastDaySummary(day)} alerts={1} onExpand={onExpand} />);
    const row = screen.getByTestId("past-day-row");
    expect(row.getAttribute("aria-expanded")).toBe("false");
    expect(row.textContent).toContain("Tue 8 Dec");
    expect(row.textContent).toContain("Done");
    expect(row.textContent).toContain("Strength Long 62 min");
    expect(row.textContent).toContain("1 alert");
    fireEvent.click(row);
    expect(onExpand).toHaveBeenCalledTimes(1);
  });
});

describe("WeekAlertsCard on /week — each alert once", () => {
  const plan = {
    weeks: [{
      days: [
        { date: "2026-12-13", weekday: "sunday", sessions: [{ session_id: "boulder_forest", slot: "evening", location: "gym", status: "planned" }] },
        { date: "2026-12-14", weekday: "monday", sessions: [] },
      ],
    }],
  } as unknown as WeekPlan;
  const inline = {
    code: "hard_back_to_back", severity: "warning", date: "2026-12-13", slot: "evening",
    session_id: "boulder_forest", with: [], message: "Boulder Forest is a hard session the day after another one.",
  } as unknown as GuardWarning;
  const offSession = {
    code: "pre_trip", severity: "warning", date: "2026-12-14", slot: null, session_id: null, with: [],
    message: "Trip on Tuesday: keep Monday easy.",
  } as unknown as GuardWarning;

  it("the session's alert is not repeated; the card points to its day", () => {
    render(<WeekAlertsCard guardWarnings={[inline]} weekPlan={plan} excludeSessionAlerts />);
    expect(screen.getByText("1 alert this week")).toBeTruthy();
    expect(screen.getByTestId("week-alerts-pointer").textContent).toBe("Shown on its session below: Sun 13 Dec");
    expect(screen.queryByText(inline.message)).toBeNull();
  });

  it("an alert no session card carries stays listed (with a readable day)", () => {
    render(<WeekAlertsCard guardWarnings={[inline, offSession]} weekPlan={plan} excludeSessionAlerts />);
    expect(screen.getByText("2 alerts this week")).toBeTruthy();
    expect(screen.getByTestId("week-alerts-pointer").textContent).toBe("1 shown on its session below: Sun 13 Dec");
    expect(screen.getByText(offSession.message)).toBeTruthy();
    expect(screen.getByText(/Mon 14 Dec/)).toBeTruthy();
    expect(screen.queryByText(inline.message)).toBeNull();
  });
});

describe("DayCard — sessions as rows", () => {
  const today = localToday();
  const resolved = (name: string) => ({
    session: { session_name: name, target_duration_min: 45 },
    resolved_session: { exercise_instances: [{ exercise_id: "pulse", name: "Pulse Raise" }], blocks: [] },
  });
  const day = {
    date: today,
    weekday: "saturday",
    sessions: [
      { session_id: "core_lunch", slot: "lunch", location: "home", status: "done", resolved: resolved("Core Lunch") },
      { session_id: "strength_long", slot: "evening", location: "home", status: "planned", resolved: resolved("Strength Long") },
      { session_id: "mobility", slot: "evening", location: "home", status: "planned", resolved: resolved("Mobility") },
    ] as unknown as SessionSlot[],
  } as DayPlan;

  function renderDay(extra: Partial<Parameters<typeof DayCard>[0]> = {}) {
    return render(
      <QueryClientProvider client={new QueryClient()}>
        <DayCard
          day={day}
          weekPlan={{ weeks: [{ days: [day] }] } as unknown as WeekPlan}
          onMarkDone={vi.fn()}
          onMarkSkipped={vi.fn()}
          onUndo={vi.fn()}
          onReplan={vi.fn()}
          onQuickAdd={vi.fn()}
          {...extra}
        />
      </QueryClientProvider>,
    );
  }

  it("no card inside the day card: one bordered card, the sessions are rows", () => {
    const { container } = renderDay();
    expect(container.querySelectorAll('[data-slot="card"]').length).toBe(1);
    const rows = container.querySelectorAll('[data-slot="session-row"]');
    expect(rows.length).toBe(3);
    expect(screen.getByTestId("day-session-rows").className).toContain("divide-y");
  });

  it("only today's next session to do keeps the highlight", () => {
    const { container } = renderDay();
    const rows = Array.from(container.querySelectorAll('[data-slot="session-row"]'));
    expect(rows.map((r) => r.getAttribute("data-highlight"))).toEqual([null, "true", null]);
  });

  it("every action survives: pencil, Start / Done / Skip, Change plan, ⋯ day menu", () => {
    const { container } = renderDay({ hideHeader: true });
    expect(screen.getAllByLabelText("Session actions")).toHaveLength(3);
    const next = container.querySelectorAll('[data-slot="session-row"]')[1] as HTMLElement;
    expect(within(next).getByText("Start session")).toBeTruthy();
    expect(within(next).getByText("Done")).toBeTruthy();
    expect(within(next).getByText("Skip")).toBeTruthy();
    expect(screen.getByText("Change plan")).toBeTruthy();
    expect(screen.getByLabelText("More day actions")).toBeTruthy();
    // the expand chevron still opens the exercise list
    fireEvent.click(within(next).getByText("Strength Long"));
    expect(within(next).getByText("Pulse Raise")).toBeTruthy();
  });

  it("slot labels are capitalised (Lunch, not lunch)", () => {
    renderDay();
    expect(screen.getByText(/^Lunch · Home/)).toBeTruthy();
    expect(screen.queryByText(/^lunch ·/)).toBeNull();
  });

  it("an opened past day can be folded back from its header", () => {
    const onCollapse = vi.fn();
    renderDay({ onCollapse });
    fireEvent.click(screen.getByLabelText("Collapse day"));
    expect(onCollapse).toHaveBeenCalledTimes(1);
  });
});

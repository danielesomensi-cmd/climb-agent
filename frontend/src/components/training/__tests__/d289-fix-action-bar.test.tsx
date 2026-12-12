/**
 * @vitest-environment jsdom
 *
 * D289-fix (A335 follow-up, F7) — Start session / Done / Skip fit one row at
 * 390 px.
 *
 * Measured in Chromium with the built CSS (DayCard in /today's `p-4` main):
 * the bar has 308 px; the three buttons took 321.5 px (137 + 89 + 83 + 2 gaps),
 * so Skip wrapped to a second line. Each icon carried the button's own gap-2
 * AND an mr-1, and Done / Skip the full px-3. With one gap-1 and px-2.5 on
 * Done / Skip they take 289.5 px (one row at 390 and 375; at 360 the bar
 * still wraps instead of overflowing). Labels and the 44 px tap height stay.
 */
import { describe, it, expect, afterEach, vi } from "vitest";
import { cleanup, render, within } from "@testing-library/react";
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
import { localToday } from "@/lib/key-sessions";
import type { DayPlan, SessionSlot, WeekPlan } from "@/lib/types";

afterEach(cleanup);

function renderBar() {
  const day = {
    date: localToday(),
    weekday: "saturday",
    sessions: [
      {
        session_id: "strength_long",
        slot: "evening",
        location: "home",
        status: "planned",
        resolved: {
          session: { session_name: "Strength Long", target_duration_min: 45 },
          resolved_session: { exercise_instances: [{ exercise_id: "pulse", name: "Pulse Raise" }], blocks: [] },
        },
      },
    ] as unknown as SessionSlot[],
  } as DayPlan;
  const { getByTestId } = render(
    <QueryClientProvider client={new QueryClient()}>
      <DayCard day={day} weekPlan={{ weeks: [{ days: [day] }] } as unknown as WeekPlan} onMarkDone={vi.fn()} onMarkSkipped={vi.fn()} />
    </QueryClientProvider>,
  );
  return getByTestId("session-action-bar");
}

describe("session action bar", () => {
  it("keeps the three labels and the 44 px tap height", () => {
    const bar = renderBar();
    for (const label of ["Start session", "Done", "Skip"]) {
      const btn = within(bar).getByText(label).closest("button") as HTMLElement;
      expect(btn.className).toContain("min-h-[44px]");
    }
  });

  it("one gap between icon and label (no extra mr-1), tighter padding on Done / Skip", () => {
    const bar = renderBar();
    const buttons = Array.from(bar.querySelectorAll("button"));
    expect(buttons).toHaveLength(3);
    for (const btn of buttons) {
      expect(btn.className).toMatch(/(^|\s)gap-1(\s|$)/);
      expect(btn.className).not.toMatch(/(^|\s)gap-2(\s|$)/);
      for (const svg of Array.from(btn.querySelectorAll("svg"))) {
        expect(svg.getAttribute("class") ?? "").not.toMatch(/(^|\s)mr-1(\s|$)/);
      }
    }
    for (const label of ["Done", "Skip"]) {
      const cls = (within(bar).getByText(label).closest("button") as HTMLElement).className;
      expect(cls).toContain("has-[>svg]:px-2.5");
      expect(cls).not.toContain("has-[>svg]:px-3");
    }
  });
});

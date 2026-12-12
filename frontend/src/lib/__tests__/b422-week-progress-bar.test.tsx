/**
 * @vitest-environment jsdom
 *
 * B422 (D289 U3) — the progress bar on Today / This Week shows the weekly
 * report's number (`load_done`), and a free-session write refreshes it.
 */
import { describe, it, expect, afterEach } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { WeekProgressBar } from "@/components/training/week-progress-bar";
import { invalidateFreeSessionHistory } from "@/lib/invalidation";
import { queryKeys } from "@/lib/query-keys";
import type { LoadDone, WeekPlan } from "@/lib/types";

afterEach(cleanup);

const PLAN: WeekPlan = {
  start_date: "2026-12-07",
  plan_revision: 7,
  weekly_load_summary: { planned_load: 535 },
  weeks: [
    {
      days: [
        {
          date: "2026-12-07",
          sessions: [
            // Before B422 the bar counted the estimate (80) of a session whose
            // real load is the actual (31).
            {
              session_id: "strength_long", location: "gym", slot: "evening", status: "done",
              estimated_load_score: 80, session_load_actual: 31, resolved: { session_load_score: 54 },
            },
            { session_id: "power_contact", location: "gym", slot: "evening", status: "planned", estimated_load_score: 70 },
          ],
        },
      ],
    },
  ] as unknown as WeekPlan["weeks"],
};

const LOAD_DONE: LoadDone = {
  total: 191, sessions: 31, other_activities: 0, outdoor: 160, free_sessions: 0, plan_revision: 7,
};

const loadText = () => screen.getByText(/Load/).textContent ?? "";

describe("WeekProgressBar — B422", () => {
  it("shows the server's load_done, whatever the page's own outdoor / free sums say", () => {
    render(
      <WeekProgressBar
        weekPlan={PLAN}
        loadDone={LOAD_DONE}
        freeSessions={[{ load_score: 50, finished_at: "x" }]}
        freeSessionsLoaded={false}
        outdoorLoad={999}
      />,
    );
    expect(loadText()).toContain("Load 191 / 535");
  });

  it("without load_done: the local sum (actual, not the estimate), dash until free sessions load", () => {
    const { rerender } = render(<WeekProgressBar weekPlan={PLAN} freeSessionsLoaded={false} outdoorLoad={10} />);
    expect(loadText()).toContain("Load — / 535");
    rerender(<WeekProgressBar weekPlan={PLAN} freeSessionsLoaded outdoorLoad={10} />);
    expect(loadText()).toContain("Load 41 / 535");
  });
});

describe("invalidateFreeSessionHistory — B422", () => {
  it("also refreshes the weeks: load_done counts the finished free sessions", () => {
    const qc = new QueryClient();
    qc.setQueryData(queryKeys.week(0), { week_plan: PLAN, load_done: LOAD_DONE });
    invalidateFreeSessionHistory(qc);
    expect(qc.getQueryState(queryKeys.week(0))?.isInvalidated).toBe(true);
  });
});

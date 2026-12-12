/**
 * @vitest-environment jsdom
 *
 * B421 (D289-1) — /reports/weekly renders the session names and the
 * progression units the backend now sends, and a decrease is not red.
 * The fixture is the production Saturday of 2026-12-12 (synthetic loads).
 */
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup, within } from "@testing-library/react";
import type { WeeklyReport } from "@/lib/types";

const { api } = vi.hoisted(() => ({ api: { getWeeklyReport: vi.fn() } }));

vi.mock("@clerk/nextjs", () => ({ useAuth: () => ({ isLoaded: true }) }));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("week_start=2026-12-07"),
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  getWeeklyReport: (ws: string) => api.getWeeklyReport(ws),
}));
vi.mock("@/lib/hooks/queries/use-user-state", () => ({ useUserState: () => ({ data: null }) }));
vi.mock("@/lib/hooks/queries/use-misc", () => ({ useMonthlyHeatmap: () => ({ data: null }) }));
vi.mock("@/components/training/monthly-heatmap", () => ({ MonthlyHeatmap: () => null }));
vi.mock("@/components/layout/top-bar", () => ({ TopBar: () => null }));

import WeeklyReportPage from "@/app/(main)/reports/weekly/page";

const day = (date: string, weekday: string, sessions: WeeklyReport["days"][number]["sessions"] = []) => ({
  date, weekday, sessions, outdoor: null, other_activities: [], free_sessions: [], is_rest_day: sessions.length === 0,
});

const sess = (session_id: string, status: "done" | "skipped" | "planned", name?: string) => ({
  session_id, name, status, slot: "evening", estimated_load_score: 40, intensity: null, feedback_summary: null,
});

const REPORT = {
  report_type: "weekly",
  week_start: "2026-12-07",
  week_end: "2026-12-13",
  context: { phase_id: null, phase_week: null, phase_total_weeks: null, macrocycle_week: null,
    macrocycle_total_weeks: null, goal: null, assessment_profile: null },
  adherence: { planned: 4, completed: 2, skipped: 1, added: 0, pct: 50, skipped_sessions: [] },
  load: { planned_total: 300, actual_total: 191, outdoor_load: 0, free_session_load: 0, hard_days: 2, recovery_days: 3 },
  training_time: { total_minutes: 120, total_seconds: 7200, estimated_minutes: 0, has_estimates: false,
    formatted: "2h 0m", sources: {} },
  active_days: { count: 2, total: 7, dots: [false, true, false, false, false, true, false] },
  difficulty: { distribution: {}, avg_label: null, unrated_count: 0 },
  stimulus_balance: {},
  progression: [
    { exercise_id: "back_squat", exercise_name: "Back Squat", previous_load: 30, current_load: 32,
      change_pct: 6.7, direction: "up", unit: "kg", load_kind: "load", load_unit: "total" },
    { exercise_id: "max_hang_7s", exercise_name: "Max Hang (7s)", previous_load: 18, current_load: 16,
      change_pct: -11.1, direction: "down", unit: "kg", load_kind: "added", load_unit: null },
  ],
  outdoor: { sessions: 0, routes_attempted: 0, routes_sent: 0, send_pct: 0, top_grade_sent: null,
    top_grade_attempted: null, onsight_pct: 0, spots: [], total_routes: 0, sends: 0 },
  limit_sends: [],
  days: [
    day("2026-12-07", "mon"),
    day("2026-12-08", "tue", [sess("custom_cs_7be1cd8c", "done", "Casa — limit")]),
    day("2026-12-09", "wed"),
    day("2026-12-10", "thu"),
    day("2026-12-11", "fri"),
    day("2026-12-12", "sat", [
      sess("custom_cs_51b1b0cf", "done", "Casa — trave + addominali"),
      sess("technique_focus_gym", "skipped", "Technique Focus (Gym — Drills + Intentional Climbing)"),
    ]),
    // an older backend without `name`: the id made readable
    day("2026-12-13", "sun", [sess("limit_boulder_gym", "planned")]),
  ],
  highlights: [],
} as unknown as WeeklyReport;

afterEach(() => {
  cleanup();
  api.getWeeklyReport.mockReset();
});

describe("B421 — /reports/weekly", () => {
  it("Day by Day shows names, never ids", async () => {
    api.getWeeklyReport.mockResolvedValue(REPORT);
    render(<WeeklyReportPage />);
    const card = (await screen.findByText("Day by Day")).closest("[data-slot=card]") as HTMLElement;
    const text = card.textContent ?? "";
    expect(text).toContain("Casa — trave + addominali");
    expect(text).toContain("Technique Focus (Gym — Drills + Intentional Climbing)");
    expect(text).toContain("Casa — limit");
    expect(text).toContain("Limit boulder gym");
    expect(text).not.toMatch(/custom cs|custom_cs|regeneration easy/i);
  });

  it("Progression shows the catalog name and the unit; a decrease is muted", async () => {
    api.getWeeklyReport.mockResolvedValue(REPORT);
    render(<WeeklyReportPage />);
    const card = (await screen.findByText("Progression")).closest("[data-slot=card]") as HTMLElement;
    const squat = within(card).getByText("Back Squat").parentElement as HTMLElement;
    expect(squat.textContent).toBe("Back Squat30→32kg+6.7%");
    const hang = within(card).getByText("Max Hang (7s)").parentElement as HTMLElement;
    expect(hang.textContent).toBe("Max Hang (7s)+18→+16kg-11.1%");
    expect(hang.innerHTML).not.toMatch(/text-danger|text-destructive|bg-danger/);
    expect(within(hang).getByText("-11.1%").className).toContain("text-muted-foreground");
    expect(within(squat).getByText("+6.7%").className).toContain("text-success");
  });
});

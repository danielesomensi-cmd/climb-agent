import type { LoadDone, SessionSlot, WeekPlan } from "@/lib/types";
import { normalizeOtherActivities } from "@/lib/other-activity";

/**
 * B422 (D289 U3) — the load done in a week has ONE definition, the server's.
 *
 * On 2026-12-12 Today read «6/11 sessions · Load 294 / 535» while the weekly
 * report said «Total Load 191» for the same week. The progress bar summed the
 * load here as `session_load_score ?? estimated_load_score` read off the slot —
 * where the prescribed score never lives (it is on `resolved`, B312) — so every
 * done session counted its coarse estimate, and outdoor / free sessions came
 * from other sources than the report's.
 *
 * Now `GET /api/week` carries `load_done`, computed by
 * `report_engine.week_done_load()`: the very function behind the report's
 * «Total Load». The browser only sums the load itself until the next GET:
 *
 * - the plan moved since `load_done` was computed (a tap wrote a newer
 *   `plan_revision` into the cache: mark done, feedback, skip): the plan part —
 *   done sessions + other activities — is summed by `planDoneLoad`, a mirror of
 *   the server's cascade pinned by the same fixture as the Python test
 *   (`backend/tests/fixtures/b422_done_load_week.json`); outdoor and free
 *   sessions keep the server's numbers;
 * - no `load_done` at all (a week cached before B422, or the server could not
 *   read the outdoor log): plan part here + the outdoor and free-session loads
 *   the page already has.
 */

/** Mirror of `load_score.effective_session_load` — key order and zero rule. */
const CASCADE: ReadonlyArray<readonly [string, boolean]> = [
  ["session_load_actual", true], // B312: what was really done; 0 is an answer
  ["session_load_score", false], // prescribed; 0 = failed resolution → next
  ["estimated_load_score", false], // the planner's intensity bucket
];

/** The load one session contributed (slot first, then its resolved payload). */
export function effectiveSessionLoad(session: SessionSlot | null | undefined): number {
  if (!session) return 0;
  const raw = session.resolved;
  const resolved: Record<string, unknown> =
    raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  const slot = session as unknown as Record<string, unknown>;
  for (const [key, zeroIsMeaningful] of CASCADE) {
    for (const holder of [slot, resolved]) {
      const value = holder[key];
      if (typeof value === "number" && Number.isFinite(value) && (zeroIsMeaningful || value !== 0)) {
        return value;
      }
    }
  }
  return 0;
}

export interface PlanDoneLoad {
  sessions: number;
  other_activities: number;
}

/** The part of the done load that lives in the plan itself. */
export function planDoneLoad(weekPlan: WeekPlan): PlanDoneLoad {
  let sessions = 0;
  let otherActivities = 0;
  for (const week of weekPlan.weeks ?? []) {
    for (const day of week.days ?? []) {
      for (const s of day.sessions ?? []) {
        if (s && s.status === "done") sessions += effectiveSessionLoad(s);
      }
      // `other_activity_total_load`: int(load or 0) per item.
      for (const oa of normalizeOtherActivities(day)) {
        otherActivities += Math.trunc(Number(oa.load) || 0);
      }
    }
  }
  return { sessions, other_activities: otherActivities };
}

export type DoneLoadSource = "server" | "server_plan_moved" | "local";

export interface WeekDoneLoad {
  /** Rounded for display — the report shows the same rounded number. */
  value: number;
  source: DoneLoadSource;
}

/** What the page already has, used only when the server sent no `load_done`. */
export interface LocalLoadInputs {
  freeSessions?: Array<Record<string, unknown>>;
  outdoorLoad?: number;
}

export function weekDoneLoad(
  weekPlan: WeekPlan,
  loadDone: LoadDone | null | undefined,
  local: LocalLoadInputs = {},
): WeekDoneLoad {
  if (loadDone && typeof loadDone.total === "number") {
    if (loadDone.plan_revision === (weekPlan.plan_revision ?? 1)) {
      return { value: Math.round(loadDone.total), source: "server" };
    }
    const plan = planDoneLoad(weekPlan);
    const value = plan.sessions + plan.other_activities + (loadDone.outdoor || 0) + (loadDone.free_sessions || 0);
    return { value: Math.round(value), source: "server_plan_moved" };
  }
  const plan = planDoneLoad(weekPlan);
  // `week_done_load`: finished free sessions only.
  const free = (local.freeSessions ?? []).reduce(
    (sum, fs) => sum + (fs.finished_at ? Number(fs.load_score) || 0 : 0),
    0,
  );
  const value = plan.sessions + plan.other_activities + free + (local.outdoorLoad || 0);
  return { value: Math.round(value), source: "local" };
}

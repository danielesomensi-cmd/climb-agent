/**
 * A335 (D289-3 b) — when /today stops explaining «Your feedback adapts your
 * training». Pure, no React.
 *
 * A202 showed the banner after the first done session until it was dismissed,
 * and the dismissal lived in localStorage: a long-time user on a new device
 * (or after clearing site data) got the onboarding explanation again.
 *
 * The banner now also hides by itself once the athlete has clearly given
 * feedback. The signal is the account's, not the device's:
 * - `feedback_log` of the user state (lean `GET /api/state`): one entry per
 *   session whose feedback reached the server, the last 7 kept across weeks —
 *   a long-time user has it full on the very first load of a new device;
 * - the done sessions of the loaded week carrying a rating (`feedback_summary`
 *   or `exercise_feedback`, attached server-side from the same log) — covers
 *   a state still loading or an older cached one.
 * Only rated sessions count (A295: a feedback with nothing rated is not one).
 */
import type { WeekPlan } from "@/lib/types";

/** Rated sessions after which the explanation is no longer needed. */
export const FEEDBACK_EDU_HIDE_AFTER = 3;

function isRatedEntry(e: unknown): e is { date?: unknown; session_id?: unknown } {
  if (!e || typeof e !== "object") return false;
  const entry = e as { difficulty?: unknown; exercise_feedback?: unknown };
  if (typeof entry.difficulty === "string" && entry.difficulty) return true;
  const ex = entry.exercise_feedback;
  return !!ex && typeof ex === "object" && Object.keys(ex as object).length > 0;
}

/** Distinct sessions (date + session id) the athlete has rated, as far as the client can see. */
export function ratedSessionCount(feedbackLog: unknown, weekPlan: WeekPlan | null | undefined): number {
  const seen = new Set<string>();
  if (Array.isArray(feedbackLog)) {
    for (const e of feedbackLog) {
      if (!isRatedEntry(e)) continue;
      seen.add(`${String(e.date ?? "")}|${String(e.session_id ?? "")}`);
    }
  }
  for (const w of weekPlan?.weeks ?? []) {
    for (const d of w.days ?? []) {
      for (const s of d.sessions ?? []) {
        if (s.status !== "done") continue;
        const rated = !!s.feedback_summary || Object.keys(s.exercise_feedback ?? {}).length > 0;
        if (rated) seen.add(`${d.date}|${s.session_id}`);
      }
    }
  }
  return seen.size;
}

/** Show the banner? After a done session, until dismissed or feedback is a habit. */
export function showFeedbackEdu(args: { hasDoneSession: boolean; dismissed: boolean; ratedCount: number }): boolean {
  return args.hasDoneSession && !args.dismissed && args.ratedCount < FEEDBACK_EDU_HIDE_AFTER;
}

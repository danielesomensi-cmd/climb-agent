"use client";

import type { LoadDone, WeekPlan } from "@/lib/types";
import { getPhaseName } from "@/lib/phase-labels";
import { weekDoneLoad } from "@/lib/week-load";

interface WeekProgressBarProps {
  weekPlan: WeekPlan;
  /** B422 — `load_done` of the week response: the weekly report's number. */
  loadDone?: LoadDone | null;
  /** Free sessions for the week — each should have load_score. B422: read only
   *  without `loadDone` (a week cached before B422). */
  freeSessions?: Array<Record<string, unknown>>;
  /** When true, free session data has finished loading */
  freeSessionsLoaded?: boolean;
  /** B278: total completed outdoor load for the week. B422: read only without
   *  `loadDone`. */
  outdoorLoad?: number;
  /** A308 — false on /week, whose header already says the week and the phase. */
  showHeading?: boolean;
}

export function WeekProgressBar({ weekPlan, loadDone, freeSessions, freeSessionsLoaded = true, outdoorLoad = 0, showHeading = true }: WeekProgressBarProps) {
  const days = weekPlan.weeks?.[0]?.days ?? [];
  const allSessions = days.flatMap((d) => d.sessions ?? []).filter((s) => s.session_id);
  const totalSessions = allSessions.length;
  if (totalSessions === 0) return null;

  const doneSessions = allSessions.filter((s) => s.status === "done").length;
  // B164 follow-up: align with week header + report — use planned_load from summary
  const wls = weekPlan.weekly_load_summary;
  const totalLoad = wls?.planned_load ?? wls?.total_load ??
    allSessions.reduce((sum, s) => sum + (s.estimated_load_score || 0), 0);

  // B422 (D289 U3): the done load is the server's (`load_done`, the same
  // function as the weekly report's «Total Load»); summed here only until the
  // next GET when the plan moved, or for a week cached before B422.
  const done = weekDoneLoad(weekPlan, loadDone, { freeSessions, outdoorLoad });
  const doneLoad = done.value;
  // The local sum needs the free sessions; the server's number does not.
  const loadReady = done.source !== "local" || freeSessionsLoaded;

  const phaseId = (weekPlan.profile_snapshot?.phase_id as string) ?? "";
  const wpDiscipline = (weekPlan.profile_snapshot?.discipline as string) ?? "lead";
  const phaseLabel = getPhaseName(phaseId, wpDiscipline as "lead" | "boulder" | "all_round");
  const weekNum = (weekPlan.profile_snapshot as Record<string, unknown> | undefined)?.week_number as number | undefined;
  const totalWeeks = (weekPlan.profile_snapshot as Record<string, unknown> | undefined)?.total_weeks as number | undefined;

  const pct = Math.round((doneSessions / totalSessions) * 100);
  const isDeload = phaseId === "deload";
  const allDone = doneSessions === totalSessions;

  const weekLabel = weekNum != null && totalWeeks != null
    ? `Week ${weekNum}/${totalWeeks}`
    : null;

  return (
    <div className="space-y-1.5">
      {showHeading && (
        <div className="flex items-baseline justify-between text-sm text-fg-secondary">
          <span>
            {weekLabel && <>{weekLabel} &middot; </>}
            {phaseLabel}
          </span>
        </div>
      )}
      <div className="h-2 w-full rounded-full bg-surface-inset overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${
            isDeload ? "bg-info" : "bg-brand"
          }`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="text-xs text-fg-muted">
        <span className="font-medium text-fg">{doneSessions}/{totalSessions}</span> sessions{allDone ? " \u2713" : ""}
        {totalLoad > 0 && (
          <>
            {" \u00B7 Load "}
            <span className={
              doneLoad > totalLoad ? "text-success font-medium"
              : doneLoad < totalLoad * 0.8 && doneSessions > 0 ? "text-warning font-medium"
              : "font-medium text-fg"
            }>
              {loadReady ? doneLoad : "\u2014"}
            </span>
            {" / "}{totalLoad}
          </>
        )}
      </div>
    </div>
  );
}

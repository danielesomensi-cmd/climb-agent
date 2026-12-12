"use client";

import { AlertTriangle, ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";
import type { PastDayStatus, PastDaySummary } from "@/lib/day-layout";

const STATUS_CLASS: Record<PastDayStatus, string> = {
  done: "text-success",
  partial: "text-fg-secondary",
  skipped: "text-warning",
  not_logged: "text-fg-muted",
  rest: "text-fg-muted",
};

/**
 * A335 (D289-3 d) — a day before today on /week, folded to one line:
 * weekday date · status · sessions (with the measured minutes). A tap opens
 * the full day card, with every action it had; its header folds it back.
 */
export function PastDayRow({
  summary,
  alerts = 0,
  onExpand,
}: {
  summary: PastDaySummary;
  /** Alerts its session cards would show inline (none once a day is logged). */
  alerts?: number;
  onExpand: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onExpand}
      aria-expanded={false}
      data-testid="past-day-row"
      className="flex min-h-11 w-full items-center gap-2 rounded-xl border border-border-subtle bg-surface-raised px-4 py-2.5 text-left text-sm transition-colors hover:bg-surface-elevated"
    >
      <span className="shrink-0 font-medium text-fg">{summary.label}</span>
      <span className="shrink-0 text-fg-muted" aria-hidden="true">·</span>
      <span className={cn("shrink-0 text-xs font-medium", STATUS_CLASS[summary.status])}>{summary.statusLabel}</span>
      {summary.items.length > 0 && (
        <>
          <span className="shrink-0 text-fg-muted" aria-hidden="true">·</span>
          <span className="min-w-0 flex-1 truncate text-xs text-fg-muted">{summary.items.join(", ")}</span>
        </>
      )}
      {alerts > 0 && (
        <span className="inline-flex shrink-0 items-center gap-0.5 text-xs text-warning">
          <AlertTriangle className="size-3" aria-hidden="true" />
          {alerts}
          <span className="sr-only">{alerts === 1 ? " alert" : " alerts"}</span>
        </span>
      )}
      <ChevronDown className="ml-auto size-4 shrink-0 text-fg-muted" aria-hidden="true" />
    </button>
  );
}

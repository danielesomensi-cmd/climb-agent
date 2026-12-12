"use client";

import Link from "next/link";
import { AlertTriangle, ChevronRight, Star } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { shortDay } from "@/lib/key-sessions";
import { slotLabel } from "@/lib/slot-label";
import { weekHrefFor, type TomorrowItem, type TomorrowSummary } from "@/lib/tomorrow";

function itemMeta(it: TomorrowItem): string {
  return [
    it.slot ? slotLabel(it.slot) : null,
    it.location,
    it.minutes && it.minutes > 0 ? `~${it.minutes} min` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/**
 * A335 (D289-3 a) — what comes next, once today is done (or a rest day).
 * One compact card under the day card: tomorrow's sessions with slot, place,
 * ~minutes, the key badge and the number of alerts. A tap opens /week on
 * that day. Read-only: every action lives on the day card itself.
 */
export function TomorrowCard({ summary }: { summary: TomorrowSummary }) {
  const alerts = summary.alerts;
  return (
    <Link
      href={weekHrefFor(summary.date)}
      data-testid="tomorrow-card"
      className="block min-h-11 rounded-xl border border-border-subtle bg-surface-raised px-4 py-3 transition-colors hover:bg-surface-elevated active:bg-surface-elevated"
    >
      <div className="flex items-center gap-2">
        <p className="text-xs font-medium uppercase tracking-wide text-fg-muted">
          Tomorrow · {shortDay(summary.date)}
        </p>
        <span className="ml-auto flex items-center gap-2">
          {alerts > 0 && (
            <span className="inline-flex items-center gap-1 text-xs text-warning" data-testid="tomorrow-alerts">
              <AlertTriangle className="size-3" aria-hidden="true" />
              {alerts === 1 ? "1 alert" : `${alerts} alerts`}
            </span>
          )}
          <ChevronRight className="size-4 text-fg-muted" aria-hidden="true" />
          <span className="sr-only">Open in Week</span>
        </span>
      </div>
      {summary.rest ? (
        <p className="mt-1 text-sm text-fg-secondary">Rest day</p>
      ) : (
        <ul className="mt-1.5 space-y-1.5">
          {summary.items.map((it, i) => {
            const meta = itemMeta(it);
            return (
              <li key={`${it.kind}-${it.slot ?? ""}-${i}`}>
                <div className="flex items-start gap-2">
                  <span className="min-w-0 flex-1 text-sm font-medium leading-snug text-fg">{it.name}</span>
                  {it.key && (
                    <Badge variant="outline" className="shrink-0 gap-1 border-primary/40 bg-primary/15 text-[11px] text-primary">
                      <Star className="size-2.5" aria-hidden="true" />
                      Key
                    </Badge>
                  )}
                </div>
                {meta && <p className="text-xs text-fg-secondary">{meta}</p>}
              </li>
            );
          })}
        </ul>
      )}
    </Link>
  );
}

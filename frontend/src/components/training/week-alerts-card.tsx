"use client";

import { AlertTriangle } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { alertsOffSessions, describeUnmetSecondary, splitWeekAlerts, weekAlerts, type SessionAlert } from "@/lib/week-alerts";
import { shortDay } from "@/lib/key-sessions";
import { slotLabel } from "@/lib/slot-label";
import type { GuardWarning, WeekPlan } from "@/lib/types";

/**
 * A300 + A301 — the alerts of the week (or of one day on /today).
 *
 * Since A301 the recovery guards never rewrite the plan after a user action:
 * "se voglio fare sovrallenamento lo faccio, decisione mia, tu solo segnala
 * alert". This card is where they are said out loud — the `guard_warnings`
 * sibling of the week, the lunch-rotation rules the week breaks
 * (`secondary_warnings`) and the complementary slots that stayed free
 * (`unmet_secondary`, /week only). Informative tone: nothing was blocked,
 * nothing was downgraded, the athlete decides.
 */
export function WeekAlertsCard({
  guardWarnings,
  weekPlan,
  date,
  compact = false,
  excludeSessionAlerts = false,
}: {
  guardWarnings?: GuardWarning[] | null;
  weekPlan?: WeekPlan | null;
  /** Only the alerts of this day (/today). */
  date?: string;
  compact?: boolean;
  /**
   * A308 — with `date`: leave out the alerts a session card of that day
   * already shows inline, so /today says each alert once.
   * A335 — without `date` (/week): the same for the whole week; the card
   * lists the rest and points to the days whose sessions carry the others.
   */
  excludeSessionAlerts?: boolean;
}) {
  let alerts: SessionAlert[];
  let onSessions: SessionAlert[] = [];
  if (date) {
    alerts = excludeSessionAlerts
      ? alertsOffSessions(guardWarnings, weekPlan, date)
      : weekAlerts(guardWarnings, weekPlan, date);
  } else if (excludeSessionAlerts) {
    const split = splitWeekAlerts(guardWarnings, weekPlan);
    alerts = split.offSessions;
    onSessions = split.onSessions;
  } else {
    alerts = weekAlerts(guardWarnings, weekPlan);
  }
  const unmet = date
    ? (weekPlan?.unmet_secondary ?? []).filter((u) => u.date === date)
    : (weekPlan?.unmet_secondary ?? []);
  if (alerts.length === 0 && onSessions.length === 0 && unmet.length === 0) return null;

  const total = alerts.length + onSessions.length;
  const heading = date
    ? total === 1 ? "1 alert today" : `${total} alerts today`
    : total === 1 ? "1 alert this week" : `${total} alerts this week`;
  // A335 — one line instead of repeating the inline texts.
  const pointerDays = Array.from(new Set(onSessions.map((a) => a.date))).sort().map((d) => shortDay(d));
  const pointer = onSessions.length === 0
    ? null
    : `${alerts.length === 0 ? "" : `${onSessions.length} `}shown on ${onSessions.length === 1 ? "its session" : "their sessions"} below: ${pointerDays.join(", ")}`;

  return (
    <Card className="border-warning/30 bg-warning/10" data-testid="week-alerts-card">
      <CardContent className="flex gap-3 py-3">
        <AlertTriangle className="size-4 shrink-0 text-warning mt-0.5" aria-hidden="true" />
        <div className="min-w-0 space-y-2">
          {total > 0 && (
            <div className="space-y-1">
              <p className="text-sm font-medium text-warning">{heading}</p>
              {!compact && (
                <p className="text-xs text-muted-foreground">
                  A heads-up, not a change: your sessions stay as planned. Adjust
                  them yourself if you want to.
                </p>
              )}
              {pointer && (
                <p className="text-xs text-muted-foreground" data-testid="week-alerts-pointer">
                  {pointer.charAt(0).toUpperCase() + pointer.slice(1)}
                </p>
              )}
              {alerts.length > 0 && (
                <ul className="space-y-1">
                  {alerts.map((a, i) => (
                    <li key={`${a.source}-${a.code}-${a.date}-${a.slot}-${i}`} className="text-xs leading-snug">
                      <span className="font-medium">{a.title}</span>
                      {!date && (
                        <span className="text-muted-foreground"> · {shortDay(a.date)}{a.slot ? `, ${slotLabel(a.slot)}` : ""}</span>
                      )}
                      <span className="block text-muted-foreground">{a.message}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {unmet.length > 0 && (
            <div className="space-y-1">
              <p className="text-sm font-medium text-warning">Complementary slots left free</p>
              <ul className="space-y-0.5">
                {unmet.map((u, i) => (
                  <li key={`${u.reason}-${u.date}-${u.slot}-${u.focus}-${i}`} className="text-xs text-muted-foreground leading-snug">
                    {describeUnmetSecondary(u)}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

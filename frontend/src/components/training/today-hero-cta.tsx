"use client";

/**
 * A-ACTIVATION-TIMING Day 3: empty-state hero on /today.
 *
 * Renders ONE of three pre-session states. Case 1 (session today) is handled
 * by DayCard upstream, not by this component.
 *
 * State matrix:
 *   - pre_start   : today < macrocycle.start_date (fallback fired, plan is future)
 *   - offday      : today has no sessions but the week has some (before or after
 *                   today; "Next session" only when one is left — D289-fix)
 *   - empty_week  : the week has no session at all (lib/today-hero-state)
 *
 * The "Change start date" affordance is rendered for offday / empty_week only.
 * It is omitted from pre_start because the backend fallback has already made
 * the most conservative start-date choice — offering a change would be noise.
 */

import Link from "next/link";
import { slotLabel } from "@/lib/slot-label";

// B396 — every button and link here is ≥44px tall (they were 32-36px, the
// "Change start date" text link ~16px).

export type HeroState = "offday" | "empty_week" | "pre_start";

export interface NextSessionInfo {
  date: string;
  weekday: string;
  session_name?: string;
  slot?: string;
  location?: string;
}

interface TodayHeroCTAProps {
  state: HeroState;
  nextSession?: NextSessionInfo;
  startDate?: string;
  startWeekday?: string;
  onPreviewNextSession?: () => void;
  onPreviewFirstSession?: () => void;
  onChangeStartDate?: () => void;
}

const WEEKDAY_FULL = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];

function weekdayFromISO(iso: string): string {
  const parts = iso.split("-");
  if (parts.length !== 3) return "";
  const d = new Date(
    parseInt(parts[0]),
    parseInt(parts[1]) - 1,
    parseInt(parts[2]),
  );
  return WEEKDAY_FULL[d.getDay()] ?? "";
}

function isTomorrow(iso: string): boolean {
  const parts = iso.split("-");
  if (parts.length !== 3) return false;
  const target = new Date(
    parseInt(parts[0]),
    parseInt(parts[1]) - 1,
    parseInt(parts[2]),
  );
  const tomorrow = new Date();
  tomorrow.setHours(0, 0, 0, 0);
  tomorrow.setDate(tomorrow.getDate() + 1);
  return target.getTime() === tomorrow.getTime();
}

function formatSessionMeta(next: NextSessionInfo): string {
  const parts: string[] = [];
  if (next.session_name) parts.push(next.session_name);
  if (next.slot) parts.push(slotLabel(next.slot));
  if (next.location) parts.push(next.location);
  return parts.join(" · ");
}

export function TodayHeroCTA(props: TodayHeroCTAProps) {
  const {
    state,
    nextSession,
    startDate,
    startWeekday,
    onPreviewNextSession,
    onPreviewFirstSession,
    onChangeStartDate,
  } = props;

  if (state === "pre_start") {
    const day = startWeekday || (startDate ? weekdayFromISO(startDate) : "");
    const tomorrow = startDate ? isTomorrow(startDate) : false;
    const heading = tomorrow
      ? "Your plan starts tomorrow."
      : `Your plan starts ${day}${startDate ? ` ${formatDayMonth(startDate)}` : ""}.`;

    return (
      <div className="rounded-lg border border-primary/30 bg-primary/5 p-6 text-center space-y-4">
        <div className="space-y-2">
          <p className="text-lg font-medium">{heading}</p>
          <p className="text-sm text-muted-foreground">
            Welcome — we&apos;ll see you on {day || "your first training day"}.
          </p>
        </div>

        {nextSession && (
          <div className="rounded-md border bg-background/50 p-3 text-left">
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              First session
            </p>
            <p className="mt-1 text-sm font-medium">
              {nextSession.weekday}
              {nextSession.session_name ? ` — ${nextSession.session_name}` : ""}
            </p>
            {(nextSession.slot || nextSession.location) && (
              <p className="text-xs text-muted-foreground">
                {[slotLabel(nextSession.slot), nextSession.location].filter(Boolean).join(" · ")}
              </p>
            )}
          </div>
        )}

        {onPreviewFirstSession && (
          <button
            type="button"
            onClick={onPreviewFirstSession}
            className="inline-flex min-h-[44px] items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground"
          >
            Preview first session
          </button>
        )}
      </div>
    );
  }

  if (state === "offday") {
    const meta = nextSession ? formatSessionMeta(nextSession) : "";
    return (
      <div className="rounded-lg border border-dashed p-6 text-center space-y-4">
        <div className="space-y-2">
          <p className="text-lg font-medium">Rest day today</p>
          {/* A235 (P5): rest is framed as productive, never as absence */}
          <p className="text-sm text-muted-foreground">
            Recovery is where the gains happen — your body is consolidating the
            last sessions. Enjoy it.
          </p>
        </div>

        {nextSession && (
          <div className="rounded-md border bg-background/50 p-3 text-left">
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Next session
            </p>
            <p className="mt-1 text-sm font-medium">
              {nextSession.weekday}
              {nextSession.session_name ? ` — ${nextSession.session_name}` : ""}
            </p>
            {meta && nextSession.session_name && meta !== nextSession.session_name && (
              <p className="text-xs text-muted-foreground">
                {[slotLabel(nextSession.slot), nextSession.location].filter(Boolean).join(" · ")}
              </p>
            )}
          </div>
        )}

        <div className="flex flex-col items-center gap-2">
          {nextSession && onPreviewNextSession && (
            <button
              type="button"
              onClick={onPreviewNextSession}
              className="min-h-[44px] rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground"
            >
              Preview session
            </button>
          )}
          {onChangeStartDate ? (
            <button
              type="button"
              onClick={onChangeStartDate}
              className="min-h-[44px] px-2 text-xs text-muted-foreground underline hover:text-foreground"
            >
              Change start date
            </button>
          ) : (
            <Link
              href="/onboarding/start-week"
              className="inline-flex min-h-[44px] items-center px-2 text-xs text-muted-foreground underline hover:text-foreground"
            >
              Change start date
            </Link>
          )}
        </div>
      </div>
    );
  }

  // empty_week
  return (
    <div className="rounded-lg border border-dashed p-6 text-center space-y-4">
      <div className="space-y-2">
        <p className="text-lg font-medium">No sessions planned this week</p>
        <p className="text-sm text-muted-foreground">
          Your availability may be too tight for the current phase. Adjust your
          availability or shift your start date to get back on track.
        </p>
      </div>

      <div className="flex flex-col items-center gap-2">
        <Link
          href="/settings"
          className="inline-flex min-h-[44px] items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground"
        >
          Review availability
        </Link>
        {onChangeStartDate ? (
          <button
            type="button"
            onClick={onChangeStartDate}
            className="min-h-[44px] px-2 text-xs text-muted-foreground underline hover:text-foreground"
          >
            Change start date
          </button>
        ) : (
          <Link
            href="/onboarding/start-week"
            className="inline-flex min-h-[44px] items-center px-2 text-xs text-muted-foreground underline hover:text-foreground"
          >
            Change start date
          </Link>
        )}
      </div>
    </div>
  );
}

const MONTH_SHORT = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

function formatDayMonth(iso: string): string {
  const parts = iso.split("-");
  if (parts.length !== 3) return "";
  const d = new Date(
    parseInt(parts[0]),
    parseInt(parts[1]) - 1,
    parseInt(parts[2]),
  );
  return `${d.getDate()} ${MONTH_SHORT[d.getMonth()]}`;
}

"use client";

import { useState } from "react";
import Link from "next/link";
import { MapPin, Mountain, Pencil, Plus, RefreshCw, Check, Undo2, ClipboardList, X, ChevronDown, ChevronUp, Clock, Grip, MoreHorizontal, Zap, Activity } from "lucide-react";
import { cn } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SessionCard } from "@/components/training/session-card";
import { pickDailyCue } from "@/components/training/daily-cue-banner";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { FEEDBACK_CHIP } from "@/components/training/feedback-colors";
import { PitchLadderCard } from "@/components/outdoor/pitch-ladder-card";
import { QuadernoButton } from "@/components/outdoor/quaderno-viewer";
import type {
  GuardWarning,
  DayPlan,
  OtherActivity,
  OutdoorDayType,
  OutdoorPitchLadder,
  OutdoorRoute,
  WeekPlan,
  KeyStatus,
} from "@/lib/types";
import type { WeekSiblings } from "@/lib/week-cache";
import { keyRoleFor } from "@/lib/key-sessions";
import { alertsForSession } from "@/lib/week-alerts";
import { normalizeOtherActivities, hasOtherActivity } from "@/lib/other-activity";
import { formatDateShort } from "@/lib/format";
import { attemptBgClass, attemptLabel } from "@/lib/outdoor-result";
import { slotLabel } from "@/lib/slot-label";
import { dayBadgeStatus, nextActionableIndex } from "@/lib/day-layout";

interface Gym {
  gym_id?: string;
  name: string;
  equipment: string[];
}

interface DayCardProps {
  day: DayPlan;
  /** A294 — key-session status of the week (badges on the session cards). */
  keyStatus?: KeyStatus | null;
  /** A301 — the week's guard alerts (badges + lines on the session cards). */
  guardWarnings?: GuardWarning[] | null;
  gyms?: Gym[];
  homeEquipment?: string[];
  // F6 — restituiscono la promise della mutation: la SessionCard la attende per
  // tenere Done/Skip disabilitati finché la scrittura non ha risposto.
  onMarkDone?: (sessionId: string) => void | Promise<void>;
  onMarkSkipped?: (sessionId: string) => void | Promise<void>;
  onUndo?: (sessionId: string) => void | Promise<void>;
  onReplan?: (date: string, sessionIndex?: number) => void;
  onQuickAdd?: (date: string) => void;
  onMoveSession?: (date: string, slot: string, sessionId: string) => void;
  onRemoveSession?: (sessionId: string, slot?: string) => void;
  onChangeGym?: (date: string) => void;
  onCompleteOtherActivity?: (date: string, slot: string | undefined, feedback: string, durationMinutes?: number) => void;
  onUndoOtherActivity?: (date: string, slot?: string) => void;
  onEditOtherActivity?: (date: string, slot: string | undefined, fields: { activity_name?: string; feedback?: string; duration_minutes?: number }) => void;
  onRemoveOtherActivity?: (date: string, slot?: string) => void;
  onLogOutdoor?: (date: string) => void;
  onEditOutdoor?: (date: string) => void;
  onUndoOutdoor?: (date: string) => void;
  onRemoveOutdoor?: (date: string) => void;
  /** A265 — generate the ladder from the athlete's grades. */
  onGenerateOutdoorPlan?: (date: string, dayType: OutdoorDayType) => void;
  /** A265 — persist the ladder (null clears it). */
  onSetOutdoorPlan?: (date: string, plan: OutdoorPitchLadder | null) => void;
  outdoorPlanGenerating?: boolean;
  outdoorPlanSaving?: boolean;
  outdoorRoutes?: OutdoorRoute[];
  outdoorDurationMinutes?: number;
  outdoorLoadScore?: number;
  /** A321 — the athlete has a quaderno page for this day: offer "Topo & charts". */
  hasQuaderno?: boolean;
  freeSessions?: Array<{
    id: string;
    surface: string;
    gym_name?: string;
    preset_id?: string;
    session_mode?: string;
    duration_minutes?: number;
    summary?: { total_climbs: number; flashed?: number; sent?: number; attempted?: number; max_grade_sent?: string | null; max_grade_attempted?: string | null; send_rate?: number };
    overall_feel?: string;
    finished_at?: string;
    load_score?: number;
    circuit?: { work_seconds: number; rest_seconds: number; target_exercises: number; completed_exercises: number; exercises_performed: string[] };
  }>;
  onDeleteFreeSession?: (sessionId: string) => void;
  /** @deprecated No longer used — View day button removed (B166) */
  showActions?: boolean;
  weekPlan?: WeekPlan | null;
  onSessionUpdated?: (updatedWeekPlan?: WeekPlan, siblings?: WeekSiblings) => void;
  /**
   * A308 — skip the weekday/date header (/today: the TopBar already says it).
   * The overflow menu then moves to the action row.
   */
  hideHeader?: boolean;
  /** A308 — show the day's process cue inside its session card (/today). */
  showDailyCue?: boolean;
  /** A335 — a past day opened on /week: a header button folds it back to one line. */
  onCollapse?: () => void;
}

// A286 — colori dalla mappa condivisa (feedback-colors.ts), non più una quarta copia.
const FEEDBACK_OPTIONS = [
  { value: "easy", label: "Easy", color: FEEDBACK_CHIP.easy },
  { value: "ok", label: "OK", color: FEEDBACK_CHIP.ok },
  { value: "hard", label: "Hard", color: FEEDBACK_CHIP.hard },
];

/** Map English weekday name to short English abbreviation */
const WEEKDAY_EN: Record<string, string> = {
  monday: "Mon",
  tuesday: "Tue",
  wednesday: "Wed",
  thursday: "Thu",
  friday: "Fri",
  saturday: "Sat",
  sunday: "Sun",
};

/** Map status to badge label + variant.
 *  A286 — "Completed" era magenta (variant default = primary) a livello giorno
 *  e verde a livello sessione, nella stessa card: ora è success in entrambi. */
const STATUS_CONFIG: Record<
  string,
  {
    label: string;
    variant: "default" | "secondary" | "destructive" | "outline";
    className?: string;
  }
> = {
  planned: { label: "Planned", variant: "secondary" },
  done: {
    label: "Completed",
    variant: "outline",
    className: "border-success/30 bg-success/15 text-success",
  },
  // D289-fix: a skipped day is not an error — muted, never red.
  skipped: {
    label: "Skipped",
    variant: "outline",
    className: "border-border bg-muted text-muted-foreground",
  },
};

/** Ordered grade list for determining max grade */
const GRADE_ORDER = [
  "4", "4+", "4a", "4b", "4c",
  "5", "5+", "5a", "5a+", "5b", "5b+", "5c", "5c+",
  "6a", "6a+", "6b", "6b+", "6c", "6c+",
  "7a", "7a+", "7b", "7b+", "7c", "7c+",
  "8a", "8a+", "8b", "8b+", "8c", "8c+",
  "9a", "9a+",
];

/** Check whether a date string (YYYY-MM-DD) corresponds to today */
function isToday(dateStr: string): boolean {
  const today = new Date();
  const y = today.getFullYear();
  const m = String(today.getMonth() + 1).padStart(2, "0");
  const d = String(today.getDate()).padStart(2, "0");
  return dateStr === `${y}-${m}-${d}`;
}

/** Format a date string into a short readable form: "15 Feb" */

/**
 * A single "other activity" card (B276). Holds its own complete/edit/duration
 * state so multiple activities on the same day act independently. Every action
 * carries the activity's slot so the backend targets the right item.
 */
function OtherActivityBlock({
  date,
  activity,
  onComplete,
  onUndo,
  onEdit,
  onRemove,
}: {
  date: string;
  activity: OtherActivity;
  onComplete?: (date: string, slot: string | undefined, feedback: string, durationMinutes?: number) => void;
  onUndo?: (date: string, slot?: string) => void;
  onEdit?: (date: string, slot: string | undefined, fields: { activity_name?: string; feedback?: string; duration_minutes?: number }) => void;
  onRemove?: (date: string, slot?: string) => void;
}) {
  const slot = activity.slot;
  const [feedbackPicking, setFeedbackPicking] = useState(false);
  const [otherDurationStr, setOtherDurationStr] = useState("60");
  const [editingOther, setEditingOther] = useState(false);
  const [editName, setEditName] = useState("");
  const [editFeedback, setEditFeedback] = useState("");
  const [editDuration, setEditDuration] = useState("");

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 rounded-lg border border-dashed border-warning/40 p-3 text-sm">
        <Activity className="size-4 shrink-0 text-warning" aria-hidden="true" />
        <span className="font-medium">
          {activity.name ?? "Other activity"}
        </span>
        {slot && (
          <Badge variant="outline" className="text-[10px] text-muted-foreground">
            {slotLabel(slot)}
          </Badge>
        )}
        {onRemove && (
          <Button
            size="icon"
            variant="ghost"
            aria-label="Remove activity"
            className="-m-2.5 ml-auto size-11 text-muted-foreground hover:text-danger"
            onClick={() => onRemove(date, slot)}
          >
            <X className="size-3.5" />
          </Button>
        )}
      </div>
      {/* B396 — every action of this block is ≥44px tall (size="sm" alone is
          32px: Edit, Undo, Complete, Cancel/Save were easy to miss). */}
      {activity.status === "completed" ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="outline" className="text-[10px] border-success/30 bg-success/15 text-success">
            <span>Completed</span>
            {activity.duration_minutes != null ? (
              <span> · {activity.duration_minutes} min</span>
            ) : (
              <span className="opacity-70"> · ~60 min</span>
            )}
          </Badge>
          {activity.feedback && (
            <Badge
              variant="outline"
              className={`text-[10px] ${FEEDBACK_CHIP[activity.feedback] ?? FEEDBACK_CHIP.hard}`}
            >
              {activity.feedback}
            </Badge>
          )}
          {activity.load != null && (
            <Badge variant="outline" className="text-[10px]">
              Load: {activity.load}
            </Badge>
          )}
          {onEdit && (
            <Button
              size="sm"
              variant="ghost"
              className="min-h-[44px] text-xs text-muted-foreground ml-auto"
              onClick={() => {
                setEditName(activity.name ?? "");
                setEditFeedback(activity.feedback ?? "ok");
                setEditDuration(String(activity.duration_minutes ?? "60"));
                setEditingOther(true);
              }}
            >
              <Pencil className="size-3.5 mr-1" />
              Edit
            </Button>
          )}
          {onUndo && (
            <Button
              size="sm"
              variant="ghost"
              className={`min-h-[44px] text-xs text-muted-foreground ${!onEdit ? "ml-auto" : ""}`}
              onClick={() => onUndo(date, slot)}
            >
              <Undo2 className="size-3.5 mr-1" />
              Undo completion
            </Button>
          )}
          {/* B127: Edit other activity inline form */}
          {editingOther && (
            <div className="w-full mt-2 space-y-2 rounded-lg border p-3">
              <div className="space-y-1">
                <label className="text-[10px] text-muted-foreground">Name</label>
                <input
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className="w-full rounded-md border bg-background px-2 py-1 text-sm"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-muted-foreground">Difficulty</label>
                <div className="flex gap-1.5">
                  {FEEDBACK_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      className={`min-h-[44px] rounded-md border px-3 text-sm font-medium transition-colors ${
                        editFeedback === opt.value
                          ? opt.color + " ring-1 ring-offset-1"
                          : "border-muted text-muted-foreground"
                      } hover:opacity-80`}
                      onClick={() => setEditFeedback(opt.value)}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-muted-foreground">Duration (min)</label>
                <input
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={600}
                  value={editDuration}
                  onChange={(e) => setEditDuration(e.target.value)}
                  className="w-20 rounded-md border bg-background px-2 py-1 text-sm"
                />
              </div>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  className="min-h-[44px] text-xs"
                  onClick={() => setEditingOther(false)}
                >
                  Cancel
                </Button>
                <Button
                  size="sm"
                  className="min-h-[44px] text-xs"
                  onClick={() => {
                    const dur = parseInt(editDuration, 10);
                    onEdit?.(date, slot, {
                      activity_name: editName || undefined,
                      feedback: editFeedback || undefined,
                      duration_minutes: !isNaN(dur) && dur > 0 ? dur : undefined,
                    });
                    setEditingOther(false);
                  }}
                >
                  Save
                </Button>
              </div>
            </div>
          )}
        </div>
      ) : feedbackPicking ? (
        <div className="space-y-2">
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-muted-foreground mr-1">How was it?</span>
            {FEEDBACK_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className={`min-h-[44px] rounded-md border px-3 text-sm font-medium transition-colors ${opt.color} hover:opacity-80`}
                onClick={() => {
                  const dur = parseInt(otherDurationStr, 10);
                  setFeedbackPicking(false);
                  onComplete?.(date, slot, opt.value, !isNaN(dur) && dur > 0 ? dur : undefined);
                  setOtherDurationStr("60");
                }}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <Clock className="size-3 text-muted-foreground" />
            <input
              type="number"
              inputMode="numeric"
              min={1}
              max={600}
              value={otherDurationStr}
              onChange={(e) => setOtherDurationStr(e.target.value)}
              className="w-16 rounded-md border bg-background px-2 py-1 text-xs"
              placeholder="60"
            />
            <span className="text-[10px] text-muted-foreground">min</span>
          </div>
        </div>
      ) : onComplete ? (
        <Button
          size="sm"
          variant="outline"
          className="min-h-[44px] text-success border-success/30 hover:bg-success/15 hover:text-success"
          onClick={() => setFeedbackPicking(true)}
        >
          <Check className="size-3.5 mr-1" />
          Complete
        </Button>
      ) : null}
    </div>
  );
}

export function DayCard({
  day,
  keyStatus,
  guardWarnings,
  gyms,
  homeEquipment,
  onMarkDone,
  onMarkSkipped,
  onUndo,
  onReplan,
  onQuickAdd,
  onMoveSession,
  onRemoveSession,
  onChangeGym,
  onCompleteOtherActivity,
  onUndoOtherActivity,
  onEditOtherActivity,
  onRemoveOtherActivity,
  onLogOutdoor,
  onEditOutdoor,
  onUndoOutdoor,
  onRemoveOutdoor,
  onGenerateOutdoorPlan,
  onSetOutdoorPlan,
  outdoorPlanGenerating,
  outdoorPlanSaving,
  outdoorRoutes,
  outdoorDurationMinutes,
  outdoorLoadScore,
  hasQuaderno,
  freeSessions,
  onDeleteFreeSession,
  // B355 — `showActions` non è più letto dal corpo da quando B166 ha tolto il
  // bottone "View day"; la prop resta nell'interface perché /week la passa.
  weekPlan,
  onSessionUpdated,
  hideHeader = false,
  showDailyCue = false,
  onCollapse,
}: DayCardProps) {
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [confirmUndo, setConfirmUndo] = useState(false);
  const [outdoorExpanded, setOutdoorExpanded] = useState(false);
  const today = isToday(day.date);
  const weekdayLabel =
    WEEKDAY_EN[day.weekday.toLowerCase()] ?? day.weekday;
  // D289-fix: derived from the day's sessions, not the stored day.status.
  const status = dayBadgeStatus(day);
  const statusCfg = STATUS_CONFIG[status] ?? STATUS_CONFIG.planned;
  const hasExpandableOutdoor = day.outdoor_session_status === "done" && (outdoorRoutes?.length ?? 0) > 0;
  const routeLabel = day.outdoor_discipline === "boulder" ? "problems" : "routes";
  const dailyCue = showDailyCue ? pickDailyCue(day.sessions, day.date) : null;
  // A335 — today's next session to do keeps a highlight; every other row is plain.
  const highlightIdx = nextActionableIndex(day.sessions, today);

  // A308 — one primary action ("Change plan") on the card; the other two day
  // actions live in an overflow menu (was a row of three 32px buttons, ×7 on /week).
  const hasOverflow = !!(onQuickAdd || onChangeGym);
  const overflowMenu = hasOverflow ? (
    // modal={false} + no focus return: each item opens a dialog, and a modal
    // menu closing under it would steal its focus / leave the body inert.
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" className="size-11 shrink-0 text-muted-foreground" aria-label="More day actions">
          <MoreHorizontal className="size-5" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" onCloseAutoFocus={(e) => e.preventDefault()}>
        {onQuickAdd && (
          <DropdownMenuItem onSelect={() => onQuickAdd(day.date)}>
            <Plus />
            Add session
          </DropdownMenuItem>
        )}
        {onChangeGym && (
          <DropdownMenuItem onSelect={() => onChangeGym(day.date)}>
            <MapPin />
            Change location
          </DropdownMenuItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  ) : null;

  return (
    <Card
      className={cn(
        "gap-3 py-4",
        today && "border-primary ring-1 ring-primary/30"
      )}
    >
      {!hideHeader && (
        <CardHeader className="pb-0">
          <div className="flex items-center justify-between gap-2">
            <CardTitle className="text-base">
              {weekdayLabel}{" "}
              <span className="text-sm font-normal text-muted-foreground">
                {formatDateShort(day.date)}
              </span>
            </CardTitle>
            <div className={cn("flex items-center gap-1", (overflowMenu || onCollapse) && "-my-2 -mr-2")}>
              <Badge variant={statusCfg.variant} className={cn("text-[10px]", statusCfg.className)}>
                {statusCfg.label}
              </Badge>
              {overflowMenu}
              {onCollapse && (
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-11 shrink-0 text-muted-foreground"
                  aria-label="Collapse day"
                  aria-expanded={true}
                  onClick={onCollapse}
                >
                  <ChevronUp className="size-5" />
                </Button>
              )}
            </div>
          </div>
        </CardHeader>
      )}

      {/* A335 — px-3: the session rows carry their own px-3, so their text
          lines up with the header (px-6) and nothing is boxed twice. */}
      <CardContent className="space-y-2 px-3">
        {day.prev_other_activity_reduce && !hasOtherActivity(day) && (
          <div className="flex items-center gap-2 rounded-lg border border-dashed border-warning/40 p-3 text-xs text-muted-foreground">
            <Zap className="size-3.5 shrink-0 text-warning" aria-hidden="true" />
            Other activity yesterday — consider going easy today
          </div>
        )}

        {/* Other activity cards — one per slot (B276), shown alongside sessions */}
        {normalizeOtherActivities(day).map((activity, idx) => (
          <OtherActivityBlock
            key={activity.slot ?? `oa-${idx}`}
            date={day.date}
            activity={activity}
            onComplete={onCompleteOtherActivity}
            onUndo={onUndoOtherActivity}
            onEdit={onEditOtherActivity}
            onRemove={onRemoveOtherActivity}
          />
        ))}

            {/* Outdoor session card — when spot is set */}
            {day.outdoor_spot_name && (
              <div className="space-y-2">
                <div
                  className={cn(
                    "flex items-center gap-2 rounded-lg border border-dashed border-success/40 p-3 text-sm",
                    hasExpandableOutdoor && "cursor-pointer"
                  )}
                  onClick={hasExpandableOutdoor ? () => setOutdoorExpanded(v => !v) : undefined}
                  {...(hasExpandableOutdoor && {
                    // F40 — un div cliccabile senza semantica: niente focus,
                    // niente tastiera, invisibile agli screen reader.
                    role: "button",
                    tabIndex: 0,
                    "aria-expanded": outdoorExpanded,
                    onKeyDown: (e: React.KeyboardEvent) => {
                      if (e.key === " " || e.key === "Enter") {
                        e.preventDefault();
                        setOutdoorExpanded((v) => !v);
                      }
                    },
                  })}
                >
                  <Mountain className="size-4 text-success" />
                  <span className="font-medium">{day.outdoor_spot_name}</span>
                  <Badge variant="outline" className="text-[10px]">
                    {day.outdoor_discipline ?? "outdoor"}
                  </Badge>
                  {hasExpandableOutdoor && (
                    outdoorExpanded
                      ? <ChevronUp className="size-4 text-muted-foreground ml-auto" />
                      : <ChevronDown className="size-4 text-muted-foreground ml-auto" />
                  )}
                </div>
                {/* B396 — outdoor actions ≥44px tall, like the session's. */}
                <div className="flex flex-wrap items-center gap-1.5">
                  {day.outdoor_session_status === "done" ? (
                    <>
                      <Badge variant="outline" className="text-[10px] border-success/30 bg-success/15 text-success">
                        <span>Completed</span>
                        {hasExpandableOutdoor && (
                          <span> · {outdoorRoutes!.length} {routeLabel}</span>
                        )}
                        {outdoorDurationMinutes != null && outdoorDurationMinutes > 0 ? (
                          <span> · {outdoorDurationMinutes} min</span>
                        ) : (
                          <span className="opacity-70"> · ~120 min</span>
                        )}
                      </Badge>
                      {outdoorLoadScore != null && outdoorLoadScore > 0 && (
                        <Badge variant="outline" className="text-[10px]">
                          Load: {outdoorLoadScore}
                        </Badge>
                      )}
                      {hasQuaderno && <QuadernoButton date={day.date} />}
                      {onEditOutdoor && (
                        <Button
                          size="sm"
                          variant="ghost"
                          className="min-h-[44px] text-xs text-muted-foreground ml-auto"
                          onClick={() => onEditOutdoor(day.date)}
                        >
                          <Pencil className="size-3.5 mr-1" />
                          Edit
                        </Button>
                      )}
                      {/* B403 — two taps, like Remove: one stray tap used to erase the
                          whole day's routes. Now it only un-ticks the day; the routes stay. */}
                      {onUndoOutdoor && !confirmUndo && (
                        <Button
                          size="sm"
                          variant="ghost"
                          className={cn("min-h-[44px] text-xs text-muted-foreground", !onEditOutdoor && "ml-auto")}
                          onClick={() => setConfirmUndo(true)}
                        >
                          <Undo2 className="size-3.5 mr-1" />
                          Undo completion
                        </Button>
                      )}
                      {onUndoOutdoor && confirmUndo && (
                        <div className="flex basis-full flex-wrap items-center justify-end gap-1">
                          <span className="text-xs text-muted-foreground">Mark as not done? Your routes stay logged.</span>
                          <Button size="sm" variant="ghost" className="min-h-[44px] px-3 text-xs" onClick={() => setConfirmUndo(false)}>
                            Cancel
                          </Button>
                          <Button size="sm" variant="outline" className="min-h-[44px] px-3 text-xs" onClick={() => { setConfirmUndo(false); onUndoOutdoor(day.date); }}>
                            Mark not done
                          </Button>
                        </div>
                      )}
                    </>
                  ) : (
                    <>
                      <Button
                        asChild
                        size="sm"
                        className="min-h-[44px] text-xs bg-success text-surface-base hover:bg-success/90"
                      >
                        <Link href={`/outdoor/${day.date}?spot=${encodeURIComponent(day.outdoor_spot_name ?? "")}&discipline=${day.outdoor_discipline ?? "lead"}`}>
                          <Mountain className="size-3 mr-1" />
                          Open outdoor day
                        </Link>
                      </Button>
                      {onLogOutdoor && (
                        <Button
                          size="sm"
                          variant="outline"
                          className="min-h-[44px] text-xs text-success border-success/30 hover:bg-success/15 hover:text-success"
                          onClick={() => onLogOutdoor(day.date)}
                        >
                          <ClipboardList className="size-3 mr-1" />
                          Log routes
                        </Button>
                      )}
                      {onRemoveOutdoor && !confirmRemove && (
                        <Button
                          size="sm"
                          variant="ghost"
                          className="min-h-[44px] text-xs text-muted-foreground"
                          onClick={() => setConfirmRemove(true)}
                        >
                          <X className="size-3 mr-1" />
                          Remove
                        </Button>
                      )}
                      {onRemoveOutdoor && confirmRemove && (
                        <div className="flex items-center gap-1">
                          <span className="text-xs text-muted-foreground">Remove from plan?</span>
                          <Button size="sm" variant="ghost" className="min-h-[44px] px-3 text-xs" onClick={() => setConfirmRemove(false)}>
                            Cancel
                          </Button>
                          <Button size="sm" variant="destructive" className="min-h-[44px] px-3 text-xs" onClick={() => { setConfirmRemove(false); onRemoveOutdoor(day.date); }}>
                            Remove
                          </Button>
                        </div>
                      )}
                    </>
                  )}
                </div>
                {/* Expanded outdoor route details */}
                {outdoorExpanded && hasExpandableOutdoor && (
                  <div className="space-y-1.5 rounded-lg border border-success/20 bg-success/5 p-3">
                    {outdoorRoutes!.map((route, idx) => {
                      const hasNotes = route.attempts.some(a => a.notes);
                      return (
                        <div key={idx} className="flex items-center gap-1.5 text-xs">
                          <span className="font-mono font-medium w-10 shrink-0">{route.grade}</span>
                          <span className="truncate flex-1 text-muted-foreground">{route.name}</span>
                          <div className="flex flex-wrap items-center gap-1 justify-end">
                            {route.attempts.map((a, ai) => {
                              return (
                                <span
                                  key={ai}
                                  title={attemptLabel(a)}
                                  className={cn(
                                    "inline-block size-2 rounded-full",
                                    attemptBgClass(a)
                                  )}
                                />
                              );
                            })}
                          </div>
                          {hasNotes && (
                            <span title={route.attempts.filter(a => a.notes).map(a => a.notes).join("; ")}>💬</span>
                          )}
                        </div>
                      );
                    })}
                    <div className="text-[10px] text-muted-foreground pt-1.5 mt-1 border-t border-success/20">
                      {outdoorRoutes!.length} {routeLabel}
                      {(() => {
                        const maxR = outdoorRoutes!.reduce((best, r) => {
                          const rank = GRADE_ORDER.indexOf(r.grade);
                          return rank > best.rank ? { grade: r.grade, rank } : best;
                        }, { grade: "", rank: -1 });
                        return maxR.grade ? ` · max ${maxR.grade}` : "";
                      })()}
                    </div>
                  </div>
                )}

                {/* A265 — grades, burns and rests for the day. Read-only once
                    the day is done: past sessions are immutable. */}
                {(onSetOutdoorPlan || day.outdoor_plan) && (
                  <PitchLadderCard
                    plan={day.outdoor_plan}
                    readOnly={day.outdoor_session_status === "done"}
                    generating={outdoorPlanGenerating}
                    saving={outdoorPlanSaving}
                    onGenerate={
                      onGenerateOutdoorPlan
                        ? (dayType) => onGenerateOutdoorPlan(day.date, dayType)
                        : undefined
                    }
                    onSave={
                      onSetOutdoorPlan
                        ? (plan) => onSetOutdoorPlan(day.date, plan)
                        : undefined
                    }
                  />
                )}
              </div>
            )}

            {/* Outdoor slot placeholder — planner-generated, no details yet */}
            {!day.outdoor_spot_name && day.outdoor_slot && (
              <div className="flex items-center gap-2 rounded-lg border border-dashed border-success/40 p-3 text-sm">
                <Mountain className="size-4 text-success" />
                <span className="font-medium">Outdoor day</span>
                <span className="text-xs text-muted-foreground">
                  {onQuickAdd ? "Use ⋯ › Add session to set your spot" : "Set your spot with Add session"}
                </span>
              </div>
            )}

            {/* Regular sessions — A335: rows split by a divider, not cards. */}
            {day.sessions.length > 0 && (
              <div className="divide-y divide-border-subtle" data-testid="day-session-rows">
              {day.sessions.map((session, idx) => (
                <SessionCard
                  key={`${session.session_id}-${idx}`}
                  session={session}
                  date={day.date}
                  gyms={gyms}
                  homeEquipment={homeEquipment}
                  weekPlan={weekPlan}
                  sessionIndex={idx}
                  onMarkDone={onMarkDone ? () => onMarkDone(session.session_id) : undefined}
                  onMarkSkipped={
                    onMarkSkipped ? () => onMarkSkipped(session.session_id) : undefined
                  }
                  onUndo={onUndo ? () => onUndo(session.session_id) : undefined}
                  onMove={
                    onMoveSession && session.status !== "done" && session.status !== "skipped"
                      ? () => onMoveSession(day.date, session.slot, session.session_id)
                      : undefined
                  }
                  onRemove={
                    onRemoveSession && session.status !== "done" && session.status !== "skipped"
                      ? () => onRemoveSession(session.session_id, session.slot)
                      : undefined
                  }
                  onReplan={
                    onReplan && session.status !== "done" && session.status !== "skipped"
                      ? () => onReplan(day.date, idx)
                      : undefined
                  }
                  onSessionUpdated={onSessionUpdated}
                  keyRole={keyRoleFor(keyStatus, day.date, session.slot)}
                  alerts={alertsForSession(guardWarnings, weekPlan, day.date, session)}
                  focusCue={dailyCue?.session === session ? dailyCue.text : undefined}
                  highlight={idx === highlightIdx}
                />
              ))}
              </div>
            )}

            {/* Free sessions (A138) */}
            {freeSessions && freeSessions.length > 0 && freeSessions.map((fs) => {
              const surfaceName = fs.surface === "gym_boulder" ? "Gym Boulder" :
                fs.surface === "board_kilter" ? "Kilter" :
                fs.surface === "board_moonboard" ? "Moon" :
                fs.surface === "board_other" ? "Board" :
                fs.surface === "gym_routes" ? "Lead" :
                fs.surface === "circuit_core" ? "Core Circuit" : fs.surface;
              const isCircuit = typeof fs.surface === "string" && fs.surface.startsWith("circuit_");
              const presetLabel = isCircuit
                ? ""
                : fs.preset_id
                  ? fs.preset_id.replace("free_", "").replace("lead_", "").replace(/_/g, " ").replace(/\b\w/g, (c: string) => c.toUpperCase())
                  : "Free";
              const climbType = fs.surface === "gym_routes" ? "routes" : "boulders";
              const total = fs.summary?.total_climbs ?? 0;
              const sentCount = (fs.summary?.flashed ?? 0) + (fs.summary?.sent ?? 0);
              const triedCount = fs.summary?.attempted ?? 0;
              const maxSent = fs.summary?.max_grade_sent;
              const maxAttempted = fs.summary?.max_grade_attempted;
              const showTriedGrade = maxAttempted && maxAttempted !== maxSent;
              return (
                <div key={fs.id} className="flex items-center gap-2 rounded-lg border border-dashed border-activity-free/40 p-3 text-sm">
                  <Grip className="size-4 text-activity-free shrink-0" />
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-medium truncate">Free: {surfaceName} {presetLabel}</span>
                      <Badge variant="outline" className="text-[10px] shrink-0 border-success/30 bg-success/15 text-success">
                        Done
                      </Badge>
                      {onDeleteFreeSession && (
                        <Button
                          size="icon"
                          variant="ghost"
                          aria-label="Delete free session"
                          className="-m-2.5 ml-auto size-11 text-muted-foreground hover:text-danger shrink-0"
                          onClick={() => {
                            if (confirm("Delete this free session?")) {
                              onDeleteFreeSession(fs.id);
                            }
                          }}
                        >
                          <X className="size-3.5" />
                        </Button>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                      <span className="text-xs text-muted-foreground">
                        {isCircuit ? (
                          <>
                            {fs.circuit?.completed_exercises ?? 0} exercises
                            {fs.duration_minutes != null && fs.duration_minutes > 0
                              ? ` · ${fs.duration_minutes} min`
                              : fs.duration_minutes === 0 ? " · < 1 min" : ""}
                            {fs.overall_feel && ` · ${fs.overall_feel.charAt(0).toUpperCase() + fs.overall_feel.slice(1)}`}
                          </>
                        ) : (
                          <>
                            {total} {climbType}
                            {sentCount > 0 && ` · ${sentCount} sent`}
                            {triedCount > 0 && ` · ${triedCount} tried`}
                            {maxSent && ` · max ${maxSent}`}
                            {showTriedGrade && ` · tried ${maxAttempted}`}
                            {fs.duration_minutes != null && fs.duration_minutes > 0
                              ? ` · ${fs.duration_minutes} min`
                              : fs.duration_minutes === 0 ? " · < 1 min" : ""}
                          </>
                        )}
                      </span>
                      {fs.load_score != null && fs.load_score > 0 && (
                        <Badge variant="outline" className="text-[10px]">
                          Load: {fs.load_score}
                        </Badge>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}

            {/* Add-on button: show after all sessions if any engine session is done */}
            {day.sessions.some((s) => s.status === "done") && (
              <Link
                href={`/free-session?context=add_on&date=${day.date}`}
                className="inline-flex min-h-[44px] items-center gap-1.5 px-3 text-xs text-muted-foreground hover:text-primary transition-colors"
              >
                <Plus className="size-3" />
                Log Free Session
              </Link>
            )}

            {/* Rest — only when nothing else */}
            {!hasOtherActivity(day) && !day.outdoor_spot_name && !day.outdoor_slot && day.sessions.length === 0 && (!freeSessions || freeSessions.length === 0) && (
              <p className="px-3 text-xs text-muted-foreground italic">
                Rest
              </p>
            )}

        {/* Action buttons — A308: one primary action; Add session and Change
            location sit in the overflow menu (header, or here when the header
            is hidden). */}
        {(onReplan || (hideHeader && hasOverflow)) && (
          <div className="flex items-center gap-1.5 pt-1">
            {/* A283 — il gate `day.sessions.length <= 1` faceva sparire "Change
                plan" proprio sui giorni a due sessioni, che con l'allenamento
                spezzato sono la norma e non l'eccezione. */}
            {onReplan && (
              <Button
                variant="ghost"
                className="h-11 flex-1 justify-start px-3 text-sm"
                onClick={() => onReplan(day.date)}
              >
                <RefreshCw className="size-4 mr-1.5" />
                Change plan
              </Button>
            )}
            {hideHeader && <div className="ml-auto">{overflowMenu}</div>}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

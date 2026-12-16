"use client";

import dynamic from "next/dynamic";

import { Suspense, useEffect, useState, useCallback, useRef, useMemo } from "react";
import { useAuth } from "@clerk/nextjs";
import { useQueryClient } from "@tanstack/react-query";
import { TopBar } from "@/components/layout/top-bar";
import { WeekGrid } from "@/components/training/week-grid";
import { PausedBanner } from "@/components/training/paused-banner";
import { WeekSkeleton } from "@/components/training/week-skeleton";
import { DayCard } from "@/components/training/day-card";
import { PastDayRow } from "@/components/training/past-day-row";
import { isDayCollapsed, isPastDay, pastDaySummary, weekFocusStep, type FreeSessionLike } from "@/lib/day-layout";
import { SkippedTestsCard, skippedTestsVisible } from "@/components/training/skipped-tests-card";
import { RetestStatusCard, retestStatusVisible } from "@/components/training/retest-status-card";
import { WeekProgressBar } from "@/components/training/week-progress-bar";
import { KeySessionsCard } from "@/components/training/key-sessions-card";
import { KeyConflictDialog } from "@/components/training/key-conflict-dialog";
import { useKeyConflictGate } from "@/lib/hooks/use-key-conflict-gate";
import { hasKeyIssues, keyDays } from "@/lib/key-sessions";
import { computeCurrentWeek } from "@/lib/phase-progress";
import { UnmetStimulusCard } from "@/components/training/unmet-stimulus-card";
import { WeekAlertsCard } from "@/components/training/week-alerts-card";
import { ReducedWeekCard } from "@/components/training/reduced-week-card";
const QuickAddDialog = dynamic(() => import("@/components/training/quick-add-dialog").then((m) => m.QuickAddDialog), { ssr: false });
const ReplanDialog = dynamic(() => import("@/components/training/replan-dialog").then((m) => m.ReplanDialog), { ssr: false });
const MoveSessionDialog = dynamic(() => import("@/components/training/move-session-dialog").then((m) => m.MoveSessionDialog), { ssr: false });
const GymPickerDialog = dynamic(() => import("@/components/training/gym-picker-dialog").then((m) => m.GymPickerDialog), { ssr: false });
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import Link from "next/link";
import { ChevronLeft, ChevronRight, ChevronDown, BarChart3, Check, NotebookText } from "lucide-react";
// A332: the dialog + the "last time" treadmill settings of its cardio rows.
const FeedbackDialog = dynamic(() => import("@/components/training/session-feedback-dialog").then((m) => m.SessionFeedbackDialog), { ssr: false });
import { useRouter, useSearchParams } from "next/navigation";
import { applyOverride, quickAddSession,
  ApiError, addExerciseToSession, apiErrorDetail, applyEvents, checkKeyConflicts, postFeedback, getOutdoorLogByDate, deleteFreeSession, getPitchLadder, setOutdoorPlan } from "@/lib/api";
import { STALE_PLAN_MESSAGE } from "@/lib/plan-revision";
import { useUserState } from "@/lib/hooks/queries/use-user-state";
import { useWeekPlan } from "@/lib/hooks/queries/use-week-plan";
import { useFreeSessionsForDates } from "@/lib/hooks/queries/use-free-session";
import { useOutdoorDoneDays } from "@/lib/hooks/queries/use-outdoor-sessions";
import { useQuaderno } from "@/lib/hooks/queries/use-outdoor";
import { fetchOutdoorSpots } from "@/lib/hooks/queries/use-outdoor";
import { useWeekEvents } from "@/lib/hooks/use-week-events";
import { showAutoReschedules } from "@/lib/auto-reschedule";
import { queueOrWarn } from "@/lib/outbox-feedback";
import { queryKeys } from "@/lib/query-keys";
import { invalidateFreeSessionHistory, invalidateOutdoor } from "@/lib/invalidation";
import { siblingsOf, writeWeekCache, type WeekSiblings } from "@/lib/week-cache";
import { alertMessagesFor, ACTION_ALERT_TOAST, describeActionAlerts, sessionAlertsOfDay } from "@/lib/week-alerts";
import { buildDialogFeedbackItems, extractFeedbackExercises, sessionEstimatedMinutes } from "@/lib/feedback-items";
import { resolveOutdoorLogTarget } from "@/lib/outdoor-log-target";
import { needsCragPicker, sessionsOfDay } from "@/lib/outdoor-crag-choice";
import { OutdoorCragPicker } from "@/components/training/outdoor-crag-picker";
import { toast } from "sonner";
import { scrollBehavior, useTabReselect, weekReselectAction } from "@/lib/tab-reselect";
const OutdoorLogForm = dynamic(() => import("@/components/training/OutdoorLogForm"), { ssr: false });
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { WeekPlan, DayPlan, Macrocycle, OutdoorSpot, OutdoorSession, Phase, OutdoorDayType, OutdoorPitchLadder, KeyStatus, KeyProposal, KeyTopup, SessionPain, LimitProblemDraft } from "@/lib/types";
import { boulderGradeSystemOf } from "@/lib/gradeUtils";
import { withFeedbackContract, type MeasureValues } from "@/lib/measured-feedback";
import {
  Drawer,
  DrawerContent,
  DrawerHeader,
  DrawerTitle,
} from "@/components/ui/drawer";

import { getPhaseName } from "@/lib/phase-labels";
import { completeOtherActivityEvent, moveSessionEvent, removeOtherActivityEvent, removeOutdoorEvent, removeSessionEvent, undoOtherActivityEvent, undoOutdoorEvent } from "@/lib/week-events";

/** Returns today's date in YYYY-MM-DD format */
function todayISO(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function WeekContent() {
  const { isLoaded: authReady } = useAuth();
  // A335 — `/week?date=YYYY-MM-DD` lands on that day (the «Tomorrow» card on
  // /today, the pre-start hero), opening it if it is a folded past day.
  const focusDate = useSearchParams().get("date");
  const qc = useQueryClient();
  const [weekNum, setWeekNum] = useState(0); // 0 = current week (also the cache key)
  const stateQuery = useUserState(authReady);
  // B386 — only /week (forward arrow) prefetches the next week, on idle.
  const weekQuery = useWeekPlan(weekNum, authReady, { prefetchNext: true });
  const weekPlan = weekQuery.data?.week_plan ?? null;
  // B257: a past week with no saved plan fails closed (immutable, never
  // regenerated) — show an explicit message instead of a generic empty state.
  const pastWeekUnavailable = weekQuery.data?.past_week_unavailable ?? false;
  const phaseId = weekQuery.data?.phase_id ?? null;
  // A286 — la barra di navigazione si smontava a ogni cambio settimana (il
  // numero veniva solo dalla risposta, assente mentre carica). Teniamo l'ultimo
  // numero noto e, se stiamo caricando una settimana richiesta esplicitamente,
  // mostriamo QUELLA: la barra resta montata e il caricamento si vede solo nel
  // contenuto.
  const [lastKnownWeekNum, setLastKnownWeekNum] = useState(1);
  const serverWeekNum = weekQuery.data?.week_num;
  useEffect(() => {
    if (serverWeekNum != null) setLastKnownWeekNum(serverWeekNum);
  }, [serverWeekNum]);
  const displayWeekNum = serverWeekNum ?? (weekNum > 0 ? weekNum : lastKnownWeekNum);
  const macrocycle = (stateQuery.data?.macrocycle as Macrocycle | undefined) ?? null;
  const gyms = useMemo<Array<{ gym_id?: string; name: string; equipment: string[] }>>(() => {
    const eq = stateQuery.data?.equipment as Record<string, unknown> | undefined;
    return (eq?.gyms as Array<{ gym_id?: string; name: string; equipment: string[] }>) ?? [];
  }, [stateQuery.data]);
  const homeEquipment = useMemo<string[]>(() => {
    const eq = stateQuery.data?.equipment as Record<string, unknown> | undefined;
    return (eq?.home as string[]) ?? [];
  }, [stateQuery.data]);
  const currentGrade = useMemo<string | null>(() => {
    const goal = stateQuery.data?.goal as { current_grade?: string } | undefined;
    return goal?.current_grade ?? null;
  }, [stateQuery.data]);
  const loading = (stateQuery.isLoading || weekQuery.isLoading) && authReady;
  const queryError = stateQuery.error || weekQuery.error;
  const [error, setErrorState] = useState<string | null>(null);
  // B371: a stale-plan 409 is not a page error — the watcher refetches the
  // week and toasts; hiding the plan behind an error box would be wrong.
  const setError = useCallback(
    (msg: string | null) => setErrorState(msg === STALE_PLAN_MESSAGE ? null : msg),
    [],
  );

  /** Update the cached week plan after a mutation. */
  const updateWeekCache = useCallback(
    (newWeekPlan: WeekPlan, siblings?: WeekSiblings) => {
      // A245 G-2 (F34): keeps week(0) and week(<server num>) in step.
      // A294 / A301: and the key status + guard alerts the response carried
      // (undefined = keep).
      writeWeekCache(qc, weekNum, newWeekPlan, siblings);
    },
    [qc, weekNum],
  );

  /** F6 — done/skip/undo passano da qui: coda FIFO + snapshot fresco. */
  const runWeekEvents = useWeekEvents(weekNum);
  /** A294 — confirm before a custom session takes a key session's place. */
  const keyGate = useKeyConflictGate();
  const keyStatus: KeyStatus | null = weekQuery.data?.key_status ?? null;
  /** A301 — the week's guard alerts (sibling of week_plan, never persisted). */
  const guardWarnings = weekQuery.data?.guard_warnings ?? null;

  /** Force refetch of state + current week. */
  const refetchAll = useCallback(() => {
    qc.invalidateQueries({ queryKey: queryKeys.state });
    qc.invalidateQueries({ queryKey: queryKeys.week(weekNum) });
    // A245 G-3 (F36): progression rewrites working_loads, so any resolved
    // session in cache is now showing pre-feedback numbers.
    qc.invalidateQueries({ queryKey: queryKeys.sessionResolveAll });
  }, [qc, weekNum]);
  const [replanDate, setReplanDate] = useState<string | null>(null);
  const [replanSessionIndex, setReplanSessionIndex] = useState<number | undefined>(undefined);
  const [quickAddDate, setQuickAddDate] = useState<string | null>(null);
  const [moveSession, setMoveSession] = useState<{
    date: string;
    slot: string;
    sessionId: string;
  } | null>(null);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [feedbackSessionId, setFeedbackSessionId] = useState<string | null>(null);
  const [feedbackDate, setFeedbackDate] = useState<string | null>(null);
  const [changeGymDate, setChangeGymDate] = useState<string | null>(null);
  const [outdoorLogDate, setOutdoorLogDate] = useState<string | null>(null);
  const [outdoorEditDate, setOutdoorEditDate] = useState<string | null>(null);
  const [outdoorSpots, setOutdoorSpots] = useState<OutdoorSpot[]>([]);
  // A286 E4 — vedi useOutdoorDoneDays più sotto: erano tre useState riempiti da
  // un effetto keyato su weekPlan, che rifetchava a ogni azione dell'utente.
  const weekRouter = useRouter();
  const dayRefs = useRef<Record<string, HTMLDivElement | null>>({});

  // A335 (D289-3 d) — the past days the athlete opened (date → open).
  // Days before today are folded to one line otherwise.
  const [openedPast, setOpenedPast] = useState<Record<string, boolean>>({});
  const setPastOpen = useCallback((date: string, open: boolean) => {
    setOpenedPast((o) => (!!o[date] === open ? o : { ...o, [date]: open }));
  }, []);

  const handleDayClick = useCallback((date: string) => {
    // A335 — a folded past day picked in the grid opens; scroll once it has.
    if (isPastDay(date, todayISO())) setPastOpen(date, true);
    requestAnimationFrame(() => {
      dayRefs.current[date]?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
    });
  }, [setPastOpen]);

  // A308 — notes section open/closed per week (undefined = the default) and a
  // tick that re-counts the notes after a dismiss.
  const [notesOpen, setNotesOpen] = useState<Record<string, boolean>>({});
  const [, setNotesTick] = useState(0);
  // A308 — land on today's card the first time the current week loads. Once
  // only, and never if the user has already scrolled.
  const autoScrolledRef = useRef(false);
  // A335 — the ?date= this page has already landed on (or given up on).
  const [focusDone, setFocusDone] = useState<string | null>(null);
  const focusPending = !!focusDate && focusDone !== focusDate;

  // React Query handles fetching via useUserState + useWeekPlan(weekNum).
  // Changing weekNum swaps the cache key; RQ shows cached data instantly and refetches in background.

  // A286 E4 — le giornate outdoor "done" passano dalla cache di React Query,
  // condivisa con /today: stessa chiave, nessuna richiesta doppia.
  const outdoorDoneDates = useMemo(
    () =>
      weekPlan?.weeks
        .flatMap((w) => w.days)
        .filter((d) => d.outdoor_session_status === "done")
        .map((d) => d.date) ?? [],
    [weekPlan],
  );
  const {
    routesMap: outdoorRoutesMap,
    durationMap: outdoorDurationMap,
    loadMap: outdoorLoadMap,
    totalLoad: weekOutdoorLoad,
  } = useOutdoorDoneDays(outdoorDoneDates, !!weekPlan);
  // A321 — days the athlete's quaderno covers (none for users without one).
  const { data: quaderno } = useQuaderno(outdoorDoneDates.length > 0);
  const quadernoDays = quaderno?.available ? quaderno.days : undefined;

  // A245 F-5 (F15): was a hand-rolled Promise.all over 7 days in an effect
  // keyed on [weekPlan]. structuralSharing is off, so every mutation produced a
  // fresh reference and refired all 7 requests, uncached, on every action —
  // and again on every today→week→today navigation. Now cache-backed, sharing
  // the same per-date keys as /today.
  const weekDates = useMemo(
    () => weekPlan?.weeks.flatMap((w) => w.days).map((d) => d.date) ?? [],
    [weekPlan],
  );
  const { sessions: allFreeSessions, isSettled: freeSessionsLoaded } =
    useFreeSessionsForDates(weekDates, authReady);
  const freeSessionsByDate = useMemo(() => {
    const map: Record<string, Array<Record<string, unknown>>> = {};
    for (const fs of allFreeSessions as Array<Record<string, unknown>>) {
      const d = fs.date as string | undefined;
      if (d) (map[d] ??= []).push(fs);
    }
    return map;
  }, [allFreeSessions]);

  const totalWeeks = macrocycle?.total_weeks ?? 0;
  /**
   * A308 — the athlete's real week in the cycle, computed as /plan does
   * (pause-aware). The week picker used the *viewed* week as "current", so
   * after browsing back to week 3 it looked like week 3 was now.
   */
  const currentMacroWeek = macrocycle ? computeCurrentWeek(macrocycle) : null;

  /** Build array mapping week number (1-based) to phase info */
  const weekPhaseMap: Array<{ weekNum: number; phase: Phase }> = (() => {
    if (!macrocycle) return [];
    const result: Array<{ weekNum: number; phase: Phase }> = [];
    let w = 1;
    for (const phase of macrocycle.phases) {
      for (let i = 0; i < phase.duration_weeks; i++) {
        result.push({ weekNum: w, phase });
        w++;
      }
    }
    return result;
  })();

  /** Navigate directly to a specific week (React Query handles the fetch via cache key swap). */
  const handleGoToWeek = (wn: number) => {
    setWeekPickerOpen(false);
    if (wn === displayWeekNum) return;
    setWeekNum(wn);
  };

  const handlePrevWeek = () => {
    if (displayWeekNum <= 1) return;
    setWeekNum(displayWeekNum - 1);
  };

  const handleNextWeek = () => {
    if (totalWeeks > 0 && displayWeekNum >= totalWeeks) return;
    setWeekNum(displayWeekNum + 1);
  };

  /** Handle replan: call override API and update week plan */
  async function handleReplanApply(rdata: {
    intent: string;
    location: string;
    gym_id?: string;
    session_index?: number;
    // B360 — la falesia scelta nel dialog
    spot_id?: string;
    spot_name?: string;
    whole_day?: boolean;
  }) {
    if (!weekPlan || !replanDate) return;
    setError(null);
    try {
      const result = await applyOverride({
        intent: rdata.intent,
        location: rdata.location,
        reference_date: replanDate,
        target_date: replanDate,
        gym_id: rdata.gym_id,
        phase_id: phaseId ?? undefined,
        week_plan: weekPlan,
        session_index: rdata.session_index,
        spot_id: rdata.spot_id,
        spot_name: rdata.spot_name,
        whole_day: rdata.whole_day,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
      // A315 — the override took a key session away and the engine put it
      // back elsewhere: toast + Undo (through the serialized events queue).
      showAutoReschedules(result.auto_reschedules, runWeekEvents);
      // A301: the override replaced its slot and nothing else. Its notes and
      // the alerts that involve it are a heads-up, never an error (an error
      // here used to hide the whole plan behind a red box).
      const alert = describeActionAlerts(result.warnings, "Changed");
      if (alert) toast(alert.title, { id: ACTION_ALERT_TOAST, description: alert.description, duration: 10000 });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update plan");
    } finally {
      setReplanDate(null);
      setReplanSessionIndex(undefined);
    }
  }

  /** Handle quick-add: call quick-add API and update week plan */
  async function handleQuickAddApply(rdata: {
    session_id: string;
    slot: string;
    location: string;
    gym_id?: string;
  }) {
    if (!weekPlan || !quickAddDate) return;
    setError(null);
    try {
      // A301: the session goes in exactly as picked — nothing is eased and
      // there is nothing to force. What the recovery guards object to comes
      // back as alerts: a toast now, badges on the cards and the week's list.
      const result = await quickAddSession({
        session_id: rdata.session_id,
        target_date: quickAddDate,
        slot: rdata.slot,
        location: rdata.location,
        gym_id: rdata.gym_id,
        phase_id: phaseId ?? undefined,
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
      const alert = describeActionAlerts(result.warnings);
      if (alert) toast(alert.title, { id: ACTION_ALERT_TOAST, description: alert.description, duration: 10000 });
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Failed to add session";
      if (msg.includes("already occupied")) {
        setError("That time slot is already taken. Try a different slot or day.");
      } else {
        setError(msg);
      }
    } finally {
      setQuickAddDate(null);
    }
  }

  /** A207: quick-add a user-built custom session via apply_events. */
  async function handleQuickAddCustomApply(rdata: {
    custom_session_id: string;
    slot: string;
    location: string;
    gym_id?: string;
  }) {
    if (!weekPlan || !quickAddDate) return;
    setError(null);
    const plan = weekPlan;
    const event = {
      event_type: "add_custom_session",
      custom_session_id: rdata.custom_session_id,
      target_date: quickAddDate,
      slot: rdata.slot,
      location: rdata.location,
      gym_id: rdata.gym_id,
    };
    setQuickAddDate(null);
    // A294: dry run first — a custom that takes a key session's place asks
    // for a confirm (never a block).
    await keyGate.gate(
      () => checkKeyConflicts({ events: [event], week_plan: plan }),
      async () => {
        try {
          const result = await applyEvents({ events: [event], week_plan: plan });
          updateWeekCache(result.week_plan, siblingsOf(result));
          showAutoReschedules(result.auto_reschedules, runWeekEvents);
          // A301: the custom goes in as built; what it trips is an alert.
          const alert = describeActionAlerts(alertMessagesFor(result.guard_warnings, event.target_date, event.slot, result.week_plan));
          if (alert) toast(alert.title, { id: ACTION_ALERT_TOAST, description: alert.description, duration: 10000 });
        } catch (e) {
          const msg = e instanceof Error ? e.message : "Failed to add custom session";
          if (msg.includes("already occupied")) {
            setError("That time slot is already taken. Try a different slot or day.");
          } else {
            setError(msg);
          }
        }
      },
    );
  }

  /** A294: one-tap re-schedule of a missed key session (validated server-side). */
  async function handleApplyKeyProposal(p: KeyProposal) {
    setError(null);
    try {
      await runWeekEvents([p.apply.event]);
      toast("Key session re-scheduled", {
        description: `${p.session_name} on ${p.date}`,
        duration: 6000,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to re-schedule the key session");
    }
  }

  /** A325: one drill short of the technique key — add it to a planned session. */
  async function handleApplyKeyTopup(t: KeyTopup) {
    if (!weekPlan) return;
    setError(null);
    try {
      const result = await addExerciseToSession({ ...t.apply.body, week_plan: weekPlan });
      updateWeekCache(result.week_plan, siblingsOf(result));
      toast(`${t.exercise_name} added`, {
        description: `${t.session_name}, right after the warm-up`,
        duration: 6000,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to add the drill");
    }
  }

  /** Handle move session: call events API with move_session event */
  async function handleMoveApply(data: { to_date: string; to_slot: string }) {
    if (!weekPlan || !moveSession) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [
          moveSessionEvent({
            session_ref: moveSession.sessionId,
            from_date: moveSession.date,
            from_slot: moveSession.slot,
            to_date: data.to_date,
            to_slot: data.to_slot,
          }),
        ],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
      showAutoReschedules(result.auto_reschedules, runWeekEvents);
      // A301: the move is applied as asked; what it trips is an alert.
      const alert = describeActionAlerts(alertMessagesFor(result.guard_warnings, data.to_date, data.to_slot, result.week_plan), "Moved");
      if (alert) toast(alert.title, { id: ACTION_ALERT_TOAST, description: alert.description, duration: 10000 });
    } catch (e) {
      // A301: a refused move (422 — e.g. onto a done or skipped slot) is a
      // toast; the page keeps showing the week instead of an error screen.
      if (e instanceof ApiError && e.status === 422) {
        toast.error("Session not moved", { description: apiErrorDetail(e, "That slot cannot take this session.") });
      } else {
        setError(e instanceof Error ? e.message : "Failed to move session");
      }
    } finally {
      setMoveSession(null);
    }
  }

  /** Complete other activity with feedback + optional duration (B127/B276) */
  async function handleCompleteOtherActivity(date: string, slot: string | undefined, feedback: string, durationMinutes?: number) {
    if (!weekPlan) return;
    setError(null);
    try {
      const ev = completeOtherActivityEvent(date, slot, feedback, durationMinutes);
      const result = await applyEvents({
        events: [ev],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to complete activity");
    }
  }

  /** Edit a completed other-activity (B127/B276) */
  async function handleEditOtherActivity(date: string, slot: string | undefined, fields: { activity_name?: string; feedback?: string; duration_minutes?: number }) {
    if (!weekPlan) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [{ event_type: "edit_other_activity", date, ...(slot ? { slot } : {}), ...fields }],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to edit activity");
    }
  }

  /** Undo other activity completion (B276: per-slot) */
  async function handleUndoOtherActivity(date: string, slot?: string) {
    if (!weekPlan) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [undoOtherActivityEvent(date, slot)],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to undo");
    }
  }

  /** Remove other activity from a day (B276: per-slot) */
  async function handleRemoveOtherActivity(date: string, slot?: string) {
    if (!weekPlan) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [removeOtherActivityEvent(date, slot)],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to remove activity");
    }
  }

  /** Mark a session as completed + open feedback dialog */
  async function handleMarkDone(sessionId: string, date: string) {
    if (!weekPlan) return;
    setError(null);
    try {
      // F6 — serializzata + snapshot riletto dalla cache (vedi useWeekEvents).
      await runWeekEvents([{ event_type: "mark_done", date, session_ref: sessionId }]);

      // A207: custom sessions don't feed closed-loop/progression — skip feedback dialog.
      const day = weekPlan.weeks?.[0]?.days?.find((d) => d.date === date);
      const markedSession = day?.sessions.find((s) => s.session_id === sessionId);
      if (markedSession?.is_custom) return;

      setFeedbackSessionId(sessionId);
      setFeedbackDate(date);
      setFeedbackOpen(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save");
    }
  }

  /** Mark a session as skipped */
  async function handleMarkSkipped(sessionId: string, date: string) {
    if (!weekPlan) return;
    setError(null);
    try {
      await runWeekEvents([{ event_type: "mark_skipped", date, session_ref: sessionId }]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save");
    }
  }

  /** Undo a session's done/skipped status */
  async function handleUndoSession(sessionId: string, date: string) {
    if (!weekPlan) return;
    setError(null);
    try {
      await runWeekEvents([{ event_type: "mark_planned", date, session_ref: sessionId }]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to undo");
    }
  }

  /** Remove a session from the day plan (B424: see /today). */
  async function handleRemoveSession(sessionId: string, date: string, slot?: string) {
    if (!weekPlan) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [removeSessionEvent(date, sessionId, slot)],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
      showAutoReschedules(result.auto_reschedules, runWeekEvents);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to remove session");
    }
  }

  /** Submit session feedback (B127: always includes duration) */
  async function handleFeedbackSubmit(
    feedback: Record<string, string>,
    durationMinutes: number,
    loads: Record<string, number>,
    measures: Record<string, MeasureValues> = {},
    pain: SessionPain | null = null,
    grades: Record<string, string> = {},
    problems: Record<string, LimitProblemDraft[]> = {},
  ) {
    if (!feedbackSessionId || !feedbackDate) return;
    try {
      // B288: was {exercise_id, feedback_label, completed} only — the used
      // load never reached the engine, so working_loads stayed frozen and the
      // suggestion decayed back to the cold-start fallback forever.
      const feedbackItems = buildDialogFeedbackItems(
        feedbackExercises,
        feedback,
        loads,
        measures,
        grades,
        problems,
      );
      const body = {
        // A295: feedback_contract 2 — an omitted label means "not rated".
        log_entry: withFeedbackContract({
          date: feedbackDate,
          session_id: feedbackSessionId,
          session_duration_seconds: durationMinutes * 60,
          actual: { exercise_feedback_v1: feedbackItems },
        }, pain),
        status: "done",
      };
      try {
        await postFeedback(body);
        // Re-fetch week plan so feedback_summary badges appear (cascade from progression)
        qc.invalidateQueries({ queryKey: queryKeys.weekAll });
      } catch {
        // A245 B-4 (F4) — see today/page.tsx: silently dropping feedback
        // desynchronises progression with no signal.
        queueOrWarn(body);
      }
    } finally {
      setFeedbackOpen(false);
      setFeedbackSessionId(null);
      setFeedbackDate(null);
    }
  }

  /** Handle gym/location change for a day */
  async function handleChangeGymApply(data: {
    gym_id?: string;
    location: string;
  }) {
    if (!weekPlan || !changeGymDate) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [
          {
            event_type: "change_gym",
            date: changeGymDate,
            gym_id: data.gym_id,
            location: data.location,
          },
        ],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
      showAutoReschedules(result.auto_reschedules, runWeekEvents);
      // A301: nothing compensates a lost finger session any more — say so.
      if (result.warnings && result.warnings.length > 0) {
        toast("Location changed", { description: result.warnings.join(" "), duration: 10000 });
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to change location");
    } finally {
      setChangeGymDate(null);
    }
  }

  /** Handle outdoor quick-add from week view */
  async function handleApplyOutdoor(data: {
    spot_name: string;
    discipline: string;
    spot_id?: string;
  }) {
    if (!weekPlan || !quickAddDate) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [
          {
            event_type: "add_outdoor",
            date: quickAddDate,
            spot_name: data.spot_name,
            discipline: data.discipline,
            spot_id: data.spot_id,
          },
        ],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
      showAutoReschedules(result.auto_reschedules, runWeekEvents);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to add outdoor session");
    } finally {
      setQuickAddDate(null);
    }
  }

  async function handleApplyOtherSport(data: { activity_name: string; slot: string }) {
    if (!weekPlan || !quickAddDate) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [
          {
            event_type: "add_other_activity",
            date: quickAddDate,
            activity_name: data.activity_name,
            slot: data.slot,
          },
        ],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to add activity");
    } finally {
      setQuickAddDate(null);
    }
  }

  /** Open outdoor log form — check for existing session first (B186) */
  async function handleLogOutdoor(date: string) {
    setOutdoorAddingCrag(false);
    // A245 C-5 (F37): only a real 404 means "no log yet" — see
    // lib/outdoor-log-target.ts for why the old bare catch was wrong.
    // B398 (O5/O11): spots from the React Query cache, read in parallel with the log.
    const target = await resolveOutdoorLogTarget(date, () => fetchOutdoorSpots(qc));
    if (target.kind === "unavailable") {
      toast.error(target.message, { duration: 8000 });
      return;
    }
    setOutdoorSpots(target.spots);
    if (target.kind === "edit") {
      // B410: the day already has a log — edit which crag, or add another one?
      setOutdoorEditSessions(target.sessions);
      setOutdoorEditData(needsCragPicker(target.sessions, "log") ? null : target.session);
      setOutdoorEditDate(date);
      return;
    }
    if (target.spotsFailed) {
      toast("Couldn't load your spots — you can still log the session.", { duration: 6000 });
    }
    setOutdoorLogDate(date);
  }

  /** After outdoor log, verify data persisted, then mark complete (D134) */
  async function handleOutdoorLogSuccess(info?: { planSynced?: boolean }) {
    if (!weekPlan || !outdoorLogDate) return;
    try {
      // B371: the log already marked the day done server side (B273) and
      // moved the week's revision — sending complete_outdoor on the copy held
      // here would be a false stale-plan 409. Just reload.
      // B398 (O1): reload the outdoor sessions too — the routes on the day card
      // come from ['outdoor','sessions'], which only the weeks were refreshing:
      // the day turned "done" with the routes of the cached list (none, or old).
      if (info?.planSynced) {
        await invalidateOutdoor(qc);
        return;
      }
      // D134: read-after-write — verify outdoor log was persisted before marking complete
      try {
        await getOutdoorLogByDate(outdoorLogDate);
      } catch {
        setError("Outdoor session data was not saved. Please try again.");
        return;
      }
      // B371: not synced (paused / no plan day / queued offline) — the log
      // may still have touched the week, so edit the fresh copy.
      const fresh = (await weekQuery.refetch()).data?.week_plan ?? weekPlan;
      const result = await applyEvents({
        events: [{ event_type: "complete_outdoor", date: outdoorLogDate }],
        week_plan: fresh,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
      // B398 (O1): the week is written above; the routes still need the new log.
      await qc.invalidateQueries({ queryKey: queryKeys.outdoorAll });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to mark outdoor as done");
    } finally {
      setOutdoorLogDate(null);
      setOutdoorAddingCrag(false);
    }
  }

  /** Undo outdoor completion */
  async function handleUndoOutdoor(date: string) {
    if (!weekPlan) return;
    try {
      const result = await applyEvents({
        events: [undoOutdoorEvent(date)],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to undo outdoor");
    }
  }

  /** Remove outdoor session */
  async function handleRemoveOutdoor(date: string) {
    if (!weekPlan) return;
    try {
      const result = await applyEvents({
        events: [removeOutdoorEvent(date)],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to remove outdoor session");
    }
  }

  // A265 — pitch ladder: generate from the athlete's grades, or persist an edit.
  const [outdoorPlanBusy, setOutdoorPlanBusy] = useState<string | null>(null);

  async function handleGenerateOutdoorPlan(date: string, dayType: OutdoorDayType) {
    if (!weekPlan) return;
    setError(null);
    setOutdoorPlanBusy(date);
    try {
      const ladder = await getPitchLadder({ day_type: dayType });
      const result = await setOutdoorPlan({ date, plan: ladder, week_plan: weekPlan });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate the plan");
    } finally {
      setOutdoorPlanBusy(null);
    }
  }

  async function handleSetOutdoorPlan(date: string, plan: OutdoorPitchLadder | null) {
    if (!weekPlan) return;
    setError(null);
    setOutdoorPlanBusy(date);
    try {
      const result = await setOutdoorPlan({ date, plan, week_plan: weekPlan });
      updateWeekCache(result.week_plan, siblingsOf(result));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save the plan");
    } finally {
      setOutdoorPlanBusy(null);
    }
  }

  /** Edit outdoor session — fetch entry, open form in edit mode */
  const [weekPickerOpen, setWeekPickerOpen] = useState(false);
  const [outdoorEditData, setOutdoorEditData] = useState<OutdoorSession | null>(null);
  // B410: every crag of the day being opened; with more than one (or from
  // «Log routes») the dialog asks which crag before showing the form.
  const [outdoorEditSessions, setOutdoorEditSessions] = useState<OutdoorSession[]>([]);
  // B410: the new-log form opened by «Add another crag» starts with no crag name
  // (the planned one is usually the crag already logged).
  const [outdoorAddingCrag, setOutdoorAddingCrag] = useState(false);
  async function handleEditOutdoor(date: string) {
    try {
      const data = await getOutdoorLogByDate(date);
      // B410: a multi-crag day asks which crag (it opened the last one only).
      const sessions = sessionsOfDay(data);
      setOutdoorEditSessions(sessions);
      setOutdoorEditData(needsCragPicker(sessions, "edit") ? null : data.session);
      setOutdoorEditDate(date);
      // B398 (O11): cached spots — a GET only when the cache is cold or stale.
      fetchOutdoorSpots(qc).then((d) => setOutdoorSpots(d.spots)).catch((err) => { console.error("Failed to load outdoor spots:", err); });
    } catch {
      setError("No outdoor session found for this date");
    }
  }

  async function handleEditOutdoorSuccess() {
    setOutdoorEditDate(null);
    setOutdoorEditData(null);
    setOutdoorEditSessions([]);
    // B398 (O1): refresh the outdoor routes map. `refetchAll()` reloaded state,
    // the week and every resolved session but never the outdoor sessions the
    // routes are read from, so the card kept the routes from before the edit.
    // An edit touches neither the state /week reads nor any working load; it
    // can move the week (B277 sync), hence the weeks with the outdoor keys.
    await invalidateOutdoor(qc);
  }

  const today = todayISO();
  const days = useMemo<DayPlan[]>(() => weekPlan?.weeks.flatMap((w) => w.days) ?? [], [weekPlan]);
  const isCurrentWeekView = weekNum === 0 || (currentMacroWeek != null && displayWeekNum === currentMacroWeek);
  const todayInWeek = days.some((d) => d.date === today);
  useEffect(() => {
    if (autoScrolledRef.current || loading || !weekPlan) return;
    // A335 — a ?date= link lands on its own day (below), not on today.
    if (focusPending) return;
    autoScrolledRef.current = true;
    if (!isCurrentWeekView || !todayInWeek) return;
    if (typeof window !== "undefined" && window.scrollY > 8) return;
    dayRefs.current[today]?.scrollIntoView({ block: "start" });
  }, [loading, weekPlan, isCurrentWeekView, todayInWeek, today, focusPending]);

  // D289-fix — the ?date= is one-shot: once handled (or dropped) it leaves the
  // URL, so a reload, a stale link or a later visit does not land there again.
  const clearFocusParam = useCallback(() => {
    if (focusDate) setFocusDone(focusDate);
    weekRouter.replace("/week", { scroll: false });
  }, [focusDate, weekRouter]);

  // A335 — /week?date=…: scroll to that day; from the current week, one step
  // to the adjacent week that holds it (lib/day-layout weekFocusStep). Once
  // only: A323's re-tap still goes top → today. D289-fix: a date before
  // today's week is ignored (a stale link), and the param goes once resolved.
  useEffect(() => {
    if (!focusPending || !focusDate || loading || !weekPlan) return;
    const step = weekFocusStep({ focusDate, days, weekNum, serverWeekNum, totalWeeks, today });
    if (step.kind === "go") {
      setWeekNum(step.weekNum);
      return;
    }
    clearFocusParam();
    if (step.kind !== "scroll") return;
    autoScrolledRef.current = true;
    if (isPastDay(focusDate, today)) setPastOpen(focusDate, true);
    requestAnimationFrame(() => {
      dayRefs.current[focusDate]?.scrollIntoView({ block: "start" });
    });
  }, [focusPending, focusDate, loading, weekPlan, days, weekNum, serverWeekNum, totalWeeks, today, setPastOpen, clearFocusParam]);

  // A323 — a tap on the Week tab while on /week: to the top, then to today,
  // and so on (see weekReselectAction). From another week, back to the
  // current one: the A308 effect above lands on today once it is shown.
  useTabReselect("/week", () => {
    // D289-fix — a tap on the tab drops a pending ?date= jump (it would pull
    // the page back to that week after "current_week").
    if (focusDate) clearFocusParam();
    const action = weekReselectAction({ scrollY: window.scrollY, isCurrentWeekView, todayInWeek });
    if (action === "top") {
      window.scrollTo({ top: 0, behavior: scrollBehavior() });
    } else if (action === "today") {
      dayRefs.current[today]?.scrollIntoView({ behavior: scrollBehavior(), block: "start" });
    } else if (action === "current_week") {
      autoScrolledRef.current = false;
      setWeekNum(0);
    }
  });

  // A308 — the secondary cards, gathered after the day list.
  const weekKey = weekPlan?.weeks[0]?.days[0]?.date ?? String(weekNum);
  const keyInNotes = !!(keyStatus?.requirements?.length && !keyStatus.is_past_week && !hasKeyIssues(keyStatus));
  const notesCount =
    (keyInNotes ? 1 : 0) +
    (skippedTestsVisible(weekPlan?.skipped_tests, weekKey) ? 1 : 0) +
    (retestStatusVisible(weekQuery.data?.retest_status) ? 1 : 0) +
    ((weekPlan?.unmet_stimulus?.length ?? 0) > 0 ? 1 : 0);
  const weekStarted = !!days[0] && days[0].date <= today;
  const notesExpanded = notesOpen[weekKey] ?? !weekStarted;
  const discipline = (weekPlan?.profile_snapshot?.discipline as string) ?? "lead";
  const phaseLabel = phaseId
    ? getPhaseName(phaseId, discipline as "lead" | "boulder" | "all_round")
    : null;

  // Extract exercises + slot for the feedback dialog
  const feedbackDay = feedbackDate ? days.find((d) => d.date === feedbackDate) : null;
  const feedbackSessionObj = feedbackDay?.sessions.find((s) => s.session_id === feedbackSessionId);
  const feedbackSlot = feedbackSessionObj?.slot ?? "";
  // B408: the duration pre-fill is the session's own estimate (what its card shows).
  const feedbackEstimatedMin = sessionEstimatedMinutes(feedbackSessionObj);

  const feedbackExercises = extractFeedbackExercises(
    feedbackSessionObj,
  );

  return (
    <>
      <TopBar title="Week" />

      <main className="mx-auto max-w-2xl space-y-6 p-4">
        <PausedBanner since={macrocycle?.pause?.active_since} />

        {/* Week navigation — A286: resta montata anche mentre la settimana carica.
            A308: 44px icon chevrons and a centre that is always two lines, so
            the header no longer jumps between one and two rows. */}
        {(weekPlan || macrocycle) && (() => {
          const firstDay = weekPlan?.weeks[0]?.days[0]?.date;
          const reportHref = !loading && !error && firstDay ? `/reports/weekly?week_start=${firstDay}` : null;
          return (
            <div className="flex items-center gap-1">
              <Button
                variant="ghost"
                size="icon"
                className="size-11"
                onClick={handlePrevWeek}
                disabled={displayWeekNum <= 1}
                aria-label="Previous week"
              >
                <ChevronLeft className="size-5" />
              </Button>
              {/* Keeps the centre centred when the report button is on the right. */}
              {reportHref && <span className="size-11 shrink-0" aria-hidden="true" />}
              <button
                type="button"
                onClick={() => totalWeeks > 0 && setWeekPickerOpen(true)}
                className="flex min-h-11 min-w-0 flex-1 flex-col items-center justify-center rounded-md px-2 transition-colors hover:text-primary active:bg-muted"
              >
                <span className="flex items-center gap-1 text-base font-semibold leading-tight">
                  Week {displayWeekNum}{totalWeeks > 0 ? ` of ${totalWeeks}` : ""}
                  {totalWeeks > 0 && <ChevronDown className="size-4 opacity-60" aria-hidden="true" />}
                </span>
                <span className="truncate text-xs leading-tight text-muted-foreground">
                  {phaseLabel ?? "\u00a0"}
                </span>
              </button>
              <Button
                variant="ghost"
                size="icon"
                className="size-11"
                onClick={handleNextWeek}
                disabled={totalWeeks > 0 && displayWeekNum >= totalWeeks}
                aria-label="Next week"
              >
                <ChevronRight className="size-5" />
              </Button>
              {reportHref && (
                <Button asChild variant="ghost" size="icon" className="size-11">
                  <Link href={reportHref} aria-label="Weekly report">
                    <BarChart3 className="size-5" />
                  </Link>
                </Button>
              )}
            </div>
          );
        })()}

        {/* Loading state — A286: skeleton al posto dello spinner (vedi WeekSkeleton) */}
        {loading && <WeekSkeleton />}

        {/* Error state */}
        {(error || queryError) && !loading && (
          <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-center">
            <p className="text-sm font-medium text-destructive">
              {error ? "Something went wrong" : "Couldn\u2019t load this week"}
            </p>
            <p className="mt-1 text-xs text-fg-muted">
              {error ?? (queryError instanceof Error ? queryError.message : "Failed to load data")}
            </p>
            <Button variant="outline" className="mt-3 h-11" onClick={refetchAll}>
              Retry
            </Button>
          </div>
        )}

        {/* Weekly grid */}
        {!loading && !error && weekPlan && (
          <WeekGrid
            weekPlan={weekPlan}
            currentDate={today}
            onDayClick={handleDayClick}
            keyDays={keyDays(keyStatus)}
          />
        )}

        {/* A308 — the week's load, moved out of the header (was "Load: X · Done: Y"). */}
        {!loading && !error && weekPlan && (
          <WeekProgressBar
            weekPlan={weekPlan}
            loadDone={weekQuery.data?.load_done}
            freeSessions={allFreeSessions as Array<Record<string, unknown>>}
            freeSessionsLoaded={freeSessionsLoaded}
            outdoorLoad={weekOutdoorLoad}
            showHeading={false}
          />
        )}

        {/* A294 — key sessions of the week, here only when something is owed
            (A308: on track, the full card sits in the week notes below). */}
        {!loading && !error && (
          <KeySessionsCard status={keyStatus} compact onApplyProposal={handleApplyKeyProposal} onApplyTopup={handleApplyKeyTopup} />
        )}

        {/* A330 (D288-FE) — the reduced-week suggestion: the current week's
            response carries it only when one is suggested. Informational. */}
        {!loading && !error && weekPlan && (
          <ReducedWeekCard suggestion={weekQuery.data?.reduced_week} />
        )}

        {/* A300 / A301 — alerts of the week: recovery guards, lunch-rotation
            rules, complementary slots left free. Heads-up only. */}
        {!loading && !error && weekPlan && (
          <WeekAlertsCard guardWarnings={guardWarnings} weekPlan={weekPlan} excludeSessionAlerts />
        )}

        {/* Detailed day list */}
        {!loading && !error && days.length > 0 && (
          <div className="space-y-3">
            <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wider">
              Daily detail
            </h2>
            {days.map((day) => (
              <div
                key={day.date}
                className="scroll-mt-16"
                ref={(el) => {
                  dayRefs.current[day.date] = el;
                }}
              >
                {/* A335 (D289-3 d) — days before today folded to one line. */}
                {isDayCollapsed(day.date, today, openedPast) ? (
                  <PastDayRow
                    summary={pastDaySummary(day, {
                      freeSessions: freeSessionsByDate[day.date] as FreeSessionLike[] | undefined,
                      outdoorMinutes: outdoorDurationMap[day.date],
                    })}
                    alerts={sessionAlertsOfDay(guardWarnings, weekPlan, day.date).length}
                    onExpand={() => setPastOpen(day.date, true)}
                  />
                ) : (
                <DayCard
                  day={day}
                  keyStatus={keyStatus}
                  guardWarnings={guardWarnings}
                  gyms={gyms}
                  homeEquipment={homeEquipment}
                  outdoorRoutes={outdoorRoutesMap[day.date]}
                  outdoorDurationMinutes={outdoorDurationMap[day.date]}
                  outdoorLoadScore={outdoorLoadMap[day.date]}
                  hasQuaderno={quadernoDays?.includes(day.date)}
                  weekPlan={weekPlan}
                  onSessionUpdated={(updatedPlan, siblings) => {
                    if (updatedPlan) { updateWeekCache(updatedPlan, siblings); } else { refetchAll(); }
                  }}
                  showActions
                  onMarkDone={(sessionId) => handleMarkDone(sessionId, day.date)}
                  onMarkSkipped={(sessionId) => handleMarkSkipped(sessionId, day.date)}
                  onUndo={(sessionId) => handleUndoSession(sessionId, day.date)}
                  onRemoveSession={(sessionId, slot) => handleRemoveSession(sessionId, day.date, slot)}
                  onReplan={(date, sessionIndex) => { setReplanDate(date); setReplanSessionIndex(sessionIndex); }}
                  onQuickAdd={(date) => setQuickAddDate(date)}
                  onMoveSession={(date, slot, sessionId) =>
                    setMoveSession({ date, slot, sessionId })
                  }
                  onChangeGym={(date) => setChangeGymDate(date)}
                  onCompleteOtherActivity={handleCompleteOtherActivity}
                  onUndoOtherActivity={handleUndoOtherActivity}
                  onEditOtherActivity={handleEditOtherActivity}
                  onRemoveOtherActivity={handleRemoveOtherActivity}
                  onLogOutdoor={handleLogOutdoor}
                  onGenerateOutdoorPlan={handleGenerateOutdoorPlan}
                  onSetOutdoorPlan={handleSetOutdoorPlan}
                  outdoorPlanGenerating={outdoorPlanBusy === day.date}
                  outdoorPlanSaving={outdoorPlanBusy === day.date}
                  onEditOutdoor={handleEditOutdoor}
                  onUndoOutdoor={handleUndoOutdoor}
                  onRemoveOutdoor={handleRemoveOutdoor}
                  freeSessions={freeSessionsByDate[day.date] as never}
                  onDeleteFreeSession={async (sessionId: string) => {
                    try {
                      await deleteFreeSession(sessionId);
                      // A245 F-5 / B386: cache-owned (derived from ['state']) —
                      // invalidate instead of hand-editing a local map.
                      invalidateFreeSessionHistory(qc);
                    } catch { /* ignore */ }
                  }}
                  onCollapse={isPastDay(day.date, today) ? () => setPastOpen(day.date, false) : undefined}
                />
                )}
              </div>
            ))}
          </div>
        )}

        {/* A308 — week notes: retest status, unplaced stimuli and tests, and the
            key sessions when on track. Collapsed once the week has started. */}
        {!loading && !error && weekPlan && notesCount > 0 && (
          <section className="space-y-3" aria-label="Week notes">
            <button
              type="button"
              aria-expanded={notesExpanded}
              onClick={() => setNotesOpen((o) => ({ ...o, [weekKey]: !notesExpanded }))}
              className="flex min-h-11 w-full items-center gap-2 text-left"
            >
              <NotebookText className="size-4 text-muted-foreground" aria-hidden="true" />
              <h2 className="text-sm font-semibold uppercase tracking-wider text-muted-foreground">
                Week notes
              </h2>
              <Badge variant="secondary" className="text-[11px]">
                {notesCount === 1 ? "1 note" : `${notesCount} notes`}
              </Badge>
              <ChevronDown
                className={`ml-auto size-4 text-muted-foreground transition-transform ${notesExpanded ? "rotate-180" : ""}`}
                aria-hidden="true"
              />
            </button>
            {notesExpanded && (
              <div className="space-y-3">
                {keyInNotes && (
                  <KeySessionsCard status={keyStatus} onApplyProposal={handleApplyKeyProposal} onApplyTopup={handleApplyKeyTopup} />
                )}

                {/* B297 (D211-F9): tests the planner couldn't fit this week */}
                {weekPlan.skipped_tests?.length ? (
                  <SkippedTestsCard
                    skipped={weekPlan.skipped_tests}
                    weekKey={weekKey}
                    onDismiss={() => setNotesTick((t) => t + 1)}
                  />
                ) : null}

                {/* A289 — massimali testati, confidenza, trend e prossimo test (dal vivo). */}
                <RetestStatusCard
                  status={weekQuery.data?.retest_status}
                  onChanged={() => {
                    // B414: a request / postpone / undo marks weeks stale
                    // (this one and the week the test now belongs to).
                    qc.invalidateQueries({ queryKey: queryKeys.weekAll });
                    qc.invalidateQueries({ queryKey: queryKeys.state });
                  }}
                />

                {/* B361 — accanto ai test non collocati, gli stimoli non collocati:
                    il planner li segnalava solo nei log di Railway. */}
                <UnmetStimulusCard items={weekPlan.unmet_stimulus} />
              </div>
            )}
          </section>
        )}

        {/* No plan */}
        {!loading && !error && !weekPlan && (
          <div className="rounded-lg border border-dashed p-8 text-center">
            {pastWeekUnavailable ? (
              <>
                <p className="font-medium">This week is in the past</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Past weeks are locked and never regenerated. There&apos;s no
                  saved plan for this week, so there&apos;s nothing to show here.
                </p>
              </>
            ) : (
              <>
                <p className="font-medium">No plan for this week yet</p>
                <Button asChild variant="outline" className="mt-3 h-11">
                  <Link href="/plan">Go to your plan</Link>
                </Button>
              </>
            )}
          </div>
        )}
      </main>

      {/* Replan dialog */}
      <ReplanDialog
        open={replanDate !== null}
        date={replanDate ?? ""}
        gyms={gyms}
        sessionIndex={replanSessionIndex}
        onClose={() => { setReplanDate(null); setReplanSessionIndex(undefined); }}
        onApply={handleReplanApply}
      />

      {/* Quick-add dialog */}
      <QuickAddDialog
        open={quickAddDate !== null}
        date={quickAddDate ?? ""}
        gyms={gyms}
        onClose={() => setQuickAddDate(null)}
        onApply={handleQuickAddApply}
        onApplyOutdoor={handleApplyOutdoor}
        onApplyOtherSport={handleApplyOtherSport}
        onApplyFreeClimbing={() => {
          const date = quickAddDate || "";
          setQuickAddDate(null);
          weekRouter.push(`/free-session?context=standalone&date=${date}`);
        }}
        onApplyCustom={handleQuickAddCustomApply}
      />

      {/* A294 — a custom session that takes a key session's place */}
      <KeyConflictDialog {...keyGate.dialogProps} />

      {/* Move session dialog */}
      {weekPlan && (
        <MoveSessionDialog
          open={moveSession !== null}
          sessionId={moveSession?.sessionId ?? ""}
          fromDate={moveSession?.date ?? ""}
          fromSlot={moveSession?.slot ?? ""}
          weekPlan={weekPlan}
          onClose={() => setMoveSession(null)}
          onApply={handleMoveApply}
        />
      )}

      {/* Post-session feedback dialog */}
      <FeedbackDialog
        open={feedbackOpen}
        onClose={() => {
          setFeedbackOpen(false);
          setFeedbackSessionId(null);
          setFeedbackDate(null);
        }}
        onSubmit={handleFeedbackSubmit}
        exercises={feedbackExercises}
        estimatedMinutes={feedbackEstimatedMin}
        slot={feedbackSlot}
        gradeSystem={boulderGradeSystemOf(stateQuery.data)}
        authReady={authReady}
      />

      {/* Gym/location picker dialog */}
      <GymPickerDialog
        open={changeGymDate !== null}
        date={changeGymDate ?? ""}
        gyms={gyms}
        onClose={() => setChangeGymDate(null)}
        onApply={handleChangeGymApply}
      />

      {/* Outdoor log dialog */}
      <Dialog open={outdoorLogDate !== null} onOpenChange={(v) => { if (!v) { setOutdoorLogDate(null); setOutdoorAddingCrag(false); } }}>
        <DialogContent className="sm:max-w-md max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Log Outdoor Session</DialogTitle>
          </DialogHeader>
          {outdoorLogDate && (() => {
            const logDay = days.find((d) => d.date === outdoorLogDate);
            return (
              <OutdoorLogForm
                spots={outdoorSpots}
                defaultDate={outdoorLogDate}
                defaultSpotName={outdoorAddingCrag ? undefined : logDay?.outdoor_spot_name}
                defaultDiscipline={logDay?.outdoor_discipline}
                defaultGrade={currentGrade ?? undefined}
                onSuccess={handleOutdoorLogSuccess}
              />
            );
          })()}
        </DialogContent>
      </Dialog>

      {/* Outdoor edit dialog */}
      <Dialog open={outdoorEditDate !== null} onOpenChange={(v) => { if (!v) { setOutdoorEditDate(null); setOutdoorEditData(null); setOutdoorEditSessions([]); } }}>
        <DialogContent className="sm:max-w-md max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{outdoorEditData || outdoorEditSessions.length === 0 ? "Edit Outdoor Session" : "Which crag?"}</DialogTitle>
          </DialogHeader>
          {/* B410: pick the crag first when the day has several, or from «Log routes». */}
          {!outdoorEditData && outdoorEditSessions.length > 0 && (
            <OutdoorCragPicker
              sessions={outdoorEditSessions}
              onEdit={setOutdoorEditData}
              onAdd={() => {
                const d = outdoorEditDate;
                setOutdoorEditDate(null);
                setOutdoorEditSessions([]);
                setOutdoorAddingCrag(true);
                setOutdoorLogDate(d);
              }}
            />
          )}
          {outdoorEditData && (
            <OutdoorLogForm
              spots={outdoorSpots}
              initialData={outdoorEditData}
              onSuccess={handleEditOutdoorSuccess}
            />
          )}
        </DialogContent>
      </Dialog>

      {/* Week picker drawer (B139) */}
      <Drawer open={weekPickerOpen} onOpenChange={setWeekPickerOpen}>
        <DrawerContent>
          <DrawerHeader>
            <DrawerTitle>Go to week</DrawerTitle>
          </DrawerHeader>
          <div className="px-4 pb-6 max-h-[60vh] overflow-y-auto">
            <div className="space-y-1">
              {weekPhaseMap.map(({ weekNum: wn, phase }) => {
                // A308 — "current" and "past" against the real week of the cycle
                // (as /plan computes it); the viewed week gets its own highlight.
                const isCurrent = currentMacroWeek != null && wn === currentMacroWeek;
                const isPast = currentMacroWeek != null && wn < currentMacroWeek;
                const isViewing = wn === displayWeekNum;
                const label = getPhaseName(phase.phase_id, discipline as "lead" | "boulder" | "all_round");
                return (
                  <button
                    key={wn}
                    type="button"
                    onClick={() => handleGoToWeek(wn)}
                    aria-current={isViewing ? "page" : undefined}
                    className={`w-full flex min-h-11 items-center justify-between rounded-lg px-3 py-2.5 text-sm transition-colors ${
                      isViewing
                        ? "bg-primary/15 text-primary font-medium"
                        : "hover:bg-muted active:bg-muted"
                    }`}
                  >
                    <span className="flex items-center gap-2">
                      <span className={isPast && !isViewing ? "text-muted-foreground" : ""}>
                        Week {wn}
                      </span>
                      <span className="text-muted-foreground">&mdash;</span>
                      <span className={isPast && !isViewing ? "text-muted-foreground" : ""}>
                        {label}
                      </span>
                    </span>
                    <span className="flex items-center gap-1.5">
                      {isViewing && !isCurrent && (
                        <span className="text-[11px] text-primary">viewing</span>
                      )}
                      {isPast && (
                        <Check className="size-3.5 text-muted-foreground" aria-label="Past week" />
                      )}
                      {isCurrent && (
                        <Badge variant="secondary" className="text-[10px] px-1.5 py-0">
                          current
                        </Badge>
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </DrawerContent>
      </Drawer>
    </>
  );
}

export default function WeekPage() {
  // A335 — useSearchParams (the ?date= focus) needs a Suspense boundary for
  // the prerender; the fallback is the page's own skeleton.
  return (
    <Suspense
      fallback={
        <>
          <TopBar title="Week" />
          <main className="mx-auto max-w-2xl space-y-6 p-4">
            <WeekSkeleton />
          </main>
        </>
      }
    >
      <WeekContent />
    </Suspense>
  );
}

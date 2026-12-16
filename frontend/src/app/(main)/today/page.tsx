"use client";

import dynamic from "next/dynamic";

import { Suspense, useEffect, useLayoutEffect, useState, useCallback, useMemo } from "react";
import { useCanStartNewCycle } from "@/lib/hooks/use-can-start-new-cycle";
import { useSearchParams, useRouter } from "next/navigation";
import { useAuth } from "@clerk/nextjs";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { TopBar } from "@/components/layout/top-bar";
import { DayCard } from "@/components/training/day-card";
import { WeekAlertsCard } from "@/components/training/week-alerts-card";
import { ReducedWeekCard } from "@/components/training/reduced-week-card";
import { KeySessionsCard } from "@/components/training/key-sessions-card";
import { KeyConflictDialog } from "@/components/training/key-conflict-dialog";
import { useKeyConflictGate } from "@/lib/hooks/use-key-conflict-gate";
import { DailyTipCard } from "@/components/training/daily-tip-card";
import { FounderNoteCard, type FounderNote } from "@/components/training/founder-note-card";
import { PhaseCelebration } from "@/components/training/phase-celebration";
import { MilestoneToast } from "@/components/training/milestone-toast";
import { WeatherCard } from "@/components/training/weather-card";
import { CoachCard } from "@/components/training/coach-card";
import { Banner } from "@/components/training/banner";
import { Button } from "@/components/ui/button";
// A332: the dialog + the "last time" treadmill settings of its cardio rows.
const FeedbackDialog = dynamic(() => import("@/components/training/session-feedback-dialog").then((m) => m.SessionFeedbackDialog), { ssr: false });
const QuickAddDialog = dynamic(() => import("@/components/training/quick-add-dialog").then((m) => m.QuickAddDialog), { ssr: false });
const ReplanDialog = dynamic(() => import("@/components/training/replan-dialog").then((m) => m.ReplanDialog), { ssr: false });
const MoveSessionDialog = dynamic(() => import("@/components/training/move-session-dialog").then((m) => m.MoveSessionDialog), { ssr: false });
const GymPickerDialog = dynamic(() => import("@/components/training/gym-picker-dialog").then((m) => m.GymPickerDialog), { ssr: false });
import { ChunkErrorBoundary } from "@/components/chunk-error-boundary";
import { notifyChunkLoadFailure } from "@/lib/chunk-load";
import { scheduleIdle } from "@/lib/hooks/queries/use-week-plan";
// B396 — opens only at the end of a cycle: no reason to ship it in every
// /today first load (it was a static import).
const loadStartNewMacrocycleDialog = () => import("@/components/settings/start-new-macrocycle-dialog");
const StartNewMacrocycleDialog = dynamic(() => loadStartNewMacrocycleDialog().then((m) => m.StartNewMacrocycleDialog), { ssr: false });
/**
 * B396 review — the dialog used to be mounted as soon as the end-of-cycle
 * banner could show: offline, a chunk the service worker had never seen threw
 * on mount and sent /today into its error boundary without a tap. It is now
 * mounted on the first tap, behind a ChunkErrorBoundary, and preloaded while
 * idle and online when the banner is on screen.
 */
import { WeeklyCheckinCard } from "@/components/training/weekly-checkin-card";
import { TestReminderCard } from "@/components/training/test-reminder-card";
import { TestExpiryCard } from "@/components/training/test-expiry-card";
import { WeekProgressBar } from "@/components/training/week-progress-bar";
import { TodaySkeleton } from "@/components/training/today-skeleton";
import { ApiError, apiErrorDetail, applyEvents, checkKeyConflicts, postFeedback, applyOverride, quickAddSession,
  getOutdoorSpots, getOutdoorLogByDate, deleteFreeSession, getPitchLadder, setOutdoorPlan, addExerciseToSession } from "@/lib/api";
import { STALE_PLAN_MESSAGE } from "@/lib/plan-revision";
import { useSubscription, paywallDecision } from "@/lib/hooks/use-subscription";
import { useAuthWaitExpired, useOnline } from "@/lib/hooks/use-auth-wait";
import { behindWeekNotice, isCachedWeekStale, updatedAtLabel } from "@/lib/week-freshness";
import { GUIDED_PROGRESS_EVENT, discardSavedSession, isResumableOnCard } from "@/lib/guided-resume";
import { useUserState, useWeekPlan, useDailyQuote, useOutdoorDoneDays, useQuaderno } from "@/lib/hooks/queries";
import { useFreeSessionsForDates } from "@/lib/hooks/queries/use-free-session";
import { useWeekEvents } from "@/lib/hooks/use-week-events";
import { showAutoReschedules } from "@/lib/auto-reschedule";
import { queueOrWarn } from "@/lib/outbox-feedback";
import { flush as flushOutbox } from "@/lib/outbox";
import { queryKeys } from "@/lib/query-keys";
import { invalidateFreeSessionHistory, invalidateOutdoor } from "@/lib/invalidation";
import { writeLastDestination } from "@/lib/last-destination";
import { siblingsOf, writeWeekCache, type WeekSiblings } from "@/lib/week-cache";
import { alertMessagesFor, ACTION_ALERT_TOAST, describeActionAlerts } from "@/lib/week-alerts";
import {
  buildDialogFeedbackItems,
  extractFeedbackExercises,
  sessionEstimatedMinutes,
} from "@/lib/feedback-items";
import { resolveOutdoorLogTarget } from "@/lib/outdoor-log-target";
import { needsCragPicker, sessionsOfDay } from "@/lib/outdoor-crag-choice";
import { OutdoorCragPicker } from "@/components/training/outdoor-crag-picker";
import { toast } from "sonner";
const OutdoorLogForm = dynamic(() => import("@/components/training/OutdoorLogForm"), { ssr: false });
import { TodayHeroCTA, type NextSessionInfo } from "@/components/training/today-hero-cta";
import { TomorrowCard } from "@/components/training/tomorrow-card";
import { nextWeekNum, nextWeekUsable, pickTomorrow, tomorrowCardVisible, tomorrowSource, tomorrowSummary } from "@/lib/tomorrow";
import { todayHeroState } from "@/lib/today-hero-state";
import { ratedSessionCount, showFeedbackEdu } from "@/lib/feedback-edu";
import { PausedBanner } from "@/components/training/paused-banner";
import { OrphanSessionsBanner } from "@/components/training/orphan-sessions-banner";
import { confirmFeedback } from "@/lib/haptics";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { getInProgressSession, type InProgressSession } from "@/lib/guided-session-utils";
import { usePendingGuidedFeedback } from "@/lib/guided-pending-feedback";
import { Play } from "lucide-react";
import { getBoulderPhaseTip } from "@/lib/boulder-phase-tips";
import type { WeekPlan, DayPlan, OutdoorSpot, OutdoorSession, OutdoorDayType, OutdoorPitchLadder, KeyStatus, KeyProposal, KeyTopup, SessionPain, LimitProblemDraft } from "@/lib/types";
import { boulderGradeSystemOf } from "@/lib/gradeUtils";
import { withFeedbackContract, type MeasureValues } from "@/lib/measured-feedback";
import { hasOtherActivity } from "@/lib/other-activity";
import { completeOtherActivityEvent, moveSessionEvent, removeOtherActivityEvent, removeOutdoorEvent, removeSessionEvent, undoOtherActivityEvent, undoOutdoorEvent } from "@/lib/week-events";

/** Full weekday names */
const WEEKDAY_FULL: Record<number, string> = {
  0: "Sunday",
  1: "Monday",
  2: "Tuesday",
  3: "Wednesday",
  4: "Thursday",
  5: "Friday",
  6: "Saturday",
};

/** Full month names */
const MONTH_EN: Record<number, string> = {
  0: "January",
  1: "February",
  2: "March",
  3: "April",
  4: "May",
  5: "June",
  6: "July",
  7: "August",
  8: "September",
  9: "October",
  10: "November",
  11: "December",
};

/** Returns today's date in YYYY-MM-DD format */
function todayISO(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

/** Formats a date string as "Monday 15 February" */
function formatDateSubtitle(dateStr: string): string {
  const parts = dateStr.split("-");
  if (parts.length !== 3) return dateStr;
  const d = new Date(
    parseInt(parts[0]),
    parseInt(parts[1]) - 1,
    parseInt(parts[2])
  );
  const dayName = WEEKDAY_FULL[d.getDay()] ?? "";
  const dayNum = d.getDate();
  const monthName = MONTH_EN[d.getMonth()] ?? "";
  return `${dayName} ${dayNum} ${monthName}`;
}

function TodayContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { isLoaded: authReady } = useAuth();
  const subscription = useSubscription();
  const dateParam = searchParams.get("date");
  const targetDate = dateParam || todayISO();
  const isViewingToday = targetDate === todayISO();
  const checkoutSuccess = searchParams.get("checkout") === "success";

  // A187 — React Query hooks for cached reads
  const qc = useQueryClient();
  // B292b — `authReady` gates the NETWORK, not the display. Clerk.js is fetched
  // from the network, so offline it never initialises and `authReady` stays
  // false forever. Keeping the queries disabled is right (a request without a
  // token would only 401), but React Query still serves the persisted cache
  // through a disabled query — which is exactly what makes /today usable in
  // falesia. Nothing below may gate rendering on `authReady`.
  const stateQuery = useUserState(authReady);
  const weekQuery = useWeekPlan(0, authReady);
  /** True when Clerk answered. False offline — "we could not ask", not "no one". */
  const identityKnown = authReady;
  /**
   * B396 — false while Clerk is still loading on a working connection (a
   * reload, a deep link): that is "loading", not "offline". True once we have
   * stopped waiting (the browser is offline, or Clerk never came up).
   */
  const authWaitExpired = useAuthWaitExpired(authReady);
  const online = useOnline();
  const waitingForAuth = !identityKnown && !authWaitExpired;

  /**
   * B396 — week(0) persists for up to 7 days, so on Monday the cache holds
   * LAST week. Read as this week, it has no today and no later day: the page
   * said "No sessions planned this week — review availability" until the GET
   * answered, and forever offline. A copy from an earlier week is never shown
   * as the current one: skeleton while this week's is on its way, an honest
   * notice when it cannot come (see lib/week-freshness — what the server
   * answers THIS week, paused or ended plans included, is shown as before).
   */
  const weekBehind = isCachedWeekStale(weekQuery.data?.week_plan, weekQuery.dataUpdatedAt);
  const weekData = weekBehind ? undefined : weekQuery.data;
  const behindNotice = weekBehind
    ? behindWeekNotice({ online, authReady, authWaitExpired, isFetching: weekQuery.isFetching })
    : null;

  const weekPlan: WeekPlan | null = weekData?.week_plan ?? null;
  const phaseId: string | null = weekData?.phase_id ?? null;
  // B257: distinguish a genuine new user (no macrocycle → onboarding) from an
  // existing user whose current week resolves to a past Monday (e.g. the
  // macrocycle has ended), which now fails closed with week_plan: null rather
  // than regenerating an immutable past week.
  const hasMacrocycle = !!(stateQuery.data?.macrocycle);
  // A246 (F52): the reminder rides on the week payload.
  const testReminder = weekData?.test_reminder ?? null;
  const keyStatus: KeyStatus | null = weekData?.key_status ?? null;
  /** A301 — the week's guard alerts (sibling of week_plan, never persisted). */
  const guardWarnings = weekData?.guard_warnings ?? null;
  const pastWeekUnavailable = weekData?.past_week_unavailable ?? false;

  // B293 — first-load interruption queue: phase modal first, milestone toasts
  // only after it settled (won't show) or was dismissed. One overlay at a time.
  const [phaseGateOpen, setPhaseGateOpen] = useState(false);
  const handlePhaseSettled = useCallback((willShow: boolean) => {
    if (!willShow) setPhaseGateOpen(true);
  }, []);
  const handlePhaseClosed = useCallback(() => setPhaseGateOpen(true), []);

  // Derived from /api/state — memoised to avoid re-renders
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

  // C203: boulder phase tip — shown only when goal discipline is "boulder"
  const discipline = useMemo<string | null>(() => {
    const goal = stateQuery.data?.goal as { discipline?: string } | undefined;
    return goal?.discipline ?? null;
  }, [stateQuery.data]);

  // A-NEW-MACRO: end-of-cycle CTA visibility
  const cycleStatus = useCanStartNewCycle(stateQuery.data ?? null);

  const boulderPhaseTip = useMemo<string | null>(() => {
    if (discipline !== "boulder") return null;
    return getBoulderPhaseTip(phaseId);
  }, [discipline, phaseId]);

  // B396 — "loading" also covers two waits that used to render false
  // messages: Clerk still coming up online with nothing cached to show (was
  // "You're offline" for a moment on every reload), and last week's plan in
  // cache while this week's is on its way (was "No sessions planned").
  const loading =
    stateQuery.isLoading ||
    weekQuery.isLoading ||
    (waitingForAuth && !weekPlan && !pastWeekUnavailable) ||
    behindNotice === "loading";
  const queryError = stateQuery.error || weekQuery.error;

  /**
   * B292c — the onboarding prompt may ONLY appear when the server positively
   * told us this account has no plan.
   *
   * The old condition was `!loading && !error && ...`, where `error` is the
   * LOCAL mutation-error state — it never reflects a failed `getState()`. So a
   * failed state fetch rendered the red "Load failed" box AND "Welcome to
   * climb-agent! Complete your onboarding" at the same time, to a user with
   * months of training behind them.
   *
   * `isSuccess && !isFetching` covers every way we might not know yet: in
   * flight, errored, or disabled with nothing cached.
   */
  const stateLoadedOk = stateQuery.isSuccess && !stateQuery.isFetching;

  // B386 — the root dispatcher now trusts a remembered "/today" without asking
  // the server first, so /today is where that memory gets corrected. Only on a
  // settled answer with Clerk up: an empty state is never persisted (B292), so
  // "no macrocycle" here is always the server's word, not a stale cache.
  useEffect(() => {
    if (!stateLoadedOk || !identityKnown) return;
    writeLastDestination(hasMacrocycle ? "/today" : "/onboarding/welcome");
  }, [stateLoadedOk, identityKnown, hasMacrocycle]);

  /** Helper: write a fresh week_plan into the React Query cache (instant UI update) */
  const updateWeekCache = useCallback((newWeekPlan: WeekPlan, siblings?: WeekSiblings) => {
    // A245 G-2 (F34): keeps week(0) and week(<server num>) in step.
    // A294 / A301: and the key status + guard alerts the response carried
    // (undefined = keep).
    writeWeekCache(qc, 0, newWeekPlan, siblings);
  }, [qc]);

  /** F6 — done/skip/undo passano da qui: coda FIFO + snapshot fresco. */
  const runWeekEvents = useWeekEvents(0);
  /** A294 — confirm before a custom session takes a key session's place. */
  const keyGate = useKeyConflictGate();

  /** Helper: refetch state + week (used by retry button and weekly check-in callback) */
  const refetchAll = useCallback(() => {
    qc.invalidateQueries({ queryKey: queryKeys.weekAll });
    qc.invalidateQueries({ queryKey: queryKeys.state });
    // A245 G-3 (F36): progression rewrites working_loads, so any resolved
    // session in cache is now showing pre-feedback numbers.
    qc.invalidateQueries({ queryKey: queryKeys.sessionResolveAll });
  }, [qc]);

  const [error, setErrorState] = useState<string | null>(null);
  // B371: a stale-plan 409 is not a page error — the watcher refetches the
  // week and toasts; hiding the plan behind an error box would be wrong.
  const setError = useCallback(
    (msg: string | null) => setErrorState(msg === STALE_PLAN_MESSAGE ? null : msg),
    [],
  );
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [feedbackSessionId, setFeedbackSessionId] = useState<string | null>(
    null
  );
  const [replanDate, setReplanDate] = useState<string | null>(null);
  const [replanSessionIndex, setReplanSessionIndex] = useState<number | undefined>(undefined);
  const [quickAddDate, setQuickAddDate] = useState<string | null>(null);
  const [moveSession, setMoveSession] = useState<{
    date: string;
    slot: string;
    sessionId: string;
  } | null>(null);
  const [changeGymDate, setChangeGymDate] = useState<string | null>(null);
  const [outdoorLogDate, setOutdoorLogDate] = useState<string | null>(null);
  const [outdoorEditDate, setOutdoorEditDate] = useState<string | null>(null);
  // A265 — date of the outdoor day whose ladder is being generated/saved.
  const [outdoorPlanBusy, setOutdoorPlanBusy] = useState<string | null>(null);
  const [outdoorEditData, setOutdoorEditData] = useState<OutdoorSession | null>(null);
  // B410: every crag of the day being opened; with more than one (or from
  // «Log routes») the dialog asks which crag before showing the form.
  const [outdoorEditSessions, setOutdoorEditSessions] = useState<OutdoorSession[]>([]);
  // B410: the new-log form opened by «Add another crag» starts with no crag name
  // (the planned one is usually the crag already logged).
  const [outdoorAddingCrag, setOutdoorAddingCrag] = useState(false);
  const [outdoorSpots, setOutdoorSpots] = useState<OutdoorSpot[]>([]);
  // A286 E4 — routes/durate/load outdoor arrivano dalla cache di React Query
  // (vedi useOutdoorDoneDays più sotto): erano quattro useState riempiti da un
  // effetto keyato su weekPlan, che con structuralSharing disattivato ripartiva
  // a ogni azione dell'utente.
  const [resumeSession, setResumeSession] = useState<InProgressSession | null>(null);
  // A-NEW-MACRO: end-of-cycle banner + dialog
  const [newCycleDialogOpen, setNewCycleDialogOpen] = useState(false);
  // B396 review — the dialog (and its chunk) is mounted on the first tap, then
  // stays mounted so closing still animates.
  const [newCycleMounted, setNewCycleMounted] = useState(false);
  const showNewCycleBanner = isViewingToday && cycleStatus.canShow;
  useEffect(() => {
    if (!showNewCycleBanner || !online) return;
    return scheduleIdle(() => {
      loadStartNewMacrocycleDialog().catch(() => {
        /* offline after all: the boundary handles the tap */
      });
    });
  }, [showNewCycleBanner, online]);

  // A202: feedback education banner — shown after ≥1 done session, dismissible.
  const [feedbackEduDismissed, setFeedbackEduDismissed] = useState(true);
  // C203: boulder phase tip banner — dismissed per-phase so it reappears on
  // phase transitions. Initialized to true and hydrated from localStorage.
  const [phaseTipDismissed, setPhaseTipDismissed] = useState(true);

  // Check for in-progress session on mount.
  // B396 — a layout effect: the banner is decided before the first paint
  // instead of pushing Start down ~80px a frame later. Re-scanned when Clerk
  // comes up (the storage key carries the user id) and whenever saved
  // progress is discarded or restored (GUIDED_PROGRESS_EVENT).
  useLayoutEffect(() => {
    const scan = () => setResumeSession(getInProgressSession());
    scan();
    window.addEventListener(GUIDED_PROGRESS_EVENT, scan);
    return () => window.removeEventListener(GUIDED_PROGRESS_EVENT, scan);
  }, [authReady]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setFeedbackEduDismissed(
        window.localStorage.getItem("feedback_education_dismissed") === "1",
      );
    }
  }, []);

  // Hydrate phase-tip dismissal when the phase id becomes known or changes.
  useEffect(() => {
    if (typeof window === "undefined" || !phaseId) return;
    const key = `boulder_phase_tip_dismissed_${phaseId}`;
    setPhaseTipDismissed(window.localStorage.getItem(key) === "1");
  }, [phaseId]);

  const hasDoneSession = useMemo<boolean>(() => {
    if (!weekPlan) return false;
    for (const w of weekPlan.weeks) {
      for (const d of w.days) {
        for (const s of d.sessions) {
          if (s.status === "done") return true;
        }
      }
    }
    return false;
  }, [weekPlan]);

  // A335 (D289-3 b) — the dismissal stays per device, but the banner also
  // goes by itself once the account has rated a few sessions (lib/feedback-edu:
  // the server's feedback_log + this week's rated sessions).
  const ratedCount = useMemo(
    () => ratedSessionCount(stateQuery.data?.feedback_log, weekPlan),
    [stateQuery.data, weekPlan],
  );
  const feedbackEduVisible = showFeedbackEdu({ hasDoneSession, dismissed: feedbackEduDismissed, ratedCount });

  const dismissFeedbackEdu = useCallback(() => {
    setFeedbackEduDismissed(true);
    if (typeof window !== "undefined") {
      window.localStorage.setItem("feedback_education_dismissed", "1");
    }
  }, []);

  const dismissPhaseTip = useCallback(() => {
    setPhaseTipDismissed(true);
    if (typeof window !== "undefined" && phaseId) {
      window.localStorage.setItem(`boulder_phase_tip_dismissed_${phaseId}`, "1");
    }
  }, [phaseId]);

  // B127/B128 → B397 G3: pending guided-session feedback is replayed on mount
  // AND when the connection comes back, once, with the original duration.
  usePendingGuidedFeedback(authReady);

  // A245 B-4 (F4, F5) — drain the offline outbox on mount and whenever the
  // browser reports the connection is back. /today is the natural place: it is
  // the first screen after a session and the app's default landing route.
  useEffect(() => {
    if (!authReady || typeof window === "undefined") return;

    const drain = () => {
      flushOutbox()
        .then(({ sent }) => {
          if (sent > 0) {
            qc.invalidateQueries({ queryKey: queryKeys.weekAll });
            qc.invalidateQueries({ queryKey: queryKeys.state });
            // A245 G-3 (F36): a flushed feedback moved the loads too.
            qc.invalidateQueries({ queryKey: queryKeys.sessionResolveAll });
          }
        })
        .catch((err) => console.error("[outbox] flush failed:", err));
    };

    drain();
    window.addEventListener("online", drain);
    return () => window.removeEventListener("online", drain);
  }, [authReady, qc]);

  // Daily quote — context derived from current week plan
  const quoteContext = useMemo(() => {
    if (!weekPlan) return "";
    const phase = (weekPlan.profile_snapshot as Record<string, unknown> | undefined)?.phase_id as string | undefined;
    const day = weekPlan.weeks.flatMap((w) => w.days).find((d) => d.date === targetDate);
    const sessionIds = day?.sessions.map((s) => s.session_id) ?? [];
    if (phase === "deload") return "deload";
    if (sessionIds.some((id) => ["strength_long", "power_contact", "finger_strength"].some((kw) => id.includes(kw)))) {
      return "hard_day";
    }
    return "general";
  }, [weekPlan, targetDate]);
  const { data: quote } = useDailyQuote(quoteContext);

  // A286 E4 — le giornate outdoor "done" passano dalla cache di React Query.
  // B278: weekOutdoorLoad resta il totale di settimana usato dalla progress bar.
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

  // A245 F-5 (F15): free sessions now come from the React Query cache instead
  // of two hand-rolled effects keyed on [weekPlan]. With structuralSharing
  // disabled every mutation produced a new weekPlan reference, so those effects
  // refired on every user action — 8 uncached requests each time.
  const weekDates = useMemo(
    () => weekPlan?.weeks.flatMap((w) => w.days).map((d) => d.date) ?? [],
    [weekPlan],
  );
  // B386 — both lists are derived from the shared ['state'] query (zero extra
  // requests); they used to be 7 per-day /history calls on every cold open.
  const targetDates = useMemo(() => (targetDate ? [targetDate] : []), [targetDate]);
  const { sessions: freeSessions } = useFreeSessionsForDates(targetDates, authReady);
  const { sessions: weekFreeSessions, isSettled: weekFreeSessionsLoaded } =
    useFreeSessionsForDates(weekDates, authReady);

  /** Find target day in the weekly plan */
  const dayPlan: DayPlan | undefined = weekPlan?.weeks
    .flatMap((w) => w.days)
    .find((d) => d.date === targetDate);

  /** First day after target with sessions */
  const nextTrainingDay: DayPlan | undefined = weekPlan?.weeks
    .flatMap((w) => w.days)
    .find((d) => d.date > targetDate && d.sessions.length > 0);

  /** A-ACTIVATION-TIMING Day 3: hero empty-state decision.
   *
   * pre_start   : today < macrocycle.start_date (fallback fired, plan is future)
   * offday      : dayPlan has 0 sessions AND the week has sessions (D289-fix)
   * empty_week  : dayPlan empty (or missing) AND the week has no session at all
   * session     : dayPlan has sessions → DayCard renders, no hero
   *
   * pre_start supersedes offday/empty_week when today is before start_date.
   */
  const macrocycleStart: string | undefined =
    (stateQuery.data?.macrocycle as { start_date?: string } | null | undefined)?.start_date;

  const isPreStart = !!(
    isViewingToday && macrocycleStart && targetDate < macrocycleStart
  );

  // A223: while the plan is paused, today serves no session — a paused card
  // replaces the day view / hero. Resume lives in Settings.
  const pausedSince: string | null =
    (stateQuery.data?.macrocycle?.pause?.active_since) ?? null;
  const isPaused = !!(isViewingToday && pausedSince);

  /** First session across the entire week_plan (used for pre_start preview) */
  const firstSessionDay: DayPlan | undefined = weekPlan?.weeks
    .flatMap((w) => w.days)
    .find((d) => d.sessions.length > 0);

  /** Derive NextSessionInfo for offday / pre_start hero preview */
  const nextSessionInfo: NextSessionInfo | undefined = (() => {
    const source = isPreStart ? firstSessionDay : nextTrainingDay;
    if (!source || source.sessions.length === 0) return undefined;
    const s = source.sessions[0];
    const resolved = s.resolved as Record<string, unknown> | undefined;
    const sessionMeta = resolved?.session as Record<string, unknown> | undefined;
    const sessionName =
      (sessionMeta?.session_name as string | undefined) ??
      s.session_id
        .replace(/_/g, " ")
        .replace(/\b\w/g, (c) => c.toUpperCase());
    return {
      date: source.date,
      weekday: source.weekday,
      session_name: sessionName,
      slot: s.slot,
      location: s.location,
    };
  })();

  /** A217: dayPlan has non-engine content (yoga, outdoor logged, free session)
   * — when true, prefer DayCard over hero so the user can interact with that
   * content. Hero only fires on truly empty rest-like days.
   */
  const hasNonEngineContent: boolean = !!(
    dayPlan && (
      hasOtherActivity(dayPlan) ||
      dayPlan.outdoor_spot_name ||
      dayPlan.outdoor_slot ||
      freeSessions.length > 0
    )
  );

  // D289-fix: empty_week only for a week with no session at all (lib/today-hero-state).
  const heroState = todayHeroState({ isViewingToday, weekPlan, isPreStart, dayPlan, hasNonEngineContent });

  /**
   * A335 (D289-3 a) — the «Tomorrow» card, once today is closed (or a rest
   * day). Tomorrow comes from this week, or on its last day from the next
   * one: the same query (and cache key) /week uses, fetched only then. A
   * next-week copy that is not fresh hides the card (lib/tomorrow).
   */
  const tomorrowWanted =
    !!weekPlan &&
    tomorrowCardVisible({ isViewingToday, isPaused, heroState, today: dayPlan });
  const tomorrowWhere = tomorrowWanted ? tomorrowSource(targetDate, weekPlan) : null;
  const tomorrowWeekNum =
    tomorrowWhere === "next"
      ? nextWeekNum(weekData?.week_num, stateQuery.data?.macrocycle?.total_weeks)
      : null;
  const nextWeekQuery = useWeekPlan(tomorrowWeekNum ?? 0, authReady && tomorrowWeekNum != null);
  const nextWeekSlice =
    tomorrowWeekNum != null && nextWeekUsable(nextWeekQuery) ? nextWeekQuery.data : null;
  const tomorrowPick = tomorrowWanted
    ? pickTomorrow(targetDate, tomorrowWhere === "current" ? weekData : null, nextWeekSlice)
    : null;
  const tomorrow = tomorrowPick ? tomorrowSummary(tomorrowPick, gyms) : null;
  // The rest-day hero's "Next session" box would say the same thing.
  const heroNextSession =
    tomorrow && nextSessionInfo?.date === tomorrow.date ? undefined : nextSessionInfo;

  /**
   * B396 — the paywall gate of the training actions. Still asking the server
   * is not "denied": wait (nothing runs, nothing is granted) instead of
   * sending a paying user to /subscribe because the answer is late.
   */
  function passPaywall(): boolean {
    const decision = paywallDecision(subscription);
    if (decision === "allow") return true;
    if (decision === "wait") {
      toast("Checking your subscription\u2026", { description: "Try again in a moment.", duration: 3000 });
      return false;
    }
    router.push("/subscribe");
    return false;
  }

  /** Mark a session as completed */
  async function handleMarkDone(sessionId: string) {
    if (!passPaywall()) return;
    if (!weekPlan) return;
    try {
      // F6 — serializzata + snapshot riletto dalla cache (vedi useWeekEvents).
      await runWeekEvents([
        { event_type: "mark_done", date: targetDate, session_ref: sessionId },
      ]);
      // A286 — micro-ricompensa: la conferma si sente. La card fa la sua
      // transizione a "Completed" (session-card, con prefers-reduced-motion).
      confirmFeedback();

      // A207: custom sessions don't feed closed-loop/progression — skip feedback dialog.
      const markedSession = dayPlan?.sessions.find((s) => s.session_id === sessionId);
      if (markedSession?.is_custom) return;

      // Open feedback dialog
      setFeedbackSessionId(sessionId);
      setFeedbackOpen(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save");
    }
  }

  /** Mark a session as skipped */
  async function handleMarkSkipped(sessionId: string) {
    if (!passPaywall()) return;
    if (!weekPlan) return;
    try {
      await runWeekEvents([
        { event_type: "mark_skipped", date: targetDate, session_ref: sessionId },
      ]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save");
    }
  }

  /** Undo a session's done/skipped status */
  async function handleUndo(sessionId: string) {
    if (!weekPlan) return;
    try {
      await runWeekEvents([
        { event_type: "mark_planned", date: targetDate, session_ref: sessionId },
      ]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to undo");
    }
  }

  /** Complete an other-activity (complementary sport) with feedback + optional duration */
  async function handleCompleteOtherActivity(date: string, slot: string | undefined, feedback: string, durationMinutes?: number) {
    if (!weekPlan) return;
    // A245 G-5 (F19): /week clears a stale error before retrying and /today
    // did not — one of the real divergences the duplication had already produced.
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

  /** Undo other-activity completion (B276: per-slot) */
  async function handleUndoOtherActivity(date: string, slot?: string) {
    if (!weekPlan) return;
    // A245 G-5 (F19): /week clears a stale error before retrying and /today
    // did not — one of the real divergences the duplication had already produced.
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
    // A245 G-5 (F19): /week clears a stale error before retrying and /today
    // did not — one of the real divergences the duplication had already produced.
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

  /**
   * Remove a session from the day plan. B424: with its slot (two sessions with
   * the same id on a day), and a key session the server put back on another day
   * is announced, with Undo — like every write that can lose a key session.
   */
  async function handleRemoveSession(sessionId: string, slot?: string) {
    if (!weekPlan) return;
    setError(null);
    try {
      const result = await applyEvents({
        events: [removeSessionEvent(targetDate, sessionId, slot)],
        week_plan: weekPlan,
      });
      updateWeekCache(result.week_plan, siblingsOf(result));
      showAutoReschedules(result.auto_reschedules, runWeekEvents);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to remove session");
    }
  }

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
    // A294: dry run first — confirm when the custom takes a key session's place.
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

  /** Handle outdoor quick-add: add outdoor session to day */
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
    const target = await resolveOutdoorLogTarget(date);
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

  /** After outdoor routes are logged, verify data persisted, then mark complete (D134) */
  async function handleOutdoorLogSuccess(info?: { planSynced?: boolean }) {
    if (!weekPlan || !outdoorLogDate) return;
    try {
      // B371: the log already marked the day done server side (B273) and
      // moved the week's revision — sending complete_outdoor on the copy held
      // here would be a false stale-plan 409. Just reload.
      // B398 (O1) review — and the outdoor sessions, as /week does: the routes
      // on the day card come from ['outdoor','sessions'], which only the weeks
      // were refreshing, so the card kept the routes of the cached list.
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
      // B398 (O1) review: the week is written above; the routes still need the new log.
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
    // A245 G-5 (F19): /week clears a stale error before retrying and /today
    // did not — one of the real divergences the duplication had already produced.
    setError(null);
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

  /** Remove an outdoor session from a day */
  async function handleRemoveOutdoor(date: string) {
    if (!weekPlan) return;
    // A245 G-5 (F19): /week clears a stale error before retrying and /today
    // did not — one of the real divergences the duplication had already produced.
    setError(null);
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

  /** A265 — generate the day's pitch ladder and persist it in one go. */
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

  /** A265 — persist a hand-edited ladder (null clears it). */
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
  async function handleEditOutdoor(date: string) {
    try {
      const data = await getOutdoorLogByDate(date);
      // B410: a multi-crag day asks which crag (it opened the last one only).
      const sessions = sessionsOfDay(data);
      setOutdoorEditSessions(sessions);
      setOutdoorEditData(needsCragPicker(sessions, "edit") ? null : data.session);
      setOutdoorEditDate(date);
      getOutdoorSpots().then((d) => setOutdoorSpots(d.spots)).catch((err) => { console.error("Failed to load outdoor spots:", err); });
    } catch {
      setError("No outdoor session found for this date");
    }
  }

  async function handleEditOutdoorSuccess() {
    setOutdoorEditDate(null);
    setOutdoorEditData(null);
    setOutdoorEditSessions([]);
    // B398 (O1) review — as on /week: refresh the outdoor routes map.
    // `refetchAll()` reloaded state, the week and every resolved session but
    // never the outdoor sessions the routes are read from, so the card kept
    // the routes from before the edit. An edit touches neither the state nor
    // any working load; it can move the week (B277 sync), hence the weeks with
    // the outdoor keys.
    await invalidateOutdoor(qc);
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
    if (!feedbackSessionId) return;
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
          date: targetDate,
          session_id: feedbackSessionId,
          session_duration_seconds: durationMinutes * 60,
          actual: {
            exercise_feedback_v1: feedbackItems,
          },
        }, pain),
        status: "done",
      };
      try {
        await postFeedback(body);
        // Re-fetch week plan so feedback_summary badges appear immediately
        refetchAll();
      } catch {
        // A245 B-4 (F4) — this used to be `catch { /* Non-critical */ }`.
        // Feedback IS the closed loop's fuel: losing it silently desynchronises
        // progression with no signal to anyone.
        queueOrWarn(body);
      }
    } finally {
      setFeedbackOpen(false);
      setFeedbackSessionId(null);
    }
  }

  // Extract exercises + slot from the resolved session for the feedback dialog
  const feedbackSession = feedbackSessionId && dayPlan
    ? dayPlan.sessions.find((s) => s.session_id === feedbackSessionId)
    : null;

  const feedbackSlot = feedbackSession?.slot ?? "";
  // B408: the duration pre-fill is the session's own estimate (what its card shows).
  const feedbackEstimatedMin = sessionEstimatedMinutes(feedbackSession);

  const feedbackExercises = extractFeedbackExercises(
    feedbackSession,
  );

  const title = isViewingToday ? "Today" : formatDateSubtitle(targetDate);
  const subtitle = isViewingToday
    ? formatDateSubtitle(targetDate)
    : undefined;

  /** The day's card (and so its sessions' Start buttons) is on screen. */
  const dayCardVisible = !loading && !error && !isPaused && !!dayPlan && !heroState;
  // B396 — the banner is only for a session no card here can resume: when the
  // card is on screen its button already says "Resume · n/m". Decided once
  // the page knows what it shows (not during the skeleton), so it never
  // appears and then vanishes above Start.
  const showResumeBanner =
    !loading && !!resumeSession && !isResumableOnCard(resumeSession, dayCardVisible ? dayPlan : null);
  // B396 — a refresh that fails over a plan still on screen is a line, not
  // the red box (which pushed Start ~140px down over a perfectly usable plan).
  const refreshFailedOverPlan = !error && !!queryError && !!weekPlan;
  const showErrorBox = !loading && (!!error || (!!queryError && !weekPlan && !weekBehind));

  /** B396 — Discard is undoable (it used to delete the progress on one tap). */
  function handleDiscardResume() {
    if (!resumeSession) return;
    let restore: (() => void) | null = null;
    try {
      restore = discardSavedSession(window.localStorage, resumeSession.key);
    } catch {
      restore = null; // storage blocked
    }
    setResumeSession(null);
    if (!restore) return;
    toast("Session progress discarded", {
      duration: 8000,
      action: { label: "Undo", onClick: restore },
    });
  }

  return (
    <>
      <TopBar title={title} subtitle={subtitle} />

      <main className="relative z-10 mx-auto max-w-2xl space-y-4 p-4">
        {/* A308 — above the day's session only what is time-critical: the
            checkout confirmation, a session in progress, the retest reminder
            and the weekly check-in. The rest follows the session. */}

        {/* Checkout success banner */}
        {checkoutSuccess && (
          <Banner tone="success" className="text-success">
            Your subscription is active. Welcome to climb-agent Pro!
          </Banner>
        )}

        {/* B414 (ORPHAN): a played session the server refused because it left
            the plan — waiting on the device for the athlete's choice. */}
        <OrphanSessionsBanner authReady={authReady} />

        {/* Resume in-progress session banner.
            B396 — only for a session no card on this page can resume (another
            day, a finished card); Resume is the full-width 44px action and
            Discard a secondary one with Undo. */}
        {showResumeBanner && resumeSession && (
          <Banner tone="warning" className="space-y-2">
            <p className="text-sm font-medium text-warning">
              You have a session in progress — exercise {resumeSession.completedCount} of {resumeSession.totalCount}
            </p>
            <p className="text-xs text-warning/70">
              {resumeSession.state.sessionName}
              {resumeSession.date !== targetDate && ` \u00b7 ${formatDateSubtitle(resumeSession.date)}`}
            </p>
            <button
              type="button"
              className="flex min-h-[44px] w-full items-center justify-center gap-1.5 rounded-md bg-warning px-4 text-sm font-medium text-surface-base transition-colors hover:bg-warning/90"
              onClick={() => router.push(`/guided/${resumeSession.date}/${resumeSession.sessionId}`)}
            >
              <Play className="size-4" aria-hidden="true" />
              Resume
            </button>
            <button
              type="button"
              className="min-h-[44px] w-full rounded-md text-sm text-warning/80 transition-colors hover:bg-warning/10"
              onClick={handleDiscardResume}
            >
              Discard progress
            </button>
          </Banner>
        )}

        {/* Loading state */}
        {/* A245 F-6 (F14): a skeleton that reserves the real height, not a
            centred spinner that lets the page snap from empty to full. */}
        {(loading || (stateQuery.isFetching && !hasMacrocycle)) && <TodaySkeleton />}

        {/* B396 — a refresh failed, the plan on screen is the saved one. */}
        {refreshFailedOverPlan && !loading && (
          <div
            role="status"
            className="flex items-center justify-between gap-2 rounded-lg border border-border-subtle bg-surface-raised pl-3 text-xs text-fg-muted"
          >
            <span>
              Saved plan{updatedAtLabel(weekQuery.dataUpdatedAt) && ` \u00b7 ${updatedAtLabel(weekQuery.dataUpdatedAt)}`}
            </span>
            <button
              type="button"
              className="min-h-[44px] rounded-md px-3 font-medium text-primary transition-colors hover:bg-primary/10"
              onClick={refetchAll}
            >
              Retry
            </button>
          </div>
        )}

        {/* B396 — the cached week is last week's (Monday) and this week's
            cannot come right now: say so instead of "No sessions planned". */}
        {behindNotice === "offline" && (
          <div className="rounded-lg border border-dashed p-8 text-center">
            <p className="text-lg font-medium">You&apos;re offline</p>
            <p className="mt-2 text-sm text-muted-foreground">
              This device only has last week&apos;s plan saved. Connect to load
              this week&apos;s sessions.
            </p>
          </div>
        )}
        {behindNotice === "not_loaded" && (
          <div className="rounded-lg border border-dashed p-8 text-center">
            <p className="font-medium">This week&apos;s plan isn&apos;t here yet</p>
            <p className="mt-2 text-sm text-muted-foreground">
              {weekQuery.isError
                ? "We couldn\u2019t load it \u2014 check your connection and try again."
                : "The plan saved on this device is last week\u2019s. Try again in a moment."}
            </p>
            <Button variant="outline" className="mt-3 min-h-[44px]" onClick={refetchAll}>
              Retry
            </Button>
          </div>
        )}

        {/* Error state */}
        {showErrorBox && (
          <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-center">
            {/* A308 — a sentence first; the raw message stays, small, for support. */}
            <p className="text-sm font-medium text-destructive">
              {error ? "Something went wrong." : "Couldn\u2019t load today\u2019s plan. Check your connection."}
            </p>
            <p className="mt-1 text-xs text-fg-muted">
              {error ?? (queryError instanceof Error ? queryError.message : "Failed to load data")}
            </p>
            <Button variant="outline" className="mt-3 min-h-[44px]" onClick={refetchAll}>
              Retry
            </Button>
          </div>
        )}


        {/* B292b — offline, with nothing cached for this device yet.
         *
         * Clerk cannot initialise without the network, so we genuinely do not
         * know who this is and there is no cached plan to fall back on. Say so.
         * Before this, the page sat blank (or, worse, invited an established
         * user to redo their onboarding). */}
        {/* B396 — only once we have stopped waiting for Clerk (offline, or it
            never loaded): while it loads on a working connection this flashed
            on every reload. */}
        {!loading && !identityKnown && authWaitExpired && !weekPlan && !hasMacrocycle && !weekBehind && (
          <div className="rounded-lg border border-dashed p-8 text-center">
            <p className="text-lg font-medium">You&apos;re offline</p>
            <p className="mt-2 text-sm text-muted-foreground">
              We can&apos;t verify your session without a connection, and this
              device hasn&apos;t saved your plan yet. Connect once and it will be
              available offline from then on.
            </p>
          </div>
        )}

        {/* No macrocycle — prompt to start onboarding (true new user only).
         *
         * B292 — `loading` is `isLoading`, which is FALSE as soon as any cached
         * value exists, including a restored-but-empty one (A245 B-2 added
         * cache persistence). An established user could therefore be told
         * "Welcome to climb-agent! Complete your onboarding" while the real
         * state was still in flight — the worst possible message for someone
         * who has been training for months.
         *
         * Never claim the user has no plan while we are still asking. */}
        {stateLoadedOk && identityKnown && !weekPlan && !hasMacrocycle && (
          <div className="rounded-lg border border-dashed p-8 text-center">
            <p className="text-lg font-medium">Welcome to climb-agent!</p>
            <p className="mt-2 text-sm text-muted-foreground">
              Complete your onboarding to get your first training plan.
            </p>
            <Link
              href="/onboarding/welcome"
              className="mt-4 inline-flex min-h-[44px] items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground"
            >
              Start Onboarding
            </Link>
          </div>
        )}

        {/* B257: macrocycle exists but the current week resolves to a past,
            immutable week (cycle ended) — explain instead of showing onboarding.
            The "Plan your next cycle" CTA below provides the action. */}
        {!loading && !error && !weekPlan && hasMacrocycle && pastWeekUnavailable && (
          <div className="rounded-lg border border-dashed p-8 text-center">
            <p className="font-medium">Nothing scheduled for today</p>
            <p className="mt-2 text-sm text-muted-foreground">
              Your training plan has ended. Past weeks stay exactly as you
              trained them and aren&apos;t regenerated — start your next cycle to
              keep training.
            </p>
          </div>
        )}

        {/* A246 (F52) — periodic retest reminder. The backend has emitted this
            every ~6 weeks since it was built; until now nothing rendered it, so
            the recalibration it triggers never happened for anyone. Placed
            above the check-in because it decides what NEXT week contains. */}
        {!loading && !error && isViewingToday && testReminder && (
          <TestReminderCard reminder={testReminder} onResponded={refetchAll} />
        )}

        {/* B414 (B414-4) — a tested max that expires: from 14 days before its
            validity ends, «Do the test» or «Postpone the expiry». Not
            dismissable; nothing switches off at the expiry. */}
        {!loading && !error && isViewingToday && (
          <TestExpiryCard
            status={weekData?.retest_status}
            onChanged={refetchAll}
            onCycleEnded={() => {
              setNewCycleMounted(true);
              setNewCycleDialogOpen(true);
            }}
          />
        )}

        {/* Weekly check-in card (Sunday / Monday morning grace).
            B396 — not over last week's cached plan (Monday): it reads the
            plan to decide whether the week already started. */}
        {!loading && !error && isViewingToday && !weekBehind && (
          <WeeklyCheckinCard weekPlan={weekPlan} onPlanUpdated={refetchAll} />
        )}

        {/* A294 — only when a key session of this week is owed or at risk. */}
        {!loading && !error && isViewingToday && !isPaused && (
          <KeySessionsCard status={keyStatus} compact collapsible onApplyProposal={handleApplyKeyProposal} onApplyTopup={handleApplyKeyTopup} />
        )}

        {/* A330 (D288-FE) — a reduced week suggested from next Monday (very
            hard sessions, a pain report): a note, the plan stays as it is. */}
        {!loading && !error && isViewingToday && !isPaused && (
          <ReducedWeekCard suggestion={weekData?.reduced_week} />
        )}

        {/* A301 — the alerts of the day shown (recovery guards + lunch rules):
            a heads-up, the sessions stay as planned. A308: only those that no
            session card below shows inline, so each alert is said once. */}
        {!loading && !error && !isPaused && dayPlan && (
          <WeekAlertsCard
            guardWarnings={guardWarnings}
            weekPlan={weekPlan}
            date={dayPlan.date}
            compact
            excludeSessionAlerts={!heroState}
          />
        )}

        {/* A223: plan paused — replaces today's sessions until resumed.
            A286: stesso componente di /week (era una card scritta a mano qui). */}
        {!loading && !error && isPaused && (
          <PausedBanner since={pausedSince} variant="prominent" />
        )}

        {/* Day plan — suppressed when hero is active (A217 rest-day dedup) */}
        {!loading && !error && !isPaused && dayPlan && !heroState && (
          <DayCard
            day={dayPlan}
            // A308 — TopBar already says "Today" and the date; the cue moves
            // inside the session it belongs to.
            hideHeader={isViewingToday}
            showDailyCue
            keyStatus={keyStatus}
            guardWarnings={guardWarnings}
            gyms={gyms}
            homeEquipment={homeEquipment}
            outdoorRoutes={outdoorRoutesMap[dayPlan.date]}
            outdoorDurationMinutes={outdoorDurationMap[dayPlan.date]}
            outdoorLoadScore={outdoorLoadMap[dayPlan.date]}
            hasQuaderno={quadernoDays?.includes(dayPlan.date)}
            weekPlan={weekPlan}
            onSessionUpdated={(updatedPlan, siblings) => {
              // B153d: use response data when available to avoid 422 reload race
              if (updatedPlan) { updateWeekCache(updatedPlan, siblings); } else { refetchAll(); }
            }}
            onMarkDone={handleMarkDone}
            onMarkSkipped={handleMarkSkipped}
            onUndo={handleUndo}
            onRemoveSession={handleRemoveSession}
            onReplan={(date, sessionIndex) => { setReplanDate(date); setReplanSessionIndex(sessionIndex); }}
            onQuickAdd={(date) => { if (!passPaywall()) return; setQuickAddDate(date); }}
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
            outdoorPlanGenerating={outdoorPlanBusy === dayPlan.date}
            outdoorPlanSaving={outdoorPlanBusy === dayPlan.date}
            onEditOutdoor={handleEditOutdoor}
            onUndoOutdoor={handleUndoOutdoor}
            onRemoveOutdoor={handleRemoveOutdoor}
            freeSessions={freeSessions as never}
            onDeleteFreeSession={async (sessionId: string) => {
              try {
                await deleteFreeSession(sessionId);
                // A245 F-5 / B386: cache-owned (derived from ['state']), so
                // refetch instead of filtering a local copy.
                invalidateFreeSessionHistory(qc);
              } catch { /* ignore */ }
            }}
          />
        )}

        {/* A-ACTIVATION-TIMING Day 3: empty-state hero (today-viewing only) */}
        {!loading && !error && !isPaused && heroState && (
          <TodayHeroCTA
            state={heroState}
            nextSession={heroState === "pre_start" ? nextSessionInfo : heroNextSession}
            startDate={macrocycleStart}
            onPreviewNextSession={
              heroNextSession
                ? () => router.push(`/today?date=${heroNextSession.date}`)
                : undefined
            }
            onPreviewFirstSession={
              nextSessionInfo
                ? () => router.push(`/week?date=${nextSessionInfo.date}`)
                : undefined
            }
            onChangeStartDate={() => router.push("/onboarding/start-week")}
          />
        )}

        {/* A335 (D289-3 a) — right under the closed day (or the rest-day hero). */}
        {!loading && !error && tomorrow && <TomorrowCard summary={tomorrow} />}

        {/* Non-today navigation with empty/missing day → minimal fallback */}
        {!loading && !error && !heroState && weekPlan && !isViewingToday &&
          (!dayPlan || dayPlan.sessions.length === 0) && (
            <div className="rounded-lg border border-dashed p-8 text-center">
              <p className="text-muted-foreground">No sessions on this day</p>
              {dayPlan && (
                <p className="mt-1 text-sm text-muted-foreground">
                  Enjoy the rest and recover for the next session.
                </p>
              )}
            </div>
          )}

        {/* A286 — tutto quello che segue stava SOPRA la sessione del giorno:
            per arrivare all'allenamento di oggi bisognava scorrere progress bar,
            meteo, coach e due banner educativi. La sessione ora è il primo
            blocco sotto l'header; questi restano, ma dopo. */}

        {/* Week progress bar */}
        {!loading && !error && weekPlan && (
          <WeekProgressBar weekPlan={weekPlan} loadDone={weekData?.load_done} freeSessions={weekFreeSessions} freeSessionsLoaded={weekFreeSessionsLoaded} outdoorLoad={weekOutdoorLoad} />
        )}

        {/* A-NEW-MACRO: end-of-cycle CTA — only on the live "today" view */}
        {showNewCycleBanner && (
          <Banner tone="primary" className="space-y-2">
            <p className="text-sm font-medium">
              {cycleStatus.isPastEndDate
                ? "Your macrocycle is complete."
                : "Final week — ready to plan your next cycle?"}
            </p>
            <button
              type="button"
              className="min-h-[44px] rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90 transition-colors"
              onClick={() => {
                setNewCycleMounted(true);
                setNewCycleDialogOpen(true);
              }}
            >
              {cycleStatus.isPastEndDate
                ? "Plan your next cycle →"
                : "Start new macrocycle →"}
            </button>
          </Banner>
        )}

        {/* A264: hand-written note from the founder to this specific athlete.
            Renders only when user_state.founder_note exists and is undismissed,
            and only on the live "today" view — a note about your training is
            noise when you are looking back at last Tuesday. A308: below the
            session, with the other notes. */}
        <FounderNoteCard
          note={stateQuery.data?.founder_note as FounderNote | undefined}
          isViewingToday={isViewingToday}
        />

        {/* A224: live weather card — current location, today view only */}
        {!loading && !error && isViewingToday && <WeatherCard />}

        {/* A-COACH-V1a: AI coach entry point (bottom nav is full) */}
        {!loading && !error && isViewingToday && <CoachCard />}

        {/* C203: boulder phase tip — discipline-gated, dismissible per-phase */}
        {!loading && !error && dayPlan && boulderPhaseTip && !phaseTipDismissed && (
          <Banner tone="info" onDismiss={dismissPhaseTip}>
            <p className="font-medium text-info capitalize">
              {phaseId?.replace(/_/g, " ")} phase
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {boulderPhaseTip}
            </p>
          </Banner>
        )}

        {/* A202: feedback loop education banner (A335: hidden once feedback is a habit) */}
        {!loading && !error && dayPlan && feedbackEduVisible && (
          <Banner tone="primary" onDismiss={dismissFeedbackEdu}>
            <p className="font-medium text-primary">
              Your feedback adapts your training
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              After each exercise, your rating (easy/ok/hard) automatically adjusts weight and volume in future sessions. The more feedback you give, the more precise your plan becomes.
            </p>
          </Banner>
        )}

        {/* A217: daily motivational quote. A308: a text row — the 4:5 stock
            photo was the tallest thing on the page and the same every day. */}
        {quote && !loading && (
          <figure className="rounded-xl border border-border-subtle bg-surface-raised p-4">
            <blockquote className="text-sm italic leading-relaxed text-fg">
              &ldquo;{quote.text}&rdquo;
            </blockquote>
            <figcaption className="mt-2 text-right text-xs text-fg-muted">
              — {quote.author}
            </figcaption>
          </figure>
        )}

        {/* A234: daily feature-discovery tip below the quote */}
        {isViewingToday && !loading && !error && (
          <DailyTipCard date={targetDate} />
        )}
      </main>

      {/* A235: one-time phase-transition celebration.
          B293: first in the interruption queue — the milestone toast below
          waits for this to settle (no-show) or be dismissed. */}
      {isViewingToday && !loading && (
        <PhaseCelebration
          state={stateQuery.data}
          onSettled={handlePhaseSettled}
          onClosed={handlePhaseClosed}
        />
      )}

      {/* A239: milestone unlock toasts (B293: gated behind the phase modal;
          if user state failed to load the modal can never settle — let the
          toast through rather than suppressing it forever) */}
      {isViewingToday && !loading && (
        <MilestoneToast enabled={phaseGateOpen || stateQuery.isError} />
      )}

      {/* Post-session feedback dialog */}
      <FeedbackDialog
        open={feedbackOpen}
        onClose={() => {
          setFeedbackOpen(false);
          setFeedbackSessionId(null);
        }}
        onSubmit={handleFeedbackSubmit}
        exercises={feedbackExercises}
        estimatedMinutes={feedbackEstimatedMin}
        slot={feedbackSlot}
        gradeSystem={boulderGradeSystemOf(stateQuery.data)}
        authReady={authReady}
      />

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
          setQuickAddDate(null);
          router.push(`/free-session?context=standalone&date=${quickAddDate || targetDate}`);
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
          <OutdoorLogForm
            spots={outdoorSpots}
            defaultDate={outdoorLogDate ?? undefined}
            defaultSpotName={outdoorAddingCrag ? undefined : dayPlan?.outdoor_spot_name}
            defaultDiscipline={dayPlan?.outdoor_discipline}
            defaultGrade={currentGrade ?? undefined}
            onSuccess={handleOutdoorLogSuccess}
          />
        </DialogContent>
      </Dialog>

      {/* A-NEW-MACRO: shared Start New Macrocycle dialog.
          B396 review — mounted (and its chunk fetched) on the first tap on
          the banner, not as soon as the banner can show. A chunk that cannot
          load closes it with a toast instead of crashing /today. The failure
          lasts for the life of the page (React.lazy and the bundler keep the
          rejection), so the toast offers a reload when online. */}
      {newCycleMounted && (
        <ChunkErrorBoundary
          onError={() => {
            setNewCycleDialogOpen(false);
            setNewCycleMounted(false);
            notifyChunkLoadFailure();
          }}
        >
          <StartNewMacrocycleDialog
            open={newCycleDialogOpen}
            onOpenChange={setNewCycleDialogOpen}
            state={stateQuery.data ?? null}
            onSuccess={() => {
              qc.invalidateQueries({ queryKey: ["state"] });
              qc.invalidateQueries({ queryKey: ["week"] });
            }}
          />
        </ChunkErrorBoundary>
      )}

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
    </>
  );
}

export default function TodayPage() {
  return (
    <Suspense
      // B396 — the same skeleton the page shows while loading, in the same
      // container: one transition (skeleton → content), not spinner →
      // skeleton → content. The TopBar's date is left out: this fallback is
      // prerendered at build time, so any date here would be the build's.
      fallback={
        <>
          {/* A non-breaking space keeps the subtitle's line, so the bar does
              not grow when the date arrives. */}
          <TopBar title="Today" subtitle={"\u00a0"} />
          <main className="relative z-10 mx-auto max-w-2xl space-y-4 p-4">
            <TodaySkeleton />
          </main>
        </>
      }
    >
      <TodayContent />
    </Suspense>
  );
}

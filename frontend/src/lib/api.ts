import {
  SESSION_NOT_IN_PLAN,
  SESSION_NOT_IN_PLAN_MESSAGE,
  parseSessionNotInPlan,
  type DaySessionRef,
  type SessionNotInPlanInfo,
} from "@/lib/session-not-in-plan";
import type { CardioLast } from "@/lib/cardio-log";
import type { LoadUnit } from "@/lib/load-units";
import type { AutoReschedule } from "@/lib/auto-reschedule";
import type {
  OnboardingData,
  OnboardingDefaults,
  UserState,
  ResolvedSession,
  WeekPlan,
  Macrocycle,
  AssessmentProfile,
  Exercise,
  SessionMeta,
  OutdoorAttempt,
  OutdoorSpot,
  OutdoorSession,
  OutdoorStats,
  OutdoorStrategyResponse,
  OutdoorDayType,
  OutdoorPitchLadder,
  OutdoorSessionStartResponse,
  OutdoorSessionFinishResponse,
  QuadernoInfo,
  WeeklyReport,
  MonthlyReport,
  Quote,
  DailyTipResponse,
  MonthlyHeatmapData,
  MilestonesResponse,
  CustomSession,
  CustomSessionSummary,
  CustomSessionExercise,
  BuilderExercise,
  WarmupCooldownBlock,
  Weather,
  TestReminder,
  TestReminderOption,
  RetestAxis,
  RetestStatus,
  KeyStatus,
  KeyConflict,
  GuardWarning,
  ReducedWeekSuggestion,
  AdaptiveSuggestion,
  LoadDone,
} from "./types";
import { localToday } from "./key-sessions";
import {
  STALE_PLAN_MESSAGE,
  emitStalePlan,
  isRetrySafeEvents,
  parseStalePlanBody,
  withBaseRevision,
  type StalePlanBody,
} from "./plan-revision";
import { notifyLimitationSuggestions, type LimitationSuggestion } from "./limitation-suggestions";
import { notifyStaleExercises, type StaleExercise } from "./stale-exercises";
import { notifyLimitSummary, type LimitSummary } from "./limit-problems";
import { notifyBwLadderUpdates, type BwLadderUpdate } from "./bw-ladder";
import { notifyAdaptiveSuggestion } from "./adaptive-suggestion";
import type { EvidenceStyle, GradeEvidence } from "./grade-evidence";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/** Status used when we have a Clerk session but could not mint a token. */
export const AUTH_UNAVAILABLE_STATUS = 499;

/**
 * A245 C-2 (F9, client half) — this used to swallow every Clerk failure and
 * send the request WITHOUT an Authorization header.
 *
 * The backend half is already closed: since B285, `_auth_enforced()` makes an
 * unauthenticated request 401 instead of serving EMPTY_TEMPLATE with HTTP 200.
 * But the client should not fire a request it knows is unauthenticated in the
 * first place — doing so turned "Clerk could not refresh the token right now"
 * into a round trip whose only possible outcome is a 401, which then triggers
 * the sign-in redirect (F51) and drops the user out of the app.
 *
 * Distinction that matters: NO session means genuinely signed out (let it
 * through, the backend answers 401 authoritatively). A session that exists but
 * cannot produce a token is a transient local failure — raise, do not send.
 */
async function _getAuthHeaders(): Promise<Record<string, string>> {
  if (typeof window === "undefined") return {};
  const session = window.Clerk?.session;
  if (!session) return {};
  try {
    const token = await session.getToken();
    if (token) return { Authorization: `Bearer ${token}` };
  } catch {
    // fall through to the throw below
  }
  throw new ApiError(
    AUTH_UNAVAILABLE_STATUS,
    "Could not verify your session. Check your connection and try again.",
  );
}

/**
 * F7 (A245) — nessuna fetch deve poter restare appesa per sempre.
 *
 * Su rete scarsa una connessione TCP stallata non fallisce mai: il `retry: 1`
 * globale di React Query non scatta, lo spinner gira all'infinito e l'unica via
 * d'uscita è ricaricare la PWA — esattamente nel contesto d'uso primario
 * (palestra/falesia senza campo).
 *
 * `AbortSignal.any()` non è usata di proposito: è iOS 17.4+ e gli utenti PWA
 * iPhone sono il target dichiarato. Il combinatore manuale copre tutti i device.
 */
const DEFAULT_TIMEOUT_MS = 15_000;
/** Endpoint legittimamente lenti (LLM o generazione macrociclo). */
const SLOW_PATHS = ["/api/coach/", "/api/onboarding/complete", "/api/macrocycle/"];
const SLOW_TIMEOUT_MS = 60_000;

function timeoutFor(path: string): number {
  return SLOW_PATHS.some((p) => path.startsWith(p)) ? SLOW_TIMEOUT_MS : DEFAULT_TIMEOUT_MS;
}

/** Combina il signal del chiamante (React Query) con un timeout locale. */
function linkedAbort(caller: AbortSignal | null | undefined, ms: number) {
  const ctrl = new AbortController();
  const timer = setTimeout(
    () => ctrl.abort(new DOMException("Request timed out", "TimeoutError")),
    ms,
  );
  const onAbort = () => ctrl.abort(caller?.reason);
  if (caller) {
    if (caller.aborted) ctrl.abort(caller.reason);
    else caller.addEventListener("abort", onAbort, { once: true });
  }
  return {
    signal: ctrl.signal,
    cleanup: () => {
      clearTimeout(timer);
      caller?.removeEventListener("abort", onAbort);
    },
  };
}

/** Status sintetico per un fallimento di rete/timeout (nessuna risposta HTTP). */
export const NETWORK_ERROR_STATUS = 0;

async function request<T>(path: string, options?: RequestInit, _isRetry = false): Promise<T> {
  const authHeaders = await _getAuthHeaders();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...authHeaders,
    ...((options?.headers as Record<string, string>) || {}),
  };
  const { signal, cleanup } = linkedAbort(options?.signal, timeoutFor(path));
  try {
    return await _send<T>(path, options, headers, signal, _isRetry);
  } catch (err) {
    // Il timeout è nostro; un abort del chiamante (unmount, query cancellata)
    // deve propagarsi invariato perché React Query lo riconosca.
    if (err instanceof DOMException && err.name === "TimeoutError") {
      throw new ApiError(
        NETWORK_ERROR_STATUS,
        "Network too slow — check your connection and try again.",
      );
    }
    throw err;
  } finally {
    cleanup();
  }
}

async function _send<T>(
  path: string,
  options: RequestInit | undefined,
  headers: Record<string, string>,
  signal: AbortSignal,
  _isRetry: boolean,
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    signal,
  });
  // B155: on 401, retry once after 500ms — Clerk token may not be ready yet.
  // Gli header vanno RIcostruiti: il punto del retry è raccogliere il token che
  // al primo tentativo non c'era ancora.
  if (res.status === 401 && !_isRetry && typeof window !== "undefined") {
    console.warn(`[B155] 401 on ${path} — retrying in 500ms (Clerk may still be loading)`);
    await new Promise((r) => setTimeout(r, 500));
    const retryHeaders = { ...headers, ...(await _getAuthHeaders()) };
    return _send<T>(path, options, retryHeaders, signal, true);
  }
  if (res.status === 401 && typeof window !== "undefined") {
    // A245 C-3 (F51) — this was an unconditional `window.location.href =
    // "/sign-in"`: a full document load that throws away every bit of
    // in-memory state, and offline cannot even complete because /sign-in is
    // not in the precache. The user was left on a dead white page.
    //
    // Offline, a 401 is not trustworthy evidence that the session ended, so
    // surface it as an error the caller can render and leave the user where
    // they are. Online, still send them to sign in — but via the router-free
    // soft path so the SW can serve it.
    if (navigator.onLine === false) {
      throw new ApiError(401, "Session could not be verified while offline.");
    }
    window.location.href = "/sign-in";
    throw new ApiError(401, "Session expired");
  }
  if (!res.ok) {
    const body = await res.text();
    if (res.status === 402) {
      // B272: friendly backstop for subscription-gated endpoints — surface
      // the backend detail (tailored by trial status) instead of a raw
      // "API 402: {...}" string on every gated mutation.
      let detail = "";
      try {
        detail = (JSON.parse(body) as { detail?: string }).detail ?? "";
      } catch {
        // non-JSON body — fall through to the generic copy
      }
      throw new ApiError(
        402,
        detail || "Subscription required. Manage your plan in Settings.",
      );
    }
    // B414: a session that is not in the plan any more — before the stale
    // check (its 409 carries no revision), and never a generic 422.
    const orphan = parseSessionNotInPlan(res.status, body);
    if (orphan) throw new SessionNotInPlanError(res.status, orphan);
    if (res.status === 409) {
      // B371: a write on an older revision of the week — nothing was saved.
      const stale = parseStalePlanBody(body);
      if (stale) throw new StalePlanError(stale);
    }
    throw new ApiError(res.status, `API ${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

/**
 * The server's own explanation for a failed call, for UI that would otherwise
 * have to guess (B314).
 *
 * `request()` packs generic failures as `API 422: {"detail":"..."}` — fine for
 * a log, useless in a card. Guessing instead is worse: B313's surface override
 * showed "is there a boulder wall at this gym?" for *every* error, so a plain
 * 404 (backend not deployed yet) read as a gym-equipment problem and sent us
 * hunting for a bug that did not exist.
 */
export function apiErrorDetail(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) return fallback;
  // B371: the stale-plan sentence is the whole explanation.
  if (err instanceof StalePlanError) return err.message;
  if (err.status === 404) {
    return "This feature needs a newer version of the app — reload the page and try again.";
  }
  const body = /\{[\s\S]*\}\s*$/.exec(err.message);
  if (body) {
    try {
      const detail = (JSON.parse(body[0]) as { detail?: unknown }).detail;
      if (typeof detail === "string" && detail) return detail;
      // A292: structured details ({code, message}) carry their own sentence.
      if (detail && typeof detail === "object") {
        const message = (detail as { message?: unknown }).message;
        if (typeof message === "string" && message) return message;
      }
    } catch {
      /* not JSON — fall through */
    }
  }
  return fallback;
}

/** Error thrown by `request()` with the HTTP status attached (B272) — lets
 * callers branch on status without parsing the message string. */
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * B414 (INBOX-2026-11-04-ORPHAN) — the session being logged is no longer on
 * that day of the plan; nothing was saved. Shapes and the recognizer live in
 * `session-not-in-plan.ts` (no dependency on this module, so code that only
 * needs to recognize the error does not pull — or have to mock — the client).
 */
export class SessionNotInPlanError extends ApiError {
  readonly code = SESSION_NOT_IN_PLAN;
  date: string | null;
  sessionId: string | null;
  /** The day as the server sees it (409 of /feedback only). */
  daySessions: DaySessionRef[] | null;
  constructor(status: number, info: SessionNotInPlanInfo) {
    super(status, SESSION_NOT_IN_PLAN_MESSAGE);
    this.name = "SessionNotInPlanError";
    this.date = info.date ?? null;
    this.sessionId = info.session_id ?? null;
    this.daySessions = Array.isArray(info.day_sessions) ? info.day_sessions : null;
  }
}

/**
 * B371 — 409 on a write that edited an older revision of the week. Nothing was
 * saved. `currentPlan` is the stored week (for a safe retry); the app-level
 * watcher refetches the week and shows the toast.
 */
export class StalePlanError extends ApiError {
  currentRevision: number;
  weekStart: string | null;
  currentPlan: WeekPlan | null;
  constructor(body: StalePlanBody) {
    super(409, STALE_PLAN_MESSAGE);
    this.name = "StalePlanError";
    this.currentRevision = body.current_revision;
    this.weekStart = body.week_start ?? null;
    this.currentPlan = body.week_plan ?? null;
  }
}

/**
 * B371 — a write that ships the week plan: adds `base_revision`, and on a 409
 * tells the watcher (refetch + toast) before rethrowing.
 */
async function revisionedWrite<T>(path: string, data: { week_plan?: WeekPlan | null } & Record<string, unknown>): Promise<T> {
  try {
    return await request<T>(path, { method: "POST", body: JSON.stringify(withBaseRevision(data)) });
  } catch (e) {
    if (e instanceof StalePlanError) emitStalePlan({ retried: false, weekStart: e.weekStart });
    throw e;
  }
}

// State
export const getState = () => request<UserState>("/api/state");
export const putState = (patch: Record<string, unknown>) =>
  request<UserState>("/api/state", { method: "PUT", body: JSON.stringify(patch) });
export const deleteState = () =>
  request<{ status: string; state: UserState }>("/api/state", { method: "DELETE" });
export const getStateStatus = () =>
  request<{ is_macrocycle_stale: boolean }>("/api/state/status");

// Catalog
export const getExercises = async () => {
  const data = await request<{ exercises: Array<Exercise & { id: string }>; count: number }>("/api/catalog/exercises");
  return {
    ...data,
    exercises: data.exercises.map((e) => ({ ...e, exercise_id: e.exercise_id || e.id })),
  };
};
export const getSessions = () =>
  request<{ sessions: SessionMeta[]; count: number }>("/api/catalog/sessions");

// Onboarding
export const getOnboardingDefaults = () =>
  request<OnboardingDefaults>("/api/onboarding/defaults");
export const completeOnboarding = (data: OnboardingData, extra?: RequestInit) =>
  request<{ profile: AssessmentProfile; macrocycle: Macrocycle }>("/api/onboarding/complete", {
    method: "POST",
    body: JSON.stringify(data),
    ...extra,
  });
export const setStartWeek = (offsetWeeks: number) =>
  request<{ status: string; start_date: string; offset_applied: number }>(
    "/api/onboarding/start-week",
    { method: "POST", body: JSON.stringify({ offset_weeks: offsetWeeks }) }
  );

// B293 — server-side wizard draft (survives a forced re-auth mid-wizard)
export type OnboardingDraft = {
  data: OnboardingData;
  deepest_step: number;
  saved_at: number | null;
};
export const getOnboardingDraft = () =>
  request<{ draft: OnboardingDraft | null }>("/api/onboarding/draft");
export const putOnboardingDraft = (draft: OnboardingDraft) =>
  request<{ status: string }>("/api/onboarding/draft", {
    method: "PUT",
    body: JSON.stringify(draft),
  });

// Assessment
export const computeAssessment = (
  assessment?: Record<string, unknown>,
  goal?: Record<string, unknown>
) =>
  request<{ profile: AssessmentProfile }>("/api/assessment/compute", {
    method: "POST",
    body: JSON.stringify({ assessment, goal }),
  });

// A292 (R6b) — onsight evidence from the outdoor log
export const getGradeEvidence = () =>
  request<GradeEvidence>("/api/assessment/grade-evidence");
export const confirmGrade = (body: {
  decision: "confirm" | "dismiss";
  grade?: string;
  routes: Array<{ key: string; style: EvidenceStyle }>;
}) =>
  request<{ decision: "confirm" | "dismiss"; field: string; grade?: string; dismissed?: string }>(
    "/api/assessment/confirm-grade",
    { method: "POST", body: JSON.stringify({ field: "lead_max_os", ...body }) },
  );

// Macrocycle
export const generateMacrocycle = (
  startDate?: string,
  totalWeeks = 12,
  fromPhase?: string, // "current" = incremental, undefined = full regen
) =>
  request<{ macrocycle: Macrocycle }>("/api/macrocycle/generate", {
    method: "POST",
    body: JSON.stringify({
      start_date: startDate,
      total_weeks: totalWeeks,
      from_phase: fromPhase,
    }),
  });

/** A-NEW-MACRO: start a fresh macrocycle with mandatory goal review.
 * Atomic backend flow: archive current → update goal → recompute profile →
 * generate → set initial_tests_requested → invalidate cache. Subscription-gated.
 */
export const startNewMacrocycle = (
  body: import("@/lib/types").StartNewCycleRequest,
) =>
  request<import("@/lib/types").StartNewCycleResponse>(
    "/api/macrocycle/start-new-cycle",
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );

// A223: plan pause / resume
export interface PauseResponse {
  paused: boolean;
  active_since?: string | null;
  offset_days: number;
  shifted_days?: number;
  end_date?: string;
  weeks_shifted?: number;
  weeks_dropped?: number;
}

export const pausePlan = () =>
  request<PauseResponse>("/api/plan/pause", { method: "POST" });

export const resumePlan = () =>
  request<PauseResponse>("/api/plan/resume", { method: "POST" });

// Week
export const getWeek = (weekNum: number, force?: boolean, preserveBefore?: string) => {
  const params = new URLSearchParams();
  if (force) params.set("force", "true");
  if (preserveBefore) params.set("preserve_before", preserveBefore);
  // A294: client-local day for the key-session status (the server is on UTC).
  params.set("today", localToday());
  const qs = params.toString();
  // B257: a past week with no cached data fails closed — week_plan is null and
  // past_week_unavailable is true (past weeks are immutable, never regenerated).
  return request<{
    week_num: number;
    phase_id: string;
    week_plan: WeekPlan | null;
    past_week_unavailable?: boolean;
    /**
     * A245 G-4 (F52) — the periodic retest reminder.
     *
     * The backend emits this every ~6 weeks (`should_show_test_reminder`,
     * planner_v2), and a whole endpoint exists to answer it
     * (`POST /api/week/test-reminder-response`, with confirm / postpone /
     * skip). It was absent from this type and read by NOTHING in the client, so
     * the reminder has never reached a user: periodic recalibration — a pillar
     * of the 4-3-2-1 methodology — silently never happens.
     *
     * Typed here so the payload stops being invisible. The card that shows it
     * is new user-facing surface and is tracked as A-TEST-REMINDER-UI.
     */
    test_reminder?: TestReminder;
    /** A289 — official max, confidence, trend and next test per tested axis. */
    retest_status?: RetestStatus;
    /** A294 — key sessions of the week (sibling of week_plan, never persisted). */
    key_status?: KeyStatus | null;
    /** A301 — recovery guards as alerts (sibling of week_plan, never persisted). */
    guard_warnings?: GuardWarning[];
    /** A328 (b) — current week only, present only when a reduced week is suggested. */
    reduced_week?: ReducedWeekSuggestion;
    /** B422 — the week's done load, the weekly report's number (sibling, never persisted). */
    load_done?: LoadDone;
  }>(`/api/week/${weekNum}${qs ? `?${qs}` : ""}`);
};

/** B414 — the per-axis outcome of "Do the test". */
export interface RetestRequestAxis {
  action: "planned" | "requested" | "cycle_ended";
  date: string | null;
  session_id: string | null;
  next_test_reason?: string | null;
}

export interface RetestRequestResponse {
  dry_run: boolean;
  action: "requested" | "already_planned" | "cycle_ended";
  axes: Partial<Record<RetestAxis, RetestRequestAxis>>;
  go_to: string | null;
  weeks_marked_stale: string[];
  retest_status: RetestStatus | null;
}

export interface RetestExtendResponse {
  dry_run: boolean;
  weeks: number;
  until: string;
  extensions: Array<{ axis: RetestAxis; previous_until?: string | null }>;
  tests_removed: Array<{ date: string; session_id: string }>;
  kept_user_owned_tests: Array<{ date: string; session_id: string }>;
  weeks_marked_stale: string[];
  retest_status: RetestStatus | null;
}

export interface RetestUndoResponse {
  dry_run: boolean;
  removed: unknown[];
  tests_removed: Array<{ date: string; session_id: string }>;
  weeks_marked_stale: string[];
  retest_status: RetestStatus | null;
}

/**
 * B414 — «Fai il test» (POST /api/retest/request): the covered axes' test as
 * the athlete's request through the policy. A dry run says where it lands.
 */
export const requestRetest = (data: { axes?: RetestAxis[]; dry_run?: boolean } = {}) =>
  request<RetestRequestResponse>("/api/retest/request", {
    method: "POST",
    body: JSON.stringify({ ...data, source: "app", today: localToday() }),
  });

/** B414 — «Posticipa la scadenza» (POST /api/retest/extend): 2, 4 or 6 weeks, both axes. */
export const extendRetest = (data: { weeks: number; dry_run?: boolean }) =>
  request<RetestExtendResponse>("/api/retest/extend", {
    method: "POST",
    body: JSON.stringify({ ...data, source: "app", today: localToday() }),
  });

/** B414 / A320 — undo the postpone (or decline) of one axis (DELETE /api/retest/decline/{axis}). */
export const undoRetestDecline = (axis: RetestAxis, dryRun = false) =>
  request<RetestUndoResponse>(
    `/api/retest/decline/${axis}?dry_run=${dryRun ? "true" : "false"}&today=${localToday()}`,
    { method: "DELETE" },
  );

/**
 * A246 — answer the periodic retest reminder.
 *
 * The endpoint has existed since the reminder was built; nothing ever called
 * it, because no UI ever showed the reminder (A245 G-4 / F52).
 *
 * - `confirm`         → next week generation injects the test session
 * - `postpone_1_week` → ask again next week
 * - `skip_cycle`      → ask again in 6 weeks
 */
export const respondToTestReminder = (option: TestReminderOption) =>
  request<{ status: string; action: string; next_reminder_week?: number }>(
    "/api/week/test-reminder-response",
    { method: "POST", body: JSON.stringify({ option }) },
  );

// Session
export const resolveSession = (
  sessionId: string,
  context?: Record<string, unknown>,
  equipmentOverride?: string[] | null,
) =>
  request<{ resolved: ResolvedSession }>("/api/session/resolve", {
    method: "POST",
    body: JSON.stringify({
      session_id: sessionId,
      context,
      equipment_override: equipmentOverride ?? undefined,
    }),
  });

export const addExerciseToSession = (data: {
  date: string;
  session_index: number;
  exercise_id: string;
  prescription_override?: Record<string, unknown>;
  /** A325: "after_warmup" puts it right after the last warm-up exercise (default: at the end). */
  position?: "end" | "after_warmup";
  week_plan: WeekPlan;
}) =>
  // A325: client-local today → the response carries the key status of the week.
  revisionedWrite<{ week_plan: WeekPlan; key_status?: KeyStatus | null }>(
    "/api/session/add-exercise", { ...data, today: localToday() });

export const removeExerciseFromSession = (data: {
  date: string;
  session_index: number;
  exercise_index: number;
  week_plan: WeekPlan;
}) =>
  revisionedWrite<{ week_plan: WeekPlan; key_status?: KeyStatus | null }>(
    "/api/session/remove-exercise", { ...data, today: localToday() });

/**
 * B313 — "Boulder only (today)": adapt a rope session to the boulder wall, or
 * revert it with `surface: null`. The server writes the adapted session onto
 * the slot, so the card, the guided player and the feedback all read the same
 * thing (in A210 the override lived in React state and the player never saw it).
 */
export const setSessionSurface = (data: {
  date: string;
  session_index: number;
  surface: "boulder" | null;
  week_plan: WeekPlan;
}) =>
  revisionedWrite<{ week_plan: WeekPlan }>("/api/session/surface-override", data);


// Replanner
export const applyOverride = (data: {
  intent: string;
  location: string;
  reference_date: string;
  slot?: string;
  phase_id?: string;
  week_plan: WeekPlan;
  target_date?: string;
  gym_id?: string;
  session_index?: number;
  // B360 — falesia scelta per un override outdoor
  spot_id?: string;
  spot_name?: string;
  // A301 review — "Skip day": every engine session of the day.
  whole_day?: boolean;
}) =>
  // A301: the override replaces one slot and rewrites nothing around it.
  // `warnings` = its own notes + the alerts involving the overridden session;
  // `guard_warnings` = the alerts of the whole week.
  // A294 review: client-local today for the key status (the server is UTC).
  // A315: `auto_reschedules` = a key session the override took away, put back
  // elsewhere by the engine (toast + Undo).
  revisionedWrite<{ week_plan: WeekPlan; adjustments?: QuickAddAdjustment[]; warnings?: string[]; guard_warnings?: GuardWarning[]; key_status?: KeyStatus | null; auto_reschedules?: AutoReschedule[] }>(
    "/api/replanner/override",
    { ...data, today: localToday() },
  );

export type EventsResponse = {
  week_plan: WeekPlan;
  /** A294 — what the final reconcile rewrote in this call (always empty since A301). */
  adjustments?: QuickAddAdjustment[];
  /** A301 — notes of this call's events (e.g. a change of gym lost the finger session). */
  warnings?: string[];
  /** A301 — the alerts of the week after the events (never persisted). */
  guard_warnings?: GuardWarning[];
  /** A301 — dry run: the alerts the events would ADD. */
  added_guard_warnings?: GuardWarning[];
  key_status?: KeyStatus | null;
  /** A294 — dry run only. */
  dry_run?: boolean;
  key_conflicts?: KeyConflict[];
  /** A315 — key sessions the engine re-scheduled automatically after these events. */
  auto_reschedules?: AutoReschedule[];
  /** A315 — dry run: what a real call would re-schedule automatically. */
  would_auto_reschedule?: AutoReschedule[];
};

export const applyEvents = (data: {
  events: Array<Record<string, unknown>>;
  week_plan: WeekPlan;
  /** A294 — apply on a copy and return the key conflicts; nothing is written. */
  dry_run?: boolean;
  /** A294 + dry_run — a custom session that does not exist yet. */
  custom_session_payload?: Record<string, unknown>;
}): Promise<EventsResponse> => {
  const send = (d: typeof data) =>
    request<EventsResponse>("/api/replanner/events", {
      method: "POST",
      body: JSON.stringify({ ...withBaseRevision(d), today: localToday() }),
    });
  // A dry run writes nothing — the server never refuses it.
  if (data.dry_run) return send(data);
  return send(data).catch(async (e: unknown) => {
    if (!(e instanceof StalePlanError)) throw e;
    // B371: re-send by itself only what is idempotent on the fresh plan.
    if (e.currentPlan && isRetrySafeEvents(data.events, e.currentPlan, data.week_plan)) {
      try {
        const res = await send({ ...data, week_plan: e.currentPlan });
        emitStalePlan({ retried: true, weekStart: e.weekStart });
        return res;
      } catch (e2) {
        if (e2 instanceof StalePlanError) emitStalePlan({ retried: false, weekStart: e2.weekStart });
        throw e2;
      }
    }
    emitStalePlan({ retried: false, weekStart: e.weekStart });
    throw e;
  });
};

/**
 * A294 — would these events (typically one `add_custom_session`) take a key
 * session away? Dry run: nothing is written. Fail-open: a network/server error
 * returns no conflicts, so the warning can never block the user's own action.
 */
export async function checkKeyConflicts(data: {
  events: Array<Record<string, unknown>>;
  week_plan: WeekPlan;
  custom_session_payload?: Record<string, unknown>;
}): Promise<KeyConflict[]> {
  try {
    const res = await applyEvents({ ...data, dry_run: true });
    return res.key_conflicts ?? [];
  } catch {
    return [];
  }
}

// A265 — pitch ladder: generate from the athlete's own grades, then persist
// (generated or hand-edited) onto the outdoor day.
export const getPitchLadder = (params: {
  day_type: OutdoorDayType;
  discipline?: string;
  onsight_grade?: string;
  redpoint_grade?: string;
}) => {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v != null && v !== "") q.set(k, String(v));
  });
  return request<OutdoorPitchLadder>(`/api/outdoor/pitch-ladder?${q.toString()}`);
};

export const setOutdoorPlan = (data: {
  date: string;
  plan: OutdoorPitchLadder | null;
  week_plan: WeekPlan;
}) =>
  applyEvents({
    events: [{ event_type: "set_outdoor_plan", date: data.date, plan: data.plan }],
    week_plan: data.week_plan,
  });

export const getSuggestedSessions = (targetDate: string, location: string) =>
  request<{
    suggestions: Array<{
      session_id: string;
      session_name?: string;
      intensity: string;
      estimated_load_score: number;
      reason: string;
      required_equipment?: string[];
    }>;
    supplementary: Array<{
      session_id: string;
      session_name: string;
      required_equipment: string[];
      time_budget: string;
    }>;
  }>(`/api/replanner/suggest-sessions?target_date=${targetDate}&location=${location}`);

// B287 → A301: `adjustments` stays in the replanner contract but is always
// empty since A301 — after a user action nothing is downshifted or rippled;
// what the recovery guards object to comes back as `guard_warnings` (alerts).
// A legacy plan may still carry old records, so the type stays.
export type QuickAddAdjustment = {
  date: string;
  slot?: string;
  action: string; // "downgraded"
  reason: string; // "finger_spacing_downshift" | "hard_cap_downshift" | "quick_add_ripple"
  previous_session_id?: string;
  session_id?: string;
};

export const quickAddSession = (data: {
  session_id: string;
  target_date: string;
  slot?: string;
  location?: string;
  phase_id?: string;
  week_plan: WeekPlan;
  gym_id?: string;
}) =>
  // A301: every quick-add is applied as picked (the old `force` is a no-op on
  // the server). `warnings` are the alert messages that involve the added
  // session; `guard_warnings` the alerts of the whole week.
  revisionedWrite<{ week_plan: WeekPlan; warnings: string[]; adjustments: QuickAddAdjustment[]; guard_warnings?: GuardWarning[]; key_status?: KeyStatus | null }>(
    "/api/replanner/quick-add",
    { ...data, today: localToday() },
  );

// Feedback
export const postFeedback = (data: {
  log_entry: Record<string, unknown>;
  resolved_day?: Record<string, unknown>;
  status?: string;
}) =>
  request<{
    status: string;
    week_plan?: WeekPlan;
    limitation_suggestions?: LimitationSuggestion[];
    limit_summary?: LimitSummary[];
    bw_ladder_updates?: BwLadderUpdate[];
    /** B369 — after very_hard / fail: a suggestion only, the plan is unchanged. */
    adaptive_suggestion?: AdaptiveSuggestion;
    warning?: string;
    /** B425 — exercises not in the session any more: saved, no load moved. */
    stale_exercises?: StaleExercise[];
  }>("/api/feedback", {
    method: "POST",
    body: JSON.stringify(data),
  }).then((res) => {
    // A295 review: every feedback path (dialog, guided, custom player,
    // offline outbox) surfaces the limitation suggestion in one place.
    notifyLimitationSuggestions(res?.limitation_suggestions);
    // A296: what the limit log made of a limit session (target step, the
    // hard-attempts warning, a send above the boulder RP to confirm).
    notifyLimitSummary(res?.limit_summary);
    // A298: "Next time: 3x25 s" / "Promoted: …" per bodyweight ladder moved.
    notifyBwLadderUpdates(res?.bw_ladder_updates);
    // B369 / A301: "that felt very hard — consider lightening …". Nothing was
    // changed: lightening is the athlete's call (a custom session).
    notifyAdaptiveSuggestion(res?.adaptive_suggestion);
    // B425: logged exercises the session no longer has — no load moved.
    notifyStaleExercises(res?.stale_exercises);
    return res;
  });

// A332 — treadmill settings logged last time, per exercise (read-only).
export const getCardioLast = (exerciseIds: readonly string[]) =>
  request<{ last: Record<string, CardioLast> }>(
    `/api/cardio-log/last?${exerciseIds.map((id) => `exercise_id=${encodeURIComponent(id)}`).join("&")}`,
  );

// A298 — bodyweight ladders
export const resolveLadderPromotion = (
  family: string,
  data: { accept: boolean; date?: string; custom_session_id?: string },
) =>
  request<{ family: string; accepted: boolean; rows_rewritten: number }>(
    `/api/bw-progression/${encodeURIComponent(family)}/promotion`,
    { method: "POST", body: JSON.stringify(data) },
  );

// Outdoor
export const getOutdoorSpots = () =>
  request<{ spots: OutdoorSpot[] }>("/api/outdoor/spots");

export const addOutdoorSpot = (spot: {
  id?: string;
  name: string;
  discipline: string;
  typical_days?: string[];
  notes?: string;
}) =>
  request<{ status: string; spot: OutdoorSpot }>("/api/outdoor/spots", {
    method: "POST",
    body: JSON.stringify(spot),
  });

export const deleteOutdoorSpot = (spotId: string) =>
  request<{ status: string }>(`/api/outdoor/spots/${spotId}`, {
    method: "DELETE",
  });

export const postOutdoorLog = (session: Omit<OutdoorSession, "log_version">) =>
  request<{ status: string; log_path: string; plan_synced?: boolean }>("/api/outdoor/log", {
    method: "POST",
    body: JSON.stringify(session),
  });

/** `session` is the crag logged last that date; B401: `sessions` lists every
 *  crag of the day (B341), each with its load. */
export const getOutdoorLogByDate = (date: string) =>
  request<{
    session: OutdoorSession & { load_score: number };
    sessions?: Array<OutdoorSession & { load_score: number }>;
  }>(`/api/outdoor/log/${date}`);

/** B401: `original_spot_name` names the crag the edit replaces (needed to
 *  rename it); a key left out keeps the stored value, `null` clears it (A324). */
export const putOutdoorLog = (
  session: Omit<OutdoorSession, "log_version"> & { original_spot_name?: string },
) =>
  request<{ status: string; load_score: number; plan_synced?: boolean }>("/api/outdoor/log", {
    method: "PUT",
    body: JSON.stringify(session),
  });

/** B401: with `spotName` only that crag of the day is deleted. Without it a
 *  multi-crag day is a 409 (the server never wipes the other crags). */
export const deleteOutdoorLog = (date: string, spotName?: string) =>
  request<{ status: string; date: string }>(
    `/api/outdoor/log/${date}${spotName ? `?spot_name=${encodeURIComponent(spotName)}` : ""}`,
    { method: "DELETE" },
  );

export const getOutdoorSessions = (since?: string) =>
  request<{ sessions: OutdoorSession[]; count: number }>(
    `/api/outdoor/sessions${since ? `?since=${since}` : ""}`
  );

export const getOutdoorStats = (since?: string) =>
  request<OutdoorStats>(
    `/api/outdoor/stats${since ? `?since=${since}` : ""}`
  );

// A321 — the athlete's quaderno (route report). Each call signs a fresh link.
export const getQuaderno = () => request<QuadernoInfo>("/api/quaderno");

/** The iframe URL of a quaderno page, opened on `date`, in the app's dark theme. */
export const quadernoPageUrl = (pagePath: string, date: string) =>
  `${API_BASE}${pagePath}?theme=dark#${date}`;

export const convertOutdoorSlot = (data: {
  date: string;
  new_location: string;
  gym_id?: string;
}) =>
  request<{ status: string; suggestions: Array<Record<string, unknown>> }>("/api/outdoor/convert-slot", {
    method: "POST",
    body: JSON.stringify(data),
  });

// Outdoor day (A226) — resolver + active session lifecycle
export const getOutdoorStrategy = (params: {
  day_type: string;
  discipline?: string;
  wall_angle?: string;
  route_length?: string;
  hold_style?: string;
  target_grade_relative?: string;
  condition_band?: string;
  macrocycle_phase?: string;
  use_current_phase?: boolean;
  lat?: number;
  lon?: number;
  date?: string;
}) => {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  });
  return request<OutdoorStrategyResponse>(`/api/outdoor/strategy?${q.toString()}`);
};

export const startOutdoorSession = (data: {
  date: string;
  spot_id?: string;
  spot_name?: string;
  discipline?: string;
  day_type?: string;
}) =>
  request<OutdoorSessionStartResponse>("/api/outdoor/session/start", {
    method: "POST",
    body: JSON.stringify(data),
  });

export const finishOutdoorSession = (
  sessionId: string,
  data: Partial<OutdoorSession> & { spot_name: string; discipline: string; duration_minutes?: number },
) =>
  request<OutdoorSessionFinishResponse>(`/api/outdoor/session/${sessionId}/finish`, {
    method: "POST",
    body: JSON.stringify(data),
  });

export const cancelOutdoorSession = (sessionId: string) =>
  request<{ status: string }>(`/api/outdoor/session/${sessionId}`, {
    method: "DELETE",
  });

export const getActiveOutdoorSession = (date?: string) =>
  request<{ session: Record<string, unknown> }>(
    `/api/outdoor/session/active${date ? `?date=${date}` : ""}`,
  );

export const logOutdoorClimb = (
  sessionId: string,
  climb: { name: string; grade: string; attempts: OutdoorAttempt[]; style?: string; discipline?: string; at_min?: number },
) =>
  request<{ routes: Array<Record<string, unknown>>; count: number }>(
    `/api/outdoor/session/${sessionId}/log-climb`,
    { method: "POST", body: JSON.stringify(climb) },
  );

export const deleteOutdoorClimb = (sessionId: string, index: number) =>
  request<{ routes: Array<Record<string, unknown>>; count: number }>(
    `/api/outdoor/session/${sessionId}/climb/${index}`,
    { method: "DELETE" },
  );

export const replaceOutdoorRoutes = (sessionId: string, routes: Array<Record<string, unknown>>) =>
  request<{ routes: Array<Record<string, unknown>>; count: number }>(
    `/api/outdoor/session/${sessionId}/routes`,
    { method: "PUT", body: JSON.stringify({ routes }) },
  );

// User backup
export async function exportUserState(): Promise<void> {
  const authHeaders = await _getAuthHeaders();
  const res = await fetch(`${API_BASE}/api/user/export`, { headers: authHeaders });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const match = cd.match(/filename="?([^"]+)"?/);
  const filename = match?.[1] || "climb-agent-backup.json";
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const importUserState = (state: Record<string, unknown>) =>
  request<{ status: string }>("/api/user/import", {
    method: "POST",
    body: JSON.stringify(state),
  });

// Account recovery is Clerk email sign-in. The recovery-code client functions
// went first; B320 removed what was left of the feature — the welcome-page
// link, the /onboarding/recover page and the two backend endpoints.

// Weekly Override (B42)
export const getWeeklyOverride = (weekStart: string) =>
  request<import("./types").WeeklyOverrideResponse>(`/api/weekly-override/${weekStart}`);

export const putWeeklyOverride = (weekStart: string, days: Record<string, {
  available: boolean;
  slots?: Record<string, { available: boolean; location: string; gym_id?: string | null }>;
}>) =>
  request<{ status: string; week_start: string; days: import("./types").DayOverviewEntry[] }>(`/api/weekly-override/${weekStart}`, {
    method: "PUT",
    body: JSON.stringify({ days }),
  });

export const deleteWeeklyOverride = (weekStart: string) =>
  request<{ status: string; week_start: string }>(`/api/weekly-override/${weekStart}`, {
    method: "DELETE",
  });

// Free Session (A136)
export const getFreeSessionSurfaces = () =>
  request<{
    surfaces: Array<{ id: string; name: string }>;
    gyms: Array<{ gym_id: string; name: string }>;
  }>("/api/free-session/surfaces");

export const getFreeSessionPresets = (surface: string) =>
  request<{
    presets: Array<{
      id: string;
      name: string;
      description: string;
      icon: string;
      target_grade: string | null;
      rest_seconds: number;
      target_climbs: string;
      duration: string;
      phase_compatibility: string;
      phase_tip: string;
    }>;
    free_mode_tip: string;
    phase_id: string;
  }>(`/api/free-session/presets?surface=${surface}`);

export const startFreeSession = (data: {
  date: string;
  surface: string;
  gym_id?: string;
  gym_name?: string;
  session_mode: string;
  preset_id?: string;
  context: string;
}) =>
  request<{
    session_id: string;
    phase_at_time: string;
    tip: string | null;
    target_grade: string | null;
    rest_seconds: number | null;
  }>("/api/free-session/start", {
    method: "POST",
    body: JSON.stringify(data),
  });

export const logFreeClimb = (sessionId: string, data: {
  grade: string;
  status: string;
  attempts: number;
  style?: string;
  topped?: boolean;
  notes?: string;
}) =>
  request<{ index: number; logged_at: string }>(
    `/api/free-session/${sessionId}/log-climb`,
    { method: "POST", body: JSON.stringify(data) }
  );

export const deleteFreeClimb = (sessionId: string, climbIndex: number) =>
  request<{ status: string; climbs_remaining: number }>(
    `/api/free-session/${sessionId}/climb/${climbIndex}`,
    { method: "DELETE" }
  );

export const finishFreeSession = (sessionId: string, data: {
  overall_feel?: string;
  notes?: string;
  circuit?: {
    work_seconds: number;
    rest_seconds: number;
    target_exercises: number;
    completed_exercises: number;
    exercises_performed: string[];
  };
  mobility?: {
    completed_entries: Array<{ id: string; name: string; hold_seconds?: number }>;
    completed_count: number;
  };
  /** A296: "it was a limit session" (boulder surfaces). */
  is_limit_session?: boolean;
}) =>
  request<{
    summary: {
      total_climbs: number;
      flashed: number;
      sent: number;
      attempted: number;
      max_grade_sent: string | null;
      max_grade_attempted: string | null;
      send_rate: number;
    };
    duration_minutes: number | null;
    load_score: number | null;
    /** A296: limit-session decision (boulder surfaces only). */
    limit_session?: {
      counted: boolean;
      reason: string;
      target_grade: string | null;
      qualifying: number;
      toggled: boolean;
    };
  }>(`/api/free-session/${sessionId}/finish`, {
    method: "POST",
    body: JSON.stringify(data),
  });

export const deleteFreeSession = (sessionId: string) =>
  request<{ status: string }>(`/api/free-session/${sessionId}`, {
    method: "DELETE",
  });

export const getFreeSessionHistory = (date: string) =>
  request<{ sessions: Array<Record<string, unknown>> }>(
    `/api/free-session/history?date=${date}`
  );

// Mobility & Stretching pool (A230)
export type MobilityEntry = {
  id: string;
  name: string;
  body_region: string;
  type: string;
  mode: "timed_hold" | "untimed_release";
  unilateral: boolean;
  hold_seconds_editable: boolean;
  pnf_capable: boolean;
  pre_performance_blocked: boolean;
  ux_flow: boolean;
  kb_validated: boolean;
  equipment_required: string[];
  priority: "high" | "medium" | "low";
  fatigue_cost: number;
  stress_tags: Record<string, string>;
  recency_group: string;
  image: string | null;
  prescription_defaults: {
    sets: number;
    reps: number | null;
    work_seconds: number | null;
    rest_between_reps_seconds: number | null;
    rest_between_sets_seconds: number | null;
    notes: string;
  };
  description: string;
  warning?: string; // GATE-2 soft warning, set server-side
};

export type MobilityRegion = {
  id: string;
  label: string;
  count: number;
  entries: MobilityEntry[];
};

export const getMobilityPool = (date?: string) =>
  request<{ regions: MobilityRegion[]; gate2_active: boolean }>(
    `/api/mobility/pool${date ? `?date=${date}` : ""}`
  );

// A231: guided flow — the system picks the stretches
export type MobilityFlowStep = {
  entry_id: string;
  name: string;
  body_region: string;
  side: "left" | "right" | null;
  set: number;
  set_count: number;
  seconds: number;
  kind: "hold" | "release" | "flow";
  cue: string;
  description: string;
  /** C281: illustration path from the mobility catalog (absent on an older backend). */
  image?: string | null;
};

export type MobilityFlowPlan = {
  steps: MobilityFlowStep[];
  entry_count: number;
  entry_ids: string[];
  total_seconds: number;
  rest_seconds: number;
  pace: string;
  gate2_active: boolean;
  excluded_pre_performance: string[];
};

export const getMobilityFlow = (params: {
  regions: string[];
  minutes: number;
  pace: string;
  rest: number;
  date?: string;
}) => {
  const q = new URLSearchParams({
    regions: params.regions.join(","),
    minutes: String(params.minutes),
    pace: params.pace,
    rest: String(params.rest),
  });
  if (params.date) q.set("date", params.date);
  return request<MobilityFlowPlan>(`/api/mobility/generate?${q.toString()}`);
};

// Reports
export const getWeeklyReport = (weekStart: string) =>
  request<WeeklyReport>(`/api/reports/weekly?week_start=${weekStart}`);

export const getMonthlyReport = (month: string) =>
  request<MonthlyReport>(`/api/reports/monthly?month=${month}`);

// Quotes
// B396 review — `date` is the client-local day: the server's own today is UTC,
// so between local midnight and UTC midnight it would hand out yesterday's
// quote under today's cache key (the backend accepts `date` since B384).
export const getDailyQuote = (context?: string, date?: string) => {
  const params = new URLSearchParams();
  if (context) params.set("context", context);
  if (date) params.set("date", date);
  const qs = params.toString();
  return request<Quote>(`/api/quotes/daily${qs ? `?${qs}` : ""}`);
};

// Monthly heatmap (A236)
export const getMonthlyHeatmap = (month: string) =>
  request<MonthlyHeatmapData>(`/api/reports/heatmap?month=${month}`);

// Milestones (A239)
export const getMilestones = () =>
  request<MilestonesResponse>("/api/milestones");

export const markMilestoneSeen = (milestoneId: string) =>
  request<{ ok: boolean }>(`/api/milestones/${encodeURIComponent(milestoneId)}/seen`, {
    method: "POST",
  });

// Daily tips (A234)
export const getDailyTip = (date?: string) =>
  request<DailyTipResponse>(`/api/tips/daily${date ? `?date=${date}` : ""}`);

export const dismissDailyTip = (tipId: string, date?: string) =>
  request<{ ok: boolean }>(
    `/api/tips/${tipId}/dismiss${date ? `?date=${date}` : ""}`,
    { method: "POST" },
  );

// Subscription
export type SubscriptionStatus = {
  status: string;
  is_active: boolean;
  trial_days_remaining: number | null;
  can_interact: boolean;
  has_payment_method?: boolean; // A232: card on file (synced by Stripe webhooks)
  // A285: is the paywall switched on at all? When billing is paused the server
  // reports everyone as `active`, which is indistinguishable from a real
  // subscriber on the fields above — this is how the UI tells them apart.
  // Optional: an older backend simply omits it, and undefined reads as enforced.
  enforced?: boolean;
};

export const getSubscriptionStatus = () =>
  request<SubscriptionStatus>("/api/subscription/status");

export type CheckoutResponse = {
  checkout_url?: string;
  already_active?: boolean;
  status?: string;
  redirect_url?: string;
};

export const createCheckoutSession = (email?: string, priceId?: string) =>
  request<CheckoutResponse>("/api/subscription/checkout", {
    method: "POST",
    body: JSON.stringify({ email: email ?? null, price_id: priceId ?? null }),
  });

export const createBillingPortal = () =>
  request<{ portal_url: string }>("/api/subscription/portal", {
    method: "POST",
  });

// Custom Sessions (A206)
export const getCustomSessions = () =>
  request<{ sessions: CustomSessionSummary[]; count: number }>("/api/custom-session/list");

// B364: with `date`, anchored exercises (weighted pull-up / chin-up, max hangs)
// come back with the engine's load for that day in `load_kg` — what the player
// prefills. Without it, the stored values (what the builder edits).
export const getCustomSession = (id: string, date?: string) =>
  request<CustomSession>(
    `/api/custom-session/${id}${date ? `?date=${encodeURIComponent(date)}` : ""}`,
  );

export const createCustomSession = (data: {
  name: string;
  tags: string[];
  exercises: CustomSessionExercise[];
}) =>
  request<CustomSession>("/api/custom-session", {
    method: "POST",
    body: JSON.stringify(data),
  });

export const updateCustomSession = (id: string, data: {
  name: string;
  tags: string[];
  exercises: CustomSessionExercise[];
}) =>
  request<CustomSession>(`/api/custom-session/${id}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });

export const deleteCustomSession = (id: string) =>
  request<{ deleted: string }>(`/api/custom-session/${id}`, {
    method: "DELETE",
  });

export const getBuilderExercises = (params?: { q?: string; domain?: string }) => {
  const sp = new URLSearchParams();
  if (params?.q) sp.set("q", params.q);
  if (params?.domain) sp.set("domain", params.domain);
  const qs = sp.toString();
  return request<{ exercises: BuilderExercise[]; count: number }>(
    `/api/custom-session/exercises${qs ? `?${qs}` : ""}`
  );
};

export const getBuilderBlocks = () =>
  request<{ warmup: WarmupCooldownBlock[]; cooldown: WarmupCooldownBlock[] }>(
    "/api/custom-session/blocks"
  );

// Body Part Picker (A213)
export interface BodyPartOption {
  id: string;
  label: string;
  description: string;
  icon: string;
  enabled: boolean;
  exercise_count: number;
  stub_duration_min: number;
}

export interface BodyPartEquipmentOption {
  mode: "bodyweight" | "home" | "gym" | "all";
  label: string;
  gym_id?: string;
}

export interface BodyPartPickerOptions {
  body_parts: BodyPartOption[];
  equipment_options: BodyPartEquipmentOption[];
}

export interface BodyPartSession {
  session_mode: "custom_build";
  build_kind: "body_parts";
  is_custom: true;
  name: string;
  body_parts_selected: string[];
  equipment_mode: string;
  gym_id?: string | null;
  include_cooldown: boolean;
  exercises: Array<{
    exercise_id: string;
    body_part: string;
    prescription: Record<string, unknown>;
    load_source?: string;
    suggested_external_load_kg?: number;
    /** B380: what the kg counts (missing = total). */
    load_unit?: LoadUnit;
  }>;
  estimated_duration_minutes: number;
  estimated_load_score: number;
  intensity: string;
  tags: Record<string, boolean>;
  session_id?: string;
}

export const getBodyPartPickerOptions = (equipmentMode?: string, gymId?: string) => {
  const sp = new URLSearchParams();
  if (equipmentMode) sp.set("equipment_mode", equipmentMode);
  if (gymId) sp.set("gym_id", gymId);
  const qs = sp.toString();
  return request<BodyPartPickerOptions>(
    `/api/body-part-picker/options${qs ? `?${qs}` : ""}`
  );
};

export const previewBodyPartSession = (data: {
  body_parts: string[];
  equipment_mode: string;
  gym_id?: string | null;
  include_cooldown?: boolean;
  seed?: number;
  target_date?: string;
}) =>
  request<BodyPartSession>("/api/body-part-picker/preview", {
    method: "POST",
    body: JSON.stringify(data),
  });

export const startBodyPartSession = (data: {
  body_parts: string[];
  equipment_mode: string;
  gym_id?: string | null;
  include_cooldown?: boolean;
  seed?: number;
  target_date: string;
  slot?: string;
  location?: string;
}) =>
  // A301: client-local today for the guard alerts; they come back next to the plan.
  request<{ session: BodyPartSession; week_plan: WeekPlan; guard_warnings?: GuardWarning[] }>(
    "/api/body-part-picker/start",
    { method: "POST", body: JSON.stringify({ ...data, today: localToday() }) }
  );

export const getBodyPartEstimate = (bodyParts: string[], includeCooldown = true) => {
  const sp = new URLSearchParams();
  sp.set("body_parts", bodyParts.join(","));
  sp.set("include_cooldown", String(includeCooldown));
  return request<{ estimated_duration_min: number }>(
    `/api/body-part-picker/estimate?${sp.toString()}`
  );
};

// A224 — Weather (live conditions + forecast-by-date)
export const getWeather = (lat: number, lon: number, date?: string) => {
  const sp = new URLSearchParams();
  sp.set("lat", String(lat));
  sp.set("lon", String(lon));
  if (date) sp.set("date", date);
  return request<Weather>(`/api/weather?${sp.toString()}`);
};

// A-COACH-V1a — LLM Coach (conversational layer, suggest-only)
export interface CoachMessage {
  id?: string;
  role: "user" | "assistant";
  content: string;
  created_at?: string;
  // B306 — persisted adhoc-session payload as returned by /coach/history
  // (null/absent on plain turns); hydrated into `adhocSession` on load.
  adhoc_session?: AdhocSessionPreview | null;
  // A243 — structured adhoc-session card payload (client render key).
  adhocSession?: AdhocSessionPreview;
}

// A243 — deterministic adhoc session preview from POST /api/coach/adhoc-session.
export interface AdhocSessionExercisePreview {
  exercise_id: string;
  name: string;
  sets: number;
  reps: number | null;
  work_seconds: number | null;
  rest_between_sets_seconds: number | null;
  rest_between_reps_seconds: number | null;
  load_kg: number;
  /** B380: what load_kg counts (per dumbbell / implement / total; missing = total). */
  load_unit?: LoadUnit;
  notes: string;
  /**
   * A296/A299: limit-family rows — the limit target of `resolved_for_date`,
   * computed by the same read the player uses. Never stored: the saved row
   * drops it and the player recomputes it for the day it is played.
   */
  target_grade?: string;
  target_grade_low?: string;
  surface_selected?: string;
}

export interface AdhocSessionPreview {
  adhoc: true;
  name: string;
  tags: string[];
  exercises: AdhocSessionExercisePreview[];
  estimated_load_score: number;
  estimated_duration_minutes: number;
  explanation: string;
  effort_band: string | null;
  phase: string | null;
  /** A299 — the day the preview's read-time values (loads, limit targets) were computed for. */
  resolved_for_date?: string;
  /** A294 — why finger-hard / heavy-pull lines were left out (near a key session or a test). */
  key_warnings?: Array<{ code: string; message: string; date?: string }>;
  intent: {
    equipment_set: string;
    focus: string;
    secondary_focus?: string | null;
    gym_name?: string | null;
    minutes: number;
    energy: string;
  };
}

export const coachAdhocSession = (message: string) =>
  request<{ adhoc: boolean; session?: AdhocSessionPreview; summary?: string }>(
    "/api/coach/adhoc-session",
    // A294: target_date = client-local today (the key-session guard of the pool).
    { method: "POST", body: JSON.stringify({ message, target_date: localToday() }) },
  );

export const coachChat = (
  message: string,
  coords?: { lat: number; lon: number } | null
) =>
  request<{ reply: string }>("/api/coach/chat", {
    method: "POST",
    body: JSON.stringify({ message, ...(coords ?? {}) }),
  });

// A-COACH-V1b — deterministic context-aware question chips
export const getCoachSuggestions = () =>
  request<{ suggestions: string[] }>("/api/coach/suggestions");

export const getCoachHistory = (limit = 50, before?: string) => {
  const sp = new URLSearchParams();
  sp.set("limit", String(limit));
  if (before) sp.set("before", before);
  return request<{ messages: CoachMessage[]; has_more: boolean }>(
    `/api/coach/history?${sp.toString()}`
  );
};

// A262 — public 5-axis assessment. The only endpoint here that works signed
// out: `_getAuthHeaders()` returns {} without a Clerk session, so the same
// `request` helper is fine.
export interface PublicAssessmentInput {
  discipline: "lead" | "boulder";
  current_grade: string;
  target_grade: string;
  max_rp: string;
  max_os: string;
  climbing_years: number;
  primary_weakness?: string | null;
  // A263 — optional numbers that turn finger/pulling from inferred into
  // measured. Added weight, the way climbers record it (negative = assisted);
  // the backend adds bodyweight to get the totals the engine wants.
  bodyweight_kg?: number | null;
  max_hang_added_kg?: number | null;
  weighted_pullup_added_kg?: number | null;
}

export interface PublicAssessmentResult {
  profile: AssessmentProfile;
  weakest_axis: keyof AssessmentProfile;
  weakest_axis_label: string;
  target_grade_lead: string;
  /** Axes backed by a number the user supplied (A263). Everything else is
   *  derived from declared grades and self-report. */
  measured_axes: (keyof AssessmentProfile)[];
  /** True when nothing was measured at all. */
  estimated: boolean;
}

export const computePublicAssessment = (input: PublicAssessmentInput) =>
  request<PublicAssessmentResult>("/api/public/assessment", {
    method: "POST",
    body: JSON.stringify(input),
  });

/**
 * A187 — Centralised React Query keys.
 *
 * Single source of truth for all cache keys. Hooks and mutations import
 * from here so invalidation always uses the same key shape. Prefix-based
 * invalidation (e.g. queryClient.invalidateQueries({ queryKey: ['week'] }))
 * relies on these arrays starting with a stable string.
 *
 * See docs/audit/D176_invalidation_map.md for the full mapping.
 */

export const queryKeys = {
  // State
  state: ["state"] as const,
  stateStatus: ["state", "status"] as const,

  // Week plan (parameterised by week number, 0 = current)
  week: (weekNum: number) => ["week", weekNum] as const,
  weekAll: ["week"] as const, // prefix for invalidating every week

  // Catalog (immutable)
  catalogSessions: ["catalog", "sessions"] as const,

  // A245 G-3 (F36): the resolved session was keyed with a literal array in the
  // page and cached for 5 minutes as "deterministic per session_id". It is not:
  // resolution reads the working_loads that progression rewrites on feedback,
  // so a stale entry shows PRE-progression loads on the training screen.
  sessionResolve: (sessionId: string) => ["session", "resolve", sessionId] as const,
  sessionResolveAll: ["session", "resolve"] as const,
  catalogExercises: ["catalog", "exercises"] as const,

  // Outdoor
  outdoorSpots: ["outdoor", "spots"] as const,
  outdoorSessions: (since?: string) => ["outdoor", "sessions", since ?? null] as const,
  outdoorSessionsAll: ["outdoor", "sessions"] as const,
  outdoorLog: (date: string) => ["outdoor", "log", date] as const,
  outdoorStats: (since?: string) => ["outdoor", "stats", since ?? null] as const,
  outdoorStatsAll: ["outdoor", "stats"] as const,
  outdoorAll: ["outdoor"] as const, // prefix

  // Free session
  freeSessionSurfaces: ["free-session", "surfaces"] as const,
  freeSessionPresets: (surface: string) => ["free-session", "presets", surface] as const,
  freeSessionHistory: (date: string) => ["free-session", "history", date] as const,
  freeSessionHistoryAll: ["free-session", "history"] as const,

  // Replanner
  replannerSuggest: (date: string, location: string) =>
    ["replanner", "suggest", date, location] as const,

  // Reports
  reportsWeekly: (weekStart: string) => ["reports", "weekly", weekStart] as const,
  reportsHeatmap: (month: string) => ["reports", "heatmap", month] as const,

  // A292 — onsight evidence card (Settings)
  gradeEvidence: ["assessment", "grade-evidence"] as const,

  // Milestones (A239)
  milestones: ["milestones"] as const,

  // A332: last logged treadmill settings, per set of exercise ids (sorted).
  cardioLast: (exerciseIds: readonly string[]) => ["cardio-log", "last", ...exerciseIds] as const,
  cardioLastAll: ["cardio-log", "last"] as const,

  // Quotes
  // B396 review — the daily quote is persisted (query-persist) with a 24 h
  // staleTime: keyed without the day, reopening the app the next morning
  // showed yesterday's quote. The client-local day is part of the key now
  // (the request itself is unchanged).
  quotesDaily: (context: string, localDate: string) => ["quotes", "daily", context, localDate] as const,

  // Daily tips (A234)
  tipsDaily: (date: string) => ["tips", "daily", date] as const,

  // Onboarding defaults (static)
  onboardingDefaults: ["onboarding", "defaults"] as const,

  // Subscription
  subscriptionStatus: ["subscription", "status"] as const,

  // Weekly override
  weeklyOverride: (weekStart: string) => ["weekly-override", weekStart] as const,

  // Custom sessions (A206)
  customSessions: ["custom-session", "list"] as const,
  // B364: the play view asks for the loads of a given day (?date=); the key
  // keeps the date so two days never share a cache entry. Prefix-compatible
  // with invalidations on ["custom-session", "detail", id].
  customSession: (id: string, date?: string) =>
    (date ? ["custom-session", "detail", id, date] : ["custom-session", "detail", id]) as readonly string[],
  customSessionAll: ["custom-session"] as const, // prefix
  builderExercises: (q: string, domain: string) => ["custom-session", "exercises", q, domain] as const,
  builderBlocks: ["custom-session", "blocks"] as const,
  // A321 — not in PERSISTED_QUERY_PREFIXES on purpose: it carries a signed link.
  quaderno: ["quaderno"] as const,
} as const;

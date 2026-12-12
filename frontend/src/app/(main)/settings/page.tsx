"use client";

import { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { TopBar } from "@/components/layout/top-bar";
import { ChunkErrorBoundary } from "@/components/chunk-error-boundary";
import { LazyWhenOpen } from "@/components/lazy-when-open";
import { useOnline } from "@/lib/hooks/use-auth-wait";
import { planEndLabel } from "@/lib/plan-end";
import { useUserState } from "@/lib/hooks/use-state";
import { hrMaxFromState } from "@/lib/hr-zones";
import { scheduleIdle, useWeekPlan } from "@/lib/hooks/queries/use-week-plan";
import { computeAssessment, generateMacrocycle, deleteState, putState, getWeek, exportUserState, importUserState, createBillingPortal } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { invalidateAll } from "@/lib/invalidation";
import { useOutdoorSpots } from "@/lib/hooks/queries/use-outdoor";
import { useAddOutdoorSpot, useDeleteOutdoorSpot } from "@/lib/hooks/mutations/use-outdoor-mutations";
import { useSubscription } from "@/lib/hooks/use-subscription";
import { UserButton, useAuth } from "@clerk/nextjs";
import type { RegenerateStartOption } from "@/components/training/regenerate-plan-sheet";
import type { FocusFamily, OutdoorSpot, SlotRole, UserState } from "@/lib/types";
import type { EditorPlanningPrefs } from "@/components/settings/availability-editor";
import { describeKeptSessions, keptUserSessions } from "@/lib/week-alerts";
import { slotStructureLabel } from "@/lib/slot-structure";
import { localToday } from "@/lib/key-sessions";
import { toast } from "sonner";
import { LimitationsEditor, LimitationsSummary } from "@/components/settings/limitations-editor";
import { OnsightEvidenceCard } from "@/components/settings/onsight-evidence-card";
import { useCanStartNewCycle } from "@/lib/hooks/use-can-start-new-cycle";
import { usePlanPause, formatPauseDate } from "@/lib/hooks/use-plan-pause";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Switch } from "@/components/ui/switch";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { isVoiceCuesEnabled, setVoiceCuesEnabled } from "@/lib/voice-cues";
import { disciplineLabel, humanizeEnum, slotLabel } from "@/lib/enum-labels";

/**
 * B398 (O8) — the editors and dialogs only show after a tap (Edit, a regen, a
 * new cycle): they no longer ride in the page's first load. The inline editors
 * replace a card, so while their chunk loads a card-sized placeholder holds the
 * spot; the dialogs are closed until opened, so they need none.
 * (LimitationsEditor stays static: its module also holds LimitationsSummary,
 * which renders on every visit, so splitting it would save nothing.)
 */
function EditorPlaceholder() {
  return (
    <div className="h-48 animate-pulse rounded-xl border border-border bg-muted/20" aria-hidden="true" />
  );
}
/**
 * B398 (O8) review — an editor whose chunk cannot be fetched (offline and
 * never cached, or gone after a deploy) used to take the whole page down at
 * the tap on Edit. The chunks are now preloaded on idle while online (the
 * service worker keeps them, B386), and each editor sits in a
 * ChunkErrorBoundary that closes it and says why under its card.
 */
function preloadInlineEditors() {
  void import("@/components/settings/availability-editor").catch(() => undefined);
  void import("@/components/settings/equipment-editor").catch(() => undefined);
  // Review round 3 — the dialogs now mount on their first open (LazyWhenOpen):
  // warm their chunks too, so the service worker has them before they are
  // needed (and the regen sheet is not fetched only after a goal PUT).
  void import("@/components/settings/goal-editor").catch(() => undefined);
  void import("@/components/settings/profile-assessment-editor").catch(() => undefined);
  void import("@/components/training/regenerate-plan-sheet").catch(() => undefined);
  void import("@/components/settings/start-new-macrocycle-dialog").catch(() => undefined);
}
/**
 * Review round 2 — the failure lasts for the life of the page (React.lazy and
 * the bundler runtime keep the rejected chunk), even back online, and an
 * installed iOS PWA has no reload button: the note carries one.
 */
function EditorUnavailableNote() {
  // Review round 3 — offline a reload cannot fetch the chunk: no button then
  // (like the shared toast); it appears as soon as the connection is back.
  const online = useOnline();
  return (
    <div role="alert" className="mt-2 flex items-center justify-between gap-2 px-1 text-xs text-destructive">
      <span>
        {online
          ? "The editor couldn\u2019t load. Reload the app to use it."
          : "The editor needs a connection. Reload the app once you\u2019re back online."}
      </span>
      {online && (
        <Button size="sm" variant="outline" className="min-h-[36px]" onClick={() => window.location.reload()}>
          Reload
        </Button>
      )}
    </div>
  );
}
const AvailabilityEditor = dynamic(
  () => import("@/components/settings/availability-editor").then((m) => m.AvailabilityEditor),
  { ssr: false, loading: () => <EditorPlaceholder /> },
);
const EquipmentEditor = dynamic(
  () => import("@/components/settings/equipment-editor").then((m) => m.EquipmentEditor),
  { ssr: false, loading: () => <EditorPlaceholder /> },
);
const GoalEditor = dynamic(() => import("@/components/settings/goal-editor").then((m) => m.GoalEditor), { ssr: false });
const ProfileAssessmentEditor = dynamic(
  () => import("@/components/settings/profile-assessment-editor").then((m) => m.ProfileAssessmentEditor),
  { ssr: false },
);
// B398 (O8/O10): the regen sheet too — it is the module that kept vaul (the
// drawer library) in this page's first load. Its helper is imported where used.
const RegeneratePlanSheet = dynamic(
  () => import("@/components/training/regenerate-plan-sheet").then((m) => m.RegeneratePlanSheet),
  { ssr: false },
);
const StartNewMacrocycleDialog = dynamic(
  () => import("@/components/settings/start-new-macrocycle-dialog").then((m) => m.StartNewMacrocycleDialog),
  { ssr: false },
);

const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

/** A286 — indice delle sezioni di /settings, nell'ordine in cui compaiono. */
const SETTINGS_SECTIONS: { id: string; label: string }[] = [
  { id: "sec-profile", label: "Profile" },
  { id: "sec-goal", label: "Goal" },
  { id: "sec-equipment", label: "Equipment" },
  { id: "sec-availability", label: "Availability" },
  { id: "sec-outdoor", label: "Outdoor" },
  { id: "sec-subscription", label: "Subscription" },
  { id: "sec-preferences", label: "Preferences" },
  { id: "sec-data", label: "Backup" },
  { id: "sec-cycle", label: "Next cycle" },
  { id: "sec-danger", label: "Danger zone" },
];

export default function SettingsPage() {
  const { isLoaded: authReady } = useAuth();
  // B151: delay fetch until Clerk auth is ready — prevents empty-template flash
  const { state, loading, error, refresh } = useUserState(authReady);
  const qc = useQueryClient();
  const router = useRouter();
  // A187: any settings mutation that triggers backend plan regen must
  // invalidate the React Query week cache so /today and /week show fresh data.
  const invalidateWeek = useCallback(() => {
    qc.invalidateQueries({ queryKey: queryKeys.weekAll });
  }, [qc]);
  /**
   * B398 (O4) — PUT /api/state answers with the merged state, in the same lean
   * shape as GET (B387: `return _lean(state)`). Writing it into the cache
   * replaces the `refresh()` that followed every save: one request and one
   * round trip less. The `['state','status']` entry (is the macrocycle stale?)
   * rode on refresh()'s prefix invalidation, so it is marked stale here.
   */
  const applyStateResponse = useCallback(
    (next: UserState) => {
      // B398 (O4) review — a GET /api/state already in flight (a refetch on
      // focus, the refresh() of another action) would land after this write
      // and put the pre-save state back: the toggle just saved flipped back.
      // Cancelling it first (reverted synchronously) keeps the PUT response.
      void qc.cancelQueries({ queryKey: queryKeys.state, exact: true });
      qc.setQueryData(queryKeys.state, next);
      qc.invalidateQueries({ queryKey: queryKeys.stateStatus });
    },
    [qc],
  );
  const {
    status: subStatus,
    isActive: subActive,
    trialDaysRemaining,
    enforced: subEnforced,
  } = useSubscription();
  const [portalLoading, setPortalLoading] = useState(false);

  const [regeneratingMacro, setRegeneratingMacro] = useState(false);
  const [restartMacroDialogOpen, setRestartMacroDialogOpen] = useState(false);
  const [restartMacroConfirmOpen, setRestartMacroConfirmOpen] = useState(false);
  const [restartingMacro, setRestartingMacro] = useState(false);
  const [regenSheetOpen, setRegenSheetOpen] = useState(false);
  const [pendingRegenAction, setPendingRegenAction] = useState<
    "equipment" | "goal" | "restart" | null
  >(null);
  // B355 — `pendingGoal` è scritto (handleGoalConfirm) e ripulito (regen) ma mai
  // letto: la rigenerazione rilegge l'obiettivo già persistito da `state?.goal`.
  // Non lo cancello perché è il residuo dichiarato del "defer regen to the sheet":
  // toglierlo è una decisione di prodotto, non di lint.
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const [pendingGoal, setPendingGoal] = useState<Record<string, unknown> | null>(null);
  const [resetDialogOpen, setResetDialogOpen] = useState(false);
  const [resetConfirmOpen, setResetConfirmOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [editingAvailability, setEditingAvailability] = useState(false);
  // B369 / A300 — the current week, read only while editing availability, to
  // say before saving which of the user's own sessions the regeneration keeps.
  const currentWeek = useWeekPlan(0, editingAvailability && authReady);
  const [editingEquipment, setEditingEquipment] = useState(false);
  // B398 (O8) review — which inline editor failed to load (its chunk).
  const [editorUnavailable, setEditorUnavailable] = useState<"equipment" | "availability" | null>(null);
  const [editingLimitations, setEditingLimitations] = useState(false);
  const [equipmentSavedOpen, setEquipmentSavedOpen] = useState(false);
  const [goalEditorOpen, setGoalEditorOpen] = useState(false);
  const [savingGoal, setSavingGoal] = useState(false);
  const [profileEditorOpen, setProfileEditorOpen] = useState(false);
  const [savingProfile, setSavingProfile] = useState(false);
  // B398 (O11): spots from the React Query cache (was a GET on every visit).
  const outdoorSpotsQuery = useOutdoorSpots(authReady);
  const outdoorSpots: OutdoorSpot[] = outdoorSpotsQuery.data?.spots ?? [];
  const addSpotMutation = useAddOutdoorSpot();
  const deleteSpotMutation = useDeleteOutdoorSpot();
  const [addingSpot, setAddingSpot] = useState(false);
  const [newSpotName, setNewSpotName] = useState("");
  const [newSpotDiscipline, setNewSpotDiscipline] = useState<"lead" | "boulder" | "both">("boulder");
  const [voiceCuesOn, setVoiceCuesOn] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [backupMsg, setBackupMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [newCycleDialogOpen, setNewCycleDialogOpen] = useState(false);
  const cycleStatus = useCanStartNewCycle(state);
  const planPause = usePlanPause(state);

  useEffect(() => { setVoiceCuesOn(isVoiceCuesEnabled()); }, []);

  // B398 (O8) review — fetch the inline editors' chunks once the page is idle,
  // while online (offline: as soon as the connection comes back), so Edit
  // still opens them at the gym.
  useEffect(() => {
    let cancelIdle: (() => void) | undefined;
    const schedule = () => {
      cancelIdle = scheduleIdle(preloadInlineEditors);
    };
    if (navigator.onLine) {
      schedule();
    } else {
      window.addEventListener("online", schedule, { once: true });
    }
    return () => {
      cancelIdle?.();
      window.removeEventListener("online", schedule);
    };
  }, []);

  // B398 (O11): the mutations write the cached list from the response (no
  // re-GET of the whole list after each add / delete).
  async function handleAddSpot() {
    if (!newSpotName.trim()) return;
    try {
      await addSpotMutation.mutateAsync({ name: newSpotName.trim(), discipline: newSpotDiscipline });
      setNewSpotName("");
      setAddingSpot(false);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to add spot");
    }
  }

  async function handleDeleteSpot(spotId: string) {
    try {
      await deleteSpotMutation.mutateAsync(spotId);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to delete spot");
    }
  }

  // User data
  const user = state?.user ?? {};
  const assessment = state?.assessment ?? {};
  const body = (state as Record<string, unknown>)?.body as Record<string, number> | undefined;
  const goal = state?.goal ?? {};
  const equipment = (state?.equipment ?? {}) as {
    home_enabled?: boolean;
    home?: string[];
    gyms?: Array<{ gym_id: string; name: string; equipment: string[] }>;
  };
  const prefs = (state as Record<string, unknown>)?.preferences as Record<string, unknown> | undefined;
  const fingerDevice = prefs?.finger_training_device as "hangboard" | "loading_pin" | undefined ?? "hangboard";
  const gradeSystemBoulder = (prefs?.grade_system_boulder as "font" | "v_scale" | undefined) ?? "font";
  const [savingDevice, setSavingDevice] = useState(false);
  const [savingGradeSystem, setSavingGradeSystem] = useState(false);
  // A-COACH-V1b: personal notes for the coach. null = no local edit yet.
  const savedCoachNotes = (prefs?.coach_notes as string | undefined) ?? "";
  const [coachNotesDraft, setCoachNotesDraft] = useState<string | null>(null);
  const [savingCoachNotes, setSavingCoachNotes] = useState(false);
  const coachNotesValue = coachNotesDraft ?? savedCoachNotes;

  /** Save coach notes preference */
  async function handleSaveCoachNotes() {
    setSavingCoachNotes(true);
    setActionError(null);
    try {
      applyStateResponse(await putState({ preferences: { coach_notes: coachNotesValue.trim() } }));
      setCoachNotesDraft(null);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to save coach notes");
    } finally {
      setSavingCoachNotes(false);
    }
  }
  const availability = (state?.availability ?? {}) as Record<
    string,
    Record<string, { available: boolean; preferred_location?: string; gym_id?: string; role?: SlotRole | null; max_minutes?: number | null }>
  >;

  /** Save updated availability and regenerate plan */
  async function handleSaveAvailability(
    newAvailability: Record<string, unknown>,
    newPrefs: EditorPlanningPrefs,
  ) {
    setActionError(null);
    try {
      // B151: include all 7 days so deep-merge overwrites removed days.
      // null (not {}) is needed because deep-merge recurses into {} without
      // clearing existing keys. Backend normalizer treats null as rest (D150).
      const fullAvailability: Record<string, unknown> = {};
      for (const day of WEEKDAYS) {
        fullAvailability[day] = newAvailability[day] ?? null;
      }
      const saved = await putState({ availability: fullAvailability, planning_prefs: newPrefs });
      // B369: the regeneration keeps the user's own sessions (customs,
      // quick-adds, moves, edits) and removals; A300 applies the new structure
      // around them. Say what was kept, so the save is never a leap of faith.
      const regenerated = await getWeek(0, true);
      // B398 (O4): the forced GET writes only the week plans, which the lean
      // state leaves out — the PUT response is still the state to show.
      applyStateResponse(saved);
      invalidateWeek();
      setEditingAvailability(false);
      const kept = keptUserSessions(regenerated?.week_plan, localToday());
      toast("Plan regenerated", {
        description: `${describeKeptSessions(kept)} The weeks ahead follow the new structure.`,
        duration: 10000,
      });
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to save availability");
    }
  }

  /** Save updated limitations */
  async function handleSaveLimitations(newLimitations: { active_flags?: string[]; details?: Array<{ area: string; side: string; severity: string; notes?: string }> }) {
    setActionError(null);
    try {
      applyStateResponse(await putState({ limitations: newLimitations }));
      invalidateWeek();
      setEditingLimitations(false);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to save limitations");
    }
  }

  /** Save finger training device preference and regenerate plan */
  async function handleSaveFingerDevice(dev: "hangboard" | "loading_pin") {
    setSavingDevice(true);
    setActionError(null);
    try {
      applyStateResponse(await putState({ preferences: { finger_training_device: dev } }));
      // Trigger plan regeneration
      setPendingRegenAction("equipment");
      setRegenSheetOpen(true);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to save device preference");
    } finally {
      setSavingDevice(false);
    }
  }

  /** Save updated equipment */
  async function handleSaveEquipment(newEquipment: Record<string, unknown>) {
    setActionError(null);
    try {
      applyStateResponse(await putState({ equipment: newEquipment }));
      invalidateWeek();
      setEditingEquipment(false);
      setEquipmentSavedOpen(true);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to save equipment");
    }
  }

  /** Save updated goal — open sheet to choose preserve_before */
  async function handleGoalConfirm(newGoal: Record<string, unknown>) {
    setSavingGoal(true);
    setActionError(null);
    try {
      await putState({ goal: newGoal });
      await computeAssessment(state?.assessment, newGoal);
      setGoalEditorOpen(false);
      // Defer macrocycle regen to the sheet
      setPendingGoal(newGoal);
      setPendingRegenAction("goal");
      setRegenSheetOpen(true);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to update goal");
    } finally {
      setSavingGoal(false);
    }
  }

  /** Save updated profile/assessment and recompute assessment */
  async function handleProfileConfirm(patch: Record<string, unknown>) {
    setSavingProfile(true);
    setActionError(null);
    try {
      // B270: mirror weight/height to the top-level copies the engine reads
      // (progression_v1 / resolve_session use bodyweight_kg + body.weight_kg,
      // not assessment.body) so load suggestions track Settings edits.
      const statePatch: Record<string, unknown> = { assessment: patch };
      const bodyPatch = patch.body as { weight_kg?: number } | undefined;
      if (bodyPatch && Object.keys(bodyPatch).length > 0) {
        statePatch.body = bodyPatch;
        if (bodyPatch.weight_kg != null) {
          statePatch.bodyweight_kg = bodyPatch.weight_kg;
        }
      }
      await putState(statePatch);
      await computeAssessment({ ...state?.assessment, ...patch }, state?.goal);
      await refresh();
      invalidateWeek();
      setProfileEditorOpen(false);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Failed to update profile");
    } finally {
      setSavingProfile(false);
    }
  }

  /** Open the regenerate sheet (used by equipment dialog) */
  function handleRegenMacro() {
    setPendingRegenAction("equipment");
    setRegenSheetOpen(true);
  }

  /** Full macrocycle restart from week 1 (Danger Zone) — open sheet */
  function handleRestartMacro() {
    setRestartMacroConfirmOpen(false);
    setPendingRegenAction("restart");
    setRegenSheetOpen(true);
  }

  /** Unified handler: called when user picks a start option from the sheet */
  async function handleRegenSheetConfirm(option: RegenerateStartOption) {
    const action = pendingRegenAction;
    setRegenSheetOpen(false);

    if (action === "restart") {
      setRestartingMacro(true);
    } else {
      setRegeneratingMacro(true);
    }
    setActionError(null);

    try {
      // B398 (O8): already loaded — the sheet that called us lives in it.
      const { optionToPreserveBefore } = await import("@/components/training/regenerate-plan-sheet");
      const preserveBefore = optionToPreserveBefore(option);
      // "restart" = full regen from week 1; everything else = incremental.
      // A218: read total_weeks from the (just-saved) goal so a goal-edit
      // that changed cycle length flows through to the regen. Backend
      // ignores total_weeks for incremental regen (uses old_mc value),
      // so this only matters on "restart".
      const fromPhase = action === "restart" ? undefined : "current";
      const goalWeeks =
        (state?.goal as { total_weeks?: number } | undefined)?.total_weeks ?? 12;
      await generateMacrocycle(undefined, goalWeeks, fromPhase);
      await getWeek(0, true, preserveBefore);
      await refresh();
      invalidateWeek();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Regeneration failed");
    } finally {
      setRestartingMacro(false);
      setRegeneratingMacro(false);
      setPendingRegenAction(null);
      setPendingGoal(null);
    }
  }

  /** Full reset: double confirmation and redirect */
  async function handleReset() {
    setActionError(null);
    try {
      await deleteState();
      // B398 (O13): every query built from the deleted data goes; the catalog
      // and the subscription (untouched by a reset) stay.
      invalidateAll(qc);
      router.push("/onboarding/welcome");
    } catch (e) {
      setActionError(
        e instanceof Error ? e.message : "Reset failed"
      );
      setResetConfirmOpen(false);
    }
  }

  return (
    <>
      <TopBar title="Settings" />

      <main className="mx-auto max-w-2xl space-y-6 p-4">
        {/* Loading — also show spinner while Clerk auth initializes (B151) */}
        {(loading || !authReady) && (
          <div className="flex items-center justify-center py-12">
            <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          </div>
        )}

        {/* Loading error */}
        {error && !loading && authReady && (
          <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-center">
            <p className="text-sm text-destructive">{error}</p>
            <button
              onClick={refresh}
              className="mt-2 text-sm font-medium text-primary underline"
            >
              Retry
            </button>
          </div>
        )}

        {/* Action error */}
        {actionError && (
          <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-center">
            <p className="text-sm text-destructive">{actionError}</p>
          </div>
        )}

        {!loading && authReady && !error && state && (
          <>
            {/* A286 — /settings era una colonna unica di 14 card senza modo di
                saltare a una sezione. Ancore sticky: niente stato, niente
                accordion da richiudere, e la Danger Zone resta dov'è. */}
            <nav
              aria-label="Settings sections"
              className="no-scrollbar sticky top-[calc(3.25rem+env(safe-area-inset-top))] z-30 -mx-4 flex gap-2 overflow-x-auto border-b border-border bg-background/95 px-4 py-2 backdrop-blur supports-[backdrop-filter]:bg-background/80"
            >
              {SETTINGS_SECTIONS.map((sec) => (
                <a
                  key={sec.id}
                  href={`#${sec.id}`}
                  className="shrink-0 rounded-full border border-border bg-muted/40 px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:border-primary hover:text-foreground"
                >
                  {sec.label}
                </a>
              ))}
            </nav>

            {/* ----- Profile ----- */}
            <Card id="sec-profile" className="scroll-mt-32">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">Profile &amp; Maxes</CardTitle>
                  <Button
                    variant="outline"
                    size="sm"
                    className="text-xs"
                    onClick={() => setProfileEditorOpen(true)}
                  >
                    Edit
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-2">
                <InfoRow
                  label="Name"
                  value={(user.name as string) || (user.preferred_name as string) || "—"}
                />
                <InfoRow
                  label="Weight"
                  value={(() => {
                    const w = assessment?.body?.weight_kg ?? body?.weight_kg ?? user.weight_kg;
                    return w != null ? `${w} kg` : "—";
                  })()}
                />
                <InfoRow
                  label="Height"
                  value={(() => {
                    const h = assessment?.body?.height_cm ?? body?.height_cm ?? user.height_cm;
                    return h != null ? `${h} cm` : "—";
                  })()}
                />
                <InfoRow
                  label="Max heart rate"
                  value={(() => {
                    const hm = hrMaxFromState(state);
                    return hm != null ? `${hm} bpm` : "—";
                  })()}
                />
                <InfoRow
                  label="Lead RP"
                  value={(assessment?.grades?.lead_max_rp as string) || "—"}
                />
                {assessment?.grades?.lead_max_os && (
                  <InfoRow
                    label="Lead OS"
                    value={assessment.grades.lead_max_os as string}
                  />
                )}
                {assessment?.grades?.boulder_max_rp && (
                  <InfoRow
                    label="Boulder RP"
                    value={assessment.grades.boulder_max_rp as string}
                  />
                )}
              </CardContent>
            </Card>

            {/* ----- A292: onsight evidence from the outdoor log ----- */}
            <OnsightEvidenceCard />

            {/* ----- Goal ----- */}
            <Card id="sec-goal" className="scroll-mt-32">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">Goal</CardTitle>
                  <Button
                    variant="outline"
                    size="sm"
                    className="text-xs"
                    onClick={() => setGoalEditorOpen(true)}
                  >
                    Edit
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-2">
                <InfoRow
                  label="Discipline"
                  // A336: "Lead", not the raw enum "lead".
                  value={disciplineLabel(goal.discipline as string, { verbose: true }) || "—"}
                />
                <InfoRow
                  label={goal.discipline === "both" ? "Lead target" : "Target grade"}
                  value={(goal.target_grade as string) || "—"}
                />
                {(goal.discipline === "boulder" || goal.discipline === "both") &&
                  !!goal.target_boulder_grade && (
                    <InfoRow
                      label="Boulder target"
                      value={String(goal.target_boulder_grade)}
                    />
                  )}
                {/* B-GOAL-DEADLINE-DERIVED (B414): `goal.deadline` is derived
                    (today + N weeks when the goal was saved), not the end of
                    the plan — the real end is the macrocycle's own end_date. */}
                <InfoRow
                  label="Plan ends"
                  value={planEndLabel(state?.macrocycle?.end_date)}
                />
                <InfoRow
                  label="Current grade"
                  value={(goal.current_grade as string) || "—"}
                />
              </CardContent>
            </Card>

            {/* ----- Equipment ----- */}
            <div id="sec-equipment" className="scroll-mt-32">
            {editingEquipment ? (
              <ChunkErrorBoundary
                onError={() => {
                  setEditingEquipment(false);
                  setEditorUnavailable("equipment");
                }}
              >
                <EquipmentEditor
                  initialEquipment={equipment}
                  onSave={handleSaveEquipment}
                  onCancel={() => setEditingEquipment(false)}
                />
              </ChunkErrorBoundary>
            ) : (
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base">Equipment</CardTitle>
                    <Button
                      variant="outline"
                      size="sm"
                      className="text-xs"
                      onClick={() => {
                        setEditorUnavailable(null);
                        setEditingEquipment(true);
                      }}
                    >
                      Edit
                    </Button>
                  </div>
                </CardHeader>
                <CardContent>
                  {equipment.home_enabled && (
                    <div className="mb-2">
                      <p className="text-xs font-medium text-muted-foreground mb-1">
                        Home
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {equipment.home && equipment.home.length > 0
                          ? equipment.home.map((item) => (
                              <Badge
                                key={item}
                                variant="outline"
                                className="text-[10px]"
                              >
                                {humanizeEnum(item)}
                              </Badge>
                            ))
                          : (
                              <span className="text-xs text-muted-foreground">
                                None
                              </span>
                            )}
                      </div>
                    </div>
                  )}
                  {equipment.gyms &&
                    equipment.gyms.map((gym, index) => (
                      <div key={`gym-${index}`} className="mb-2">
                        <p className="text-xs font-medium text-muted-foreground mb-1">
                          {gym.name || `Gym ${index + 1}`}
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {gym.equipment.map((item) => (
                            <Badge
                              key={item}
                              variant="outline"
                              className="text-[10px]"
                            >
                              {humanizeEnum(item)}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    ))}
                  {!equipment.home_enabled &&
                    (!equipment.gyms || equipment.gyms.length === 0) && (
                      <p className="text-xs text-muted-foreground">
                        No equipment configured
                      </p>
                    )}
                </CardContent>
              </Card>
            )}
            {editorUnavailable === "equipment" && <EditorUnavailableNote />}
            </div>

            {/* ----- Finger Training Device ----- */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Finger Training Device</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex gap-3">
                  <Button
                    variant={fingerDevice === "hangboard" ? "default" : "outline"}
                    size="sm"
                    className="flex-1"
                    disabled={savingDevice}
                    onClick={() => fingerDevice !== "hangboard" && handleSaveFingerDevice("hangboard")}
                  >
                    Hangboard
                  </Button>
                  <Button
                    variant={fingerDevice === "loading_pin" ? "default" : "outline"}
                    size="sm"
                    className="flex-1"
                    disabled={savingDevice}
                    onClick={() => fingerDevice !== "loading_pin" && handleSaveFingerDevice("loading_pin")}
                  >
                    Loading Pin
                  </Button>
                </div>
                {fingerDevice === "loading_pin" && (
                  <p className="mt-2 text-xs text-muted-foreground">
                    All finger exercises will use loading pin variants.
                  </p>
                )}
              </CardContent>
            </Card>

            {/* ----- Injuries & Limitations ----- */}
            {/* A295 review: anchor of the "Review" action of the limitation toast */}
            <div id="sec-limitations" className="scroll-mt-32">
            {editingLimitations ? (
              <LimitationsEditor
                initialLimitations={(state?.limitations ?? {}) as { active_flags?: string[]; details?: Array<{ area: string; side: string; severity: string; notes?: string }> }}
                onSave={handleSaveLimitations}
                onCancel={() => setEditingLimitations(false)}
              />
            ) : (
              <LimitationsSummary
                limitations={(state?.limitations ?? {}) as { active_flags?: string[]; details?: Array<{ area: string; side: string; severity: string; notes?: string }> }}
                onEdit={() => setEditingLimitations(true)}
              />
            )}
            </div>

            {/* ----- Availability ----- */}
            <div id="sec-availability" className="scroll-mt-32">
            {editingAvailability ? (
              <ChunkErrorBoundary
                onError={() => {
                  setEditingAvailability(false);
                  setEditorUnavailable("availability");
                }}
              >
                <AvailabilityEditor
                  initialAvailability={availability as Record<string, Record<string, { available: boolean; preferred_location: string; gym_id?: string }>>}
                  initialPlanningPrefs={{
                    target_training_days_per_week: (state?.planning_prefs as Record<string, number>)?.target_training_days_per_week ?? 4,
                    hard_day_cap_per_week: (state?.planning_prefs as Record<string, number>)?.hard_day_cap_per_week ?? 3,
                    // A283 — assente = una sessione al giorno, il comportamento di sempre.
                    target_sessions_per_week: (state?.planning_prefs as Record<string, number | undefined>)?.target_sessions_per_week,
                    // A300 — absent = the engine's default (all four families).
                    complementary_rotation: (state?.planning_prefs as { complementary_rotation?: FocusFamily[] | null } | undefined)?.complementary_rotation,
                  }}
                  gyms={equipment.gyms ?? []}
                  onSave={handleSaveAvailability}
                  onCancel={() => setEditingAvailability(false)}
                  keptPreview={currentWeek.data?.week_plan ? keptUserSessions(currentWeek.data.week_plan, localToday()) : undefined}
                />
              </ChunkErrorBoundary>
            ) : (
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base">Availability</CardTitle>
                    <Button
                      variant="outline"
                      size="sm"
                      className="text-xs"
                      onClick={() => {
                        setEditorUnavailable(null);
                        setEditingAvailability(true);
                      }}
                    >
                      Edit
                    </Button>
                  </div>
                </CardHeader>
                <CardContent>
                  {Object.keys(availability).length > 0 ? (
                    <div className="grid grid-cols-2 gap-x-4 gap-y-1">
                      {WEEKDAYS.map((day) => {
                        const slots = availability[day];
                        const slotEntries = slots ? Object.entries(slots) : [];
                        const availableSlots = slotEntries
                          .filter(([, s]) => s?.available)
                          .map(([slotName, s]) => {
                            // A300 — role / time limit, when set ("lunch (Work) compl. ≤45′").
                            const extra = slotStructureLabel(s);
                            const tail = extra ? ` ${extra}` : "";
                            const loc = s?.preferred_location;
                            const slot = slotLabel(slotName);  // A336: "Lunch", not "lunch"
                            if (!loc) return `${slot}${tail}`;
                            if (loc === "home") return `${slot} (home)${tail}`;
                            if (s?.gym_id) {
                              const gym = equipment.gyms?.find(
                                (g) => (g.gym_id || g.name) === s.gym_id
                              );
                              return `${slot} (${gym?.name || s.gym_id})${tail}`;
                            }
                            return `${slot} (gym)${tail}`;
                          });

                        return (
                          <div key={day} className="flex items-start gap-2 text-xs">
                            <span className="font-medium capitalize min-w-[60px]">
                              {day}
                            </span>
                            <span className="text-muted-foreground">
                              {availableSlots.length > 0
                                ? availableSlots.join(", ")
                                : "—"}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground">
                      No availability configured
                    </p>
                  )}
                </CardContent>
              </Card>
            )}
            {editorUnavailable === "availability" && <EditorUnavailableNote />}
            </div>

            {/* ----- Outdoor Spots ----- */}
            <Card id="sec-outdoor" className="scroll-mt-32">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">Outdoor Spots</CardTitle>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-xs text-primary"
                      onClick={() => router.push("/outdoor")}
                    >
                      View history
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className="text-xs"
                      onClick={() => setAddingSpot(true)}
                    >
                      Add spot
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {outdoorSpots.length === 0 && !addingSpot && (
                  <p className="text-xs text-muted-foreground">
                    No outdoor spots saved yet
                  </p>
                )}
                {outdoorSpots.map((spot) => (
                  <div
                    key={spot.id}
                    className="flex items-center justify-between py-1.5 text-sm"
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-medium">{spot.name}</span>
                      <Badge variant="outline" className="text-[10px]">
                        {disciplineLabel(spot.discipline)}
                      </Badge>
                      {spot.typical_days && spot.typical_days.length > 0 && (
                        <span className="text-xs text-muted-foreground">
                          {spot.typical_days.map(humanizeEnum).join(", ")}
                        </span>
                      )}
                    </div>
                    <AlertDialog>
                      <AlertDialogTrigger asChild>
                        <button className="text-xs text-destructive hover:underline">Remove</button>
                      </AlertDialogTrigger>
                      <AlertDialogContent>
                        <AlertDialogHeader>
                          <AlertDialogTitle>Remove this spot?</AlertDialogTitle>
                          <AlertDialogDescription>This action cannot be undone.</AlertDialogDescription>
                        </AlertDialogHeader>
                        <AlertDialogFooter>
                          <AlertDialogCancel>Cancel</AlertDialogCancel>
                          <AlertDialogAction onClick={() => handleDeleteSpot(spot.id)} className="bg-destructive text-destructive-foreground hover:bg-destructive/90">Remove</AlertDialogAction>
                        </AlertDialogFooter>
                      </AlertDialogContent>
                    </AlertDialog>
                  </div>
                ))}
                {addingSpot && (
                  <div className="mt-2 space-y-2 rounded-lg border p-3">
                    <input
                      type="text"
                      placeholder="Spot name"
                      value={newSpotName}
                      onChange={(e) => setNewSpotName(e.target.value)}
                      className="w-full min-h-[44px] rounded-md border bg-background px-3 py-1.5 text-base"
                    />
                    <div className="flex gap-2">
                      {(["boulder", "lead", "both"] as const).map((d) => (
                        <button
                          key={d}
                          onClick={() => setNewSpotDiscipline(d)}
                          className={`rounded-md px-3 py-1 text-xs border ${
                            newSpotDiscipline === d
                              ? "bg-primary text-primary-foreground"
                              : "bg-background"
                          }`}
                        >
                          {disciplineLabel(d)}
                        </button>
                      ))}
                    </div>
                    <div className="flex gap-2">
                      <Button size="sm" onClick={handleAddSpot}>
                        Save
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => setAddingSpot(false)}
                      >
                        Cancel
                      </Button>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* ----- Subscription ----- */}
            <Card id="sec-subscription" className="scroll-mt-32">
              <CardHeader>
                <CardTitle className="text-base">Subscription</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex items-center justify-between text-sm">
                  <span className="text-muted-foreground">Status</span>
                  <span className="font-medium capitalize">
                    {/* A285: while billing is paused the server reports
                        everyone as `active`. Saying "Active" here would claim
                        a subscription that does not exist. */}
                    {!subEnforced
                      ? "Free"
                      : subStatus === "trialing"
                      ? `Trial${trialDaysRemaining != null ? ` (${trialDaysRemaining}d left)` : ""}`
                      : subStatus === "active"
                        ? "Active"
                        : subStatus === "past_due"
                          ? "Payment failed"
                          : subStatus === "canceled"
                            ? "Canceled"
                            : subStatus === "pending_checkout"
                              ? "Pending"
                              : subStatus === "none"
                                ? "Not subscribed"
                                : "—"}
                  </span>
                </div>
                {!subEnforced ? (
                  /* A285: neither button belongs here during the pause —
                     "Subscribe" would ask for money nobody owes, and "Manage"
                     opens a portal that 404s without a Stripe customer. */
                  <p className="text-xs text-muted-foreground">
                    Billing is paused — the app is free for everyone right now.
                    Nothing to pay, nothing to manage.
                  </p>
                ) : !subActive ? (
                  <Button
                    variant="default"
                    size="sm"
                    className="w-full"
                    onClick={() => router.push("/subscribe")}
                  >
                    Subscribe
                  </Button>
                ) : (
                  <Button
                    variant="outline"
                    size="sm"
                    className="w-full"
                    disabled={portalLoading}
                    onClick={async () => {
                      setPortalLoading(true);
                      try {
                        const { portal_url } = await createBillingPortal();
                        window.location.href = portal_url;
                      } catch {
                        setPortalLoading(false);
                      }
                    }}
                  >
                    {portalLoading ? "Loading..." : "Manage subscription"}
                  </Button>
                )}
              </CardContent>
            </Card>

            {/* ----- Account ----- */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Account</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center gap-3">
                  <UserButton />
                  <p className="text-sm text-muted-foreground">Manage your account</p>
                </div>
              </CardContent>
            </Card>

            {/* ----- Session preferences ----- */}
            <Card id="sec-preferences" className="scroll-mt-32">
              <CardHeader>
                <CardTitle className="text-base">Session preferences</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-sm font-medium">Voice cues</p>
                    <p className="text-xs text-muted-foreground">
                      Speak phase transitions during guided sessions
                    </p>
                  </div>
                  <Switch
                    checked={voiceCuesOn}
                    onCheckedChange={(checked) => {
                      setVoiceCuesOn(checked);
                      setVoiceCuesEnabled(checked);
                    }}
                  />
                </div>
              </CardContent>
            </Card>

            {/* ----- Display preferences ----- */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Display preferences</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-sm font-medium">Boulder grade system</p>
                    <p className="text-xs text-muted-foreground">
                      {gradeSystemBoulder === "font"
                        ? "Fontainebleau (6A, 7B, 8A+)"
                        : "V-scale (V4, V8, V11)"}
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={savingGradeSystem}
                    onClick={async () => {
                      const next = gradeSystemBoulder === "font" ? "v_scale" : "font";
                      setSavingGradeSystem(true);
                      try {
                        applyStateResponse(await putState({ preferences: { grade_system_boulder: next } }));
                      } catch (e) {
                        setActionError(e instanceof Error ? e.message : "Failed to save");
                      } finally {
                        setSavingGradeSystem(false);
                      }
                    }}
                  >
                    {savingGradeSystem
                      ? "..."
                      : gradeSystemBoulder === "font"
                        ? "Switch to V-scale"
                        : "Switch to Font"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            {/* ----- Coach notes (A-COACH-V1b) ----- */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Notes for your Coach</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-xs text-muted-foreground">
                  Anything you want the AI Coach to always keep in mind — fears,
                  schedule constraints, personal goals, style preferences.
                  E.g. &ldquo;I&apos;m scared of falling on lead&rdquo; or
                  &ldquo;I work night shifts on Tuesdays&rdquo;.
                </p>
                <textarea
                  value={coachNotesValue}
                  onChange={(e) => setCoachNotesDraft(e.target.value)}
                  rows={3}
                  maxLength={500}
                  placeholder="Write your notes here…"
                  className="w-full resize-none rounded-xl border border-border bg-muted/50 px-3 py-2 text-base outline-none placeholder:text-muted-foreground focus:border-primary"
                />
                <div className="flex items-center justify-between">
                  <p className="text-[10px] text-muted-foreground">
                    {coachNotesValue.length}/500
                  </p>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={
                      savingCoachNotes ||
                      coachNotesDraft === null ||
                      coachNotesDraft.trim() === savedCoachNotes
                    }
                    onClick={handleSaveCoachNotes}
                  >
                    {savingCoachNotes ? "Saving…" : "Save notes"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            {/* ----- Backup & Restore ----- */}
            <Card id="sec-data" className="scroll-mt-32">
              <CardHeader>
                <CardTitle className="text-base">Backup &amp; Restore</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-xs text-muted-foreground">
                  Use backups to restore your data if you switch device or browser.
                </p>
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={exporting}
                    onClick={async () => {
                      setExporting(true);
                      setBackupMsg(null);
                      try {
                        await exportUserState();
                        setBackupMsg({ type: "ok", text: "Backup downloaded" });
                      } catch {
                        setBackupMsg({ type: "err", text: "Export failed" });
                      } finally {
                        setExporting(false);
                      }
                    }}
                  >
                    {exporting ? "Exporting..." : "Export data"}
                  </Button>
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button variant="outline" size="sm" disabled={importing}>
                        {importing ? "Importing..." : "Import data"}
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>Import data?</AlertDialogTitle>
                        <AlertDialogDescription>Importing will overwrite all your current data. Make sure you have a backup.</AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>Cancel</AlertDialogCancel>
                        <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" onClick={() => {
                      const input = document.createElement("input");
                      input.type = "file";
                      input.accept = ".json";
                      input.onchange = async () => {
                        const file = input.files?.[0];
                        if (!file) return;
                        setImporting(true);
                        setBackupMsg(null);
                        try {
                          const text = await file.text();
                          const data = JSON.parse(text);
                          await importUserState(data);
                          setBackupMsg({ type: "ok", text: "Data restored successfully" });
                          // B398 (O13): as for a reset — the imported data replaces every
                          // user query; catalog and subscription stay (no TrialBanner flicker).
                          invalidateAll(qc);
                          refresh();
                        } catch (e) {
                          const msg = e instanceof Error ? e.message : "Import failed";
                          setBackupMsg({ type: "err", text: msg });
                        } finally {
                          setImporting(false);
                        }
                      };
                      input.click();
                    }}>Importa</AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                </div>
                {backupMsg && (
                  <p className={`text-xs ${backupMsg.type === "ok" ? "text-success" : "text-destructive"}`}>
                    {backupMsg.text}
                  </p>
                )}
              </CardContent>
            </Card>

            {/* ----- Plan Next Cycle (A-NEW-MACRO) ----- */}
            <Card id="sec-cycle" className="scroll-mt-32">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">Plan Next Cycle</CardTitle>
                  {cycleStatus.canShow && (
                    <Badge variant="outline" className="border-success/40 bg-success/15 text-success">
                      Ready
                    </Badge>
                  )}
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-xs text-muted-foreground">
                  Start a new macrocycle when your current one ends, or earlier
                  if your goals have changed. Test sessions will be scheduled in
                  week 1 to recalibrate. All your training history is preserved.
                </p>
                <Button
                  variant="default"
                  size="sm"
                  className="w-full"
                  onClick={() => setNewCycleDialogOpen(true)}
                >
                  Start new macrocycle →
                </Button>
              </CardContent>
            </Card>

            {/* ----- Pause / Resume plan (A223) ----- */}
            {state?.macrocycle && (
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base">
                      {planPause.isPaused ? "Plan paused" : "Pause plan"}
                    </CardTitle>
                    {planPause.isPaused && (
                      <Badge variant="outline" className="border-warning/40 bg-warning/15 text-warning">
                        Paused
                      </Badge>
                    )}
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  {planPause.isPaused ? (
                    <>
                      <p className="text-xs text-muted-foreground">
                        Paused since {formatPauseDate(planPause.activeSince)}. Your
                        plan is frozen where you left off — resume to shift the
                        remaining weeks forward and pick up exactly where you stopped.
                      </p>
                      <Button
                        variant="default"
                        size="sm"
                        className="w-full"
                        disabled={planPause.busy}
                        onClick={planPause.resume}
                      >
                        {planPause.busy ? "Resuming…" : "Resume plan"}
                      </Button>
                    </>
                  ) : (
                    <>
                      <p className="text-xs text-muted-foreground">
                        Going away for a while? Pause your plan and resume when
                        you&apos;re back — the remaining weeks shift forward so you
                        never fall behind. A short break under a week resumes in
                        place and does not shift the plan.
                      </p>
                      <Button
                        variant="outline"
                        size="sm"
                        className="w-full"
                        disabled={planPause.busy}
                        onClick={planPause.pause}
                      >
                        {planPause.busy ? "Pausing…" : "Pause plan"}
                      </Button>
                    </>
                  )}
                  {planPause.error && (
                    <p className="text-xs text-destructive">{planPause.error}</p>
                  )}
                </CardContent>
              </Card>
            )}

            <Separator />

            {/* ----- Danger zone ----- */}
            <div id="sec-danger" className="space-y-3 scroll-mt-32">
              <h2 className="text-sm font-semibold text-destructive uppercase tracking-wider">
                Danger zone
              </h2>

              <Card className="border-destructive/30">
                <CardContent className="flex items-center justify-between gap-4 py-4">
                  <div>
                    <p className="text-sm font-medium">Restart Macrocycle</p>
                    <p className="text-xs text-muted-foreground">
                      Discard the current plan and generate a new one from
                      week 1. Progression data is kept.
                    </p>
                  </div>
                  <Button
                    variant="destructive"
                    size="sm"
                    onClick={() => setRestartMacroDialogOpen(true)}
                    disabled={restartingMacro}
                  >
                    {restartingMacro ? "Processing..." : "Restart"}
                  </Button>
                </CardContent>
              </Card>

              <Card className="border-destructive/30">
                <CardContent className="flex items-center justify-between gap-4 py-4">
                  <div>
                    <p className="text-sm font-medium">Reset & Restart</p>
                    <p className="text-xs text-muted-foreground">
                      Delete all data and restart from onboarding.
                      This action is irreversible.
                    </p>
                  </div>
                  <Button
                    variant="destructive"
                    size="sm"
                    onClick={() => setResetDialogOpen(true)}
                  >
                    Reset
                  </Button>
                </CardContent>
              </Card>

              <div className="pt-2 text-center">
                <Link
                  href="/legal"
                  className="text-xs text-muted-foreground underline"
                >
                  Terms of Service & Privacy Policy
                </Link>
              </div>
            </div>
          </>
        )}

      </main>

      {/* ----- First restart macrocycle confirmation dialog ----- */}
      <Dialog open={restartMacroDialogOpen} onOpenChange={setRestartMacroDialogOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Restart Macrocycle</DialogTitle>
            <DialogDescription>
              This will discard your entire current plan and generate a brand new
              macrocycle starting from week 1. All phase progress will be lost.
              Are you sure?
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setRestartMacroDialogOpen(false)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setRestartMacroDialogOpen(false);
                setRestartMacroConfirmOpen(true);
              }}
            >
              Yes, continue
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ----- Second restart macrocycle confirmation dialog ----- */}
      <Dialog open={restartMacroConfirmOpen} onOpenChange={setRestartMacroConfirmOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Final confirmation</DialogTitle>
            <DialogDescription>
              The current macrocycle will be replaced with a new one starting
              from this Monday. This cannot be undone. Proceed?
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setRestartMacroConfirmOpen(false)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={handleRestartMacro}
              disabled={restartingMacro}
            >
              {restartingMacro ? "Processing..." : "Restart from week 1"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ----- First reset confirmation dialog ----- */}
      <Dialog open={resetDialogOpen} onOpenChange={setResetDialogOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Reset & Restart</DialogTitle>
            <DialogDescription>
              You are about to delete all your training data, profile, and
              plan. This action is irreversible. Are you sure?
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setResetDialogOpen(false)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setResetDialogOpen(false);
                setResetConfirmOpen(true);
              }}
            >
              Yes, continue
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ----- Second reset confirmation dialog ----- */}
      <Dialog open={resetConfirmOpen} onOpenChange={setResetConfirmOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Final confirmation</DialogTitle>
            <DialogDescription>
              Last chance: all data will be permanently deleted.
              It cannot be recovered. Confirm the reset?
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setResetConfirmOpen(false)}
            >
              Cancel
            </Button>
            <Button variant="destructive" onClick={handleReset}>
              Delete everything
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ----- Equipment saved dialog ----- */}
      <Dialog open={equipmentSavedOpen} onOpenChange={setEquipmentSavedOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Equipment updated</DialogTitle>
            <DialogDescription>
              Regenerate your plan to apply changes?
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setEquipmentSavedOpen(false)}
            >
              Keep current plan
            </Button>
            <Button
              onClick={() => {
                setEquipmentSavedOpen(false);
                handleRegenMacro();
              }}
              disabled={regeneratingMacro}
            >
              {regeneratingMacro ? "Processing..." : "Regenerate"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ----- Profile/assessment editor dialog -----
          B398 review (round 2): the four lazy dialogs below are mounted from
          their first open, behind a boundary (LazyWhenOpen): offline their
          chunks can no longer crash /settings. */}
      <LazyWhenOpen open={profileEditorOpen} onFail={() => setProfileEditorOpen(false)}>
        <ProfileAssessmentEditor
          open={profileEditorOpen}
          currentAssessment={assessment}
          fingerDevice={fingerDevice}
          onConfirm={handleProfileConfirm}
          onCancel={() => setProfileEditorOpen(false)}
          saving={savingProfile}
        />
      </LazyWhenOpen>

      {/* ----- Goal editor dialog ----- */}
      <LazyWhenOpen open={goalEditorOpen} onFail={() => setGoalEditorOpen(false)}>
        <GoalEditor
          open={goalEditorOpen}
          currentGoal={goal}
          grades={(assessment?.grades ?? {}) as Record<string, string>}
          onConfirm={handleGoalConfirm}
          onCancel={() => setGoalEditorOpen(false)}
          saving={savingGoal}
        />
      </LazyWhenOpen>

      {/* ----- Regenerate plan sheet (B114) ----- */}
      <LazyWhenOpen open={regenSheetOpen} onFail={() => setRegenSheetOpen(false)}>
        <RegeneratePlanSheet
          open={regenSheetOpen}
          onOpenChange={setRegenSheetOpen}
          onConfirm={handleRegenSheetConfirm}
          loading={regeneratingMacro || restartingMacro}
        />
      </LazyWhenOpen>

      {/* ----- Start New Macrocycle dialog (A-NEW-MACRO) ----- */}
      <LazyWhenOpen open={newCycleDialogOpen} onFail={() => setNewCycleDialogOpen(false)}>
        <StartNewMacrocycleDialog
          open={newCycleDialogOpen}
          onOpenChange={setNewCycleDialogOpen}
          state={state ?? null}
          onSuccess={() => {
            refresh();
            invalidateWeek();
          }}
        />
      </LazyWhenOpen>
    </>
  );
}

/** Helper component for key-value information row */
function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium">{value}</span>
    </div>
  );
}

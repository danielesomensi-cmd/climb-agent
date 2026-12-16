"use client";

import type { QueryClient } from "@tanstack/react-query";
import { getWeek } from "@/lib/api";
import { findDay } from "@/lib/day-slots";
import { queryKeys } from "@/lib/query-keys";
import { PERSIST_MAX_AGE_MS } from "@/lib/query-persist";
import { cachedWeekFor } from "@/lib/start-plan-check";
import { buildGuidedStateForSlot } from "@/lib/guided-build";
import type { WeekCacheEntry } from "@/lib/week-cache";
import type { GuidedExercise, GuidedSessionState, SessionSlot } from "@/lib/types";

/**
 * B425 (INBOX-2026-11-09) — the player keeps the copy of the session it was
 * started with. On 09/11 the coach swapped `dumbbell_bench_press` for
 * `bench_press` while the player was open: the athlete kept going on the old
 * copy, and its 70 kg (barbell, total) were saved as kg per dumbbell.
 *
 * The player now re-reads its session from the plan (when it comes back to the
 * foreground, and before the save) and, when the exercises are not the ones it
 * is playing, asks: take the new session, or carry on. Never in the way: no
 * cached week holding the day, offline, a timeout or an error = no check.
 */
export const DRIFT_CHECK_TIMEOUT_MS = 4_000;
/** Foreground checks closer than this to the last one are skipped. */
export const DRIFT_CHECK_MIN_INTERVAL_MS = 30_000;

export interface SessionDrift {
  /** Display names of the exercises the plan has and the player does not. */
  added: string[];
  /** Display names of the exercises the player has and the plan no longer does. */
  removed: string[];
  /** The session as the plan holds it now. */
  fresh: GuidedSessionState;
  /** Fingerprint of `fresh` — what the athlete's answer is stored against. */
  fingerprint: string;
}

function label(ex: GuidedExercise): string {
  return ex.name || ex.exerciseId.replace(/_/g, " ");
}

/** The exercises that are played (instruction-only blocks are not). */
function playable(exercises: GuidedExercise[]): GuidedExercise[] {
  return exercises.filter((ex) => !ex.isInstructionOnly && !!ex.exerciseId);
}

/** Order-free fingerprint of a session's played exercises. */
export function sessionFingerprint(exercises: GuidedExercise[]): string {
  return playable(exercises).map((ex) => ex.exerciseId).sort().join("|");
}

/**
 * What changed between the session being played and the plan's copy: a
 * multiset difference of exercise ids (order and prescription edits are not a
 * change of session). Null when nothing changed, or when the athlete already
 * answered for this very version of the plan (`driftAck`).
 */
export function diffGuidedSession(current: GuidedSessionState, fresh: GuidedSessionState): SessionDrift | null {
  const fingerprint = sessionFingerprint(fresh.exercises);
  if (current.driftAck === fingerprint) return null;
  const left = [...playable(current.exercises)];
  const added: string[] = [];
  for (const ex of playable(fresh.exercises)) {
    const i = left.findIndex((c) => c.exerciseId === ex.exerciseId);
    if (i >= 0) left.splice(i, 1);
    else added.push(label(ex));
  }
  const removed = left.map(label);
  if (added.length === 0 && removed.length === 0) return null;
  return { added, removed, fresh, fingerprint };
}

/**
 * The plan's copy of the session, fetched fresh (bounded). Null when there is
 * nothing to compare with: no cached week holding the day (its number is not
 * known), offline, a timeout, an error, the session no longer on that day
 * (B414's orphan path handles it at the save) or no longer to play.
 */
export async function fetchFreshSession(
  qc: QueryClient,
  date: string,
  sessionId: string,
): Promise<GuidedSessionState | null> {
  if (typeof navigator !== "undefined" && navigator.onLine === false) return null;
  const hit = cachedWeekFor(qc, date);
  if (!hit) return null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const fresh = await Promise.race([
      qc.fetchQuery<WeekCacheEntry>({
        queryKey: queryKeys.week(hit.weekNum),
        queryFn: () => getWeek(hit.weekNum) as Promise<WeekCacheEntry>,
        staleTime: 0,
        gcTime: PERSIST_MAX_AGE_MS,
      }),
      new Promise<null>((resolve) => {
        timer = setTimeout(() => resolve(null), DRIFT_CHECK_TIMEOUT_MS);
      }),
    ]);
    const day = fresh?.week_plan ? findDay(fresh.week_plan, date) : null;
    const slot: SessionSlot | undefined = (day?.sessions ?? []).find(
      (s) => s.session_id === sessionId && s.status !== "skipped" && s.status !== "done",
    );
    return slot ? buildGuidedStateForSlot(slot, date) : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function hasProgress(ex: GuidedExercise): boolean {
  return ex.status !== "pending" || (ex.completedSets ?? 0) > 0;
}

/**
 * «Update»: the plan's session takes over, the work already done stays.
 *
 * - An exercise still in the plan keeps what was recorded on it (sets, load,
 *   rating); one not started takes the plan's prescription.
 * - An exercise already DONE that the plan no longer has stays, first (it was
 *   done before the rest): it is what the athlete did. The server never moves
 *   a working load from it (not in the session any more).
 * - Started-but-open or skipped exercises the plan dropped go away.
 * - The player moves to the first exercise still to do.
 */
export function mergeFreshSession(current: GuidedSessionState, drift: SessionDrift): GuidedSessionState {
  const used = new Set<number>();
  const merged = drift.fresh.exercises.map((ex) => {
    const i = current.exercises.findIndex((c, idx) => !used.has(idx) && c.exerciseId === ex.exerciseId);
    if (i < 0) return ex;
    used.add(i);
    return hasProgress(current.exercises[i]) ? current.exercises[i] : ex;
  });
  const doneDropped = current.exercises.filter(
    (c, idx) => !used.has(idx) && !c.isInstructionOnly && c.status === "done",
  );
  const exercises = [...doneDropped, ...merged];
  const next = exercises.findIndex((ex) => ex.status === "pending");
  return {
    ...current,
    exercises,
    currentIndex: next >= 0 ? next : Math.max(0, exercises.length - 1),
    driftAck: drift.fingerprint,
  };
}

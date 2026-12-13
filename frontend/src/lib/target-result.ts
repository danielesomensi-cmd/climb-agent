/**
 * A337 (D289-4 phase 2, option A) — the result of a row's target: «sent 4 of 6».
 *
 * A336 shows the row's own note (`session_note`: the coach's measurable target
 * of a technique / try-hard block, or a note pinned with A334) in a box under
 * the prescription. The result had nowhere to go but the free-text note. Now
 * every row whose box reads «Target» (B423: not a «Note») asks for one optional number pair, and it
 * travels on the feedback item as `target_result: {done, of}`.
 *
 * Record-only: the engine never reads it (no progression, no key session, no
 * plan). The coach reads it from `athlete_context`. Skipped = nothing sent.
 *
 * Bounds mirror `backend/engine/target_result.py` (`TARGET_RESULT_OF_MIN` /
 * `TARGET_RESULT_OF_MAX`, called by `measured_feedback.sanitize_log_entry`):
 * integers, 1 ≤ of ≤ 30, 0 ≤ done ≤ of — an invalid value is dropped there too.
 */

import { sessionNoteLabel } from "@/lib/session-note";

/** Upper bound of `of` (and so of `done`). */
export const TARGET_OF_MAX = 30;

/** A valid result, as sent and as stored. */
export interface TargetResult {
  done: number;
  of: number;
}

/** What the input holds while the athlete fills it (either half may be missing). */
export interface TargetResultDraft {
  done?: number;
  of?: number;
}

/** A whole number (booleans and strings are not numbers here). */
function wholeNumber(v: unknown): number | undefined {
  return typeof v === "number" && Number.isInteger(v) ? v : undefined;
}

/** Reps as a whole number: `6` or `"6"` — never a range ("6-8") or "max". */
function wholeReps(v: unknown): number | undefined {
  if (typeof v === "number") return Number.isInteger(v) ? v : undefined;
  if (typeof v === "string" && /^\s*\d+\s*$/.test(v)) return Number(v.trim());
  return undefined;
}

/**
 * The default «of» of a row, from its numeric prescription: the reps when the
 * row has one set (or no sets), else sets × reps — only when that is a whole
 * number within 1..30. Otherwise none (the athlete sets it).
 *
 * «Three-Attempt Comp» 1×6 → 6; 3×4 → 12; 1×«6-8» → none; 4×10 → none (40).
 */
export function defaultTargetOf(
  row: { sets?: unknown; reps?: unknown } | null | undefined,
): number | undefined {
  const reps = wholeReps(row?.reps);
  if (reps == null) return undefined;
  const sets = typeof row?.sets === "number" && Number.isFinite(row.sets) ? row.sets : undefined;
  const of = sets == null || sets <= 1 ? reps : sets * reps;
  return Number.isInteger(of) && of >= 1 && of <= TARGET_OF_MAX ? of : undefined;
}

/**
 * The value as the server accepts it, or undefined: whole numbers,
 * 1 ≤ of ≤ 30, 0 ≤ done ≤ of. Any other key is dropped.
 */
export function sanitizeTargetResult(raw: unknown): TargetResult | undefined {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return undefined;
  const done = wholeNumber((raw as Record<string, unknown>).done);
  const of = wholeNumber((raw as Record<string, unknown>).of);
  if (done == null || of == null) return undefined;
  if (of < 1 || of > TARGET_OF_MAX || done < 0 || done > of) return undefined;
  return { done, of };
}

/** The input's starting value: the stored result (edit), else the default «of» only. */
export function targetResultDraft(
  stored: TargetResult | null | undefined,
  defaultOf: number | undefined,
): TargetResultDraft {
  if (stored) return { done: stored.done, of: stored.of };
  return defaultOf != null ? { of: defaultOf } : {};
}

/**
 * B423: does a row ask for the target result? Only when its box reads
 * «Target» — a technique / try-hard drill with its own note (A293: one
 * measurable target per block). A «Note» row (warm-up, cooldown, a pinned
 * reminder) has nothing to count, so it never shows the input.
 */
export function rowAsksTargetResult(
  note: string | null | undefined,
  category: string | null | undefined,
): boolean {
  return !!note?.trim() && sessionNoteLabel(category ?? undefined) === "Target";
}

/**
 * The feedback-item field of one row: `{ target_result: {done, of} }`, or `{}`.
 * Only a row that shows the Target box asks for it (`sessionNote`), and only a
 * complete, valid value is sent — «done» untouched sends nothing.
 */
export function targetResultItemFields(
  asks: boolean,
  draft: TargetResultDraft | null | undefined,
): Record<string, unknown> {
  if (!asks) return {};
  const value = sanitizeTargetResult(draft);
  return value ? { target_result: value } : {};
}

/**
 * «Sent» stepper: one more / one fewer. From empty, + is the first send (1),
 * − is none (0). + never goes past «of»; − only steps down (from above «of» it
 * walks back one at a time — nothing jumps).
 */
export function stepTargetDone(draft: TargetResultDraft, delta: 1 | -1): TargetResultDraft {
  const max = draft.of ?? TARGET_OF_MAX;
  if (draft.done == null) return { ...draft, done: delta > 0 ? Math.min(1, max) : 0 };
  if (delta < 0) return { ...draft, done: Math.max(0, draft.done - 1) };
  return { ...draft, done: Math.max(0, Math.min(max, draft.done + 1)) };
}

/**
 * The «of» field as typed: digits only, kept within 1..30; empty clears it.
 * «done» is NEVER changed here: the field fires on every keystroke, so «12»
 * passes through «1» — clamping «done» there would cut it for good (4/12 sent
 * as 1/12). While «done» is above «of» the value is not valid: the input says
 * so and nothing is sent (`targetResultOverflow`).
 */
export function setTargetOf(draft: TargetResultDraft, raw: string): TargetResultDraft {
  const text = raw.trim();
  if (text === "") return { ...draft, of: undefined };
  const n = Number.parseInt(text, 10);
  if (!Number.isFinite(n)) return draft;
  return { ...draft, of: Math.max(1, Math.min(TARGET_OF_MAX, n)) };
}

/** «done» above «of»: not a result yet (the athlete still has to fix one of the two). */
export function targetResultOverflow(draft: TargetResultDraft | null | undefined): boolean {
  return draft?.done != null && draft.of != null && draft.done > draft.of;
}

/** «Target 4/6» — the line on a done session, or "" when nothing was recorded. */
export function formatTargetResult(value: TargetResult | null | undefined): string {
  return value ? `Target ${value.done}/${value.of}` : "";
}

/** Position of row `index` among the rows with the same exercise id: `{index, count}`. */
export interface RowOccurrence {
  /** 0 for the first row of that exercise, 1 for the second, … */
  index: number;
  /** How many rows of that exercise the session has. */
  count: number;
}

/** The occurrence of `ids[i]` among the equal ids of `ids` (the session's rows, in order). */
export function rowOccurrence(ids: ReadonlyArray<string>, i: number): RowOccurrence {
  const id = ids[i];
  let index = 0;
  let count = 0;
  ids.forEach((other, j) => {
    if (other !== id) return;
    if (j < i) index += 1;
    count += 1;
  });
  return { index, count };
}

/**
 * The stored result of one row in a session's `actual_exercises`.
 *
 * The players send one entry per row (a per-hand split: the right hand carries
 * it, the left-hand entry is the same row). With `row` given and as many
 * entries of that exercise as rows, the k-th row reads the k-th entry — the
 * same exercise twice shows each its own result. Otherwise (no `row`, or the
 * counts differ) the first entry of that exercise carrying a valid one.
 * Mirrors `athlete_context._target_results` (backend).
 */
export function storedTargetResult(
  actuals: ReadonlyArray<Record<string, unknown>> | null | undefined,
  exerciseId: string,
  row?: RowOccurrence,
): TargetResult | undefined {
  const entries = (actuals ?? []).filter((a) => a.exercise_id === exerciseId);
  if (row) {
    const rows = entries.filter((a) => a.hand !== "left");
    if (rows.length === row.count && row.index >= 0 && row.index < rows.length) {
      return sanitizeTargetResult(rows[row.index].target_result);
    }
  }
  for (const a of entries) {
    const value = sanitizeTargetResult(a.target_result);
    if (value) return value;
  }
  return undefined;
}

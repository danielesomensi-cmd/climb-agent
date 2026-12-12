/**
 * A336 (D289-4) — the note of one player row that belongs to THIS session (the
 * measurable target of a technique / try-hard block, A293; the coach's pinned
 * note, A334), apart from the catalog's generic text.
 *
 * Before A336 both reached the player as `prescription.notes` and sat in grey
 * italic inside "How to". Now the session note is shown under the prescription
 * and only the generic text stays in "How to".
 *
 * - Planned (resolver) rows: a note pinned with A334 lives in
 *   `overrides.notes = {value, was}` — `value` is the session note, `was` the
 *   text it replaced (the catalog note, back in "How to").
 * - Custom / ad-hoc rows: the server adds `session_note` at read when the
 *   stored custom session holds that text for the row and it is no catalog
 *   default, current or past (GET /api/week, GET custom `?date=`; D289-fix:
 *   never decided from the row's `notes` alone). Absent (older payload, saved
 *   state, no template) = everything stays in "How to", as before.
 */

export interface RowNotes {
  /** The note of this session: shown prominently. */
  sessionNote?: string;
  /** The generic text: stays under "How to". */
  howToNote?: string;
}

function text(v: unknown): string | undefined {
  return typeof v === "string" && v.trim() ? v : undefined;
}

/** Planned row (`exercise_instances[i]` of a resolved session). */
export function plannedRowNotes(inst: Record<string, unknown>): RowNotes {
  const prescription = (inst.prescription ?? {}) as Record<string, unknown>;
  const overrides = (inst.overrides ?? {}) as Record<string, unknown>;
  const pinned = (overrides.notes ?? null) as { value?: unknown; was?: unknown } | null;
  const value = text(pinned?.value);
  if (value) return { sessionNote: value.trim(), howToNote: text(pinned?.was) };
  return { howToNote: text(prescription.notes) };
}

/** Custom / ad-hoc / body-part row (flat, `CustomSessionExercise`-shaped). */
export function customRowNotes(ex: Record<string, unknown>): RowNotes {
  const note = text(ex.session_note)?.trim();
  const notes = text(ex.notes);
  if (!note) return { howToNote: notes };
  return { sessionNote: note, howToNote: notes && notes.trim() !== note ? notes : undefined };
}

/**
 * The emphasised first line and the rest. A newline wins; otherwise the first
 * sentence when it is not too short to be one ("es. 7B" stays whole).
 */
export function splitNote(note: string): { lead: string; rest: string } {
  const t = note.trim();
  const nl = t.indexOf("\n");
  if (nl > 0) return { lead: t.slice(0, nl).trim(), rest: t.slice(nl + 1).trim() };
  const m = /^(.{12,}?[.!?])\s+(\S[\s\S]*)$/.exec(t);
  if (m) return { lead: m[1], rest: m[2] };
  return { lead: t, rest: "" };
}

/** "Target" on technique / try-hard drills (A293: one measurable target), "Note" elsewhere. */
export function sessionNoteLabel(category: string | undefined): "Target" | "Note" {
  return category === "technique" ? "Target" : "Note";
}

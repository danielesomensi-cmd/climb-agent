import { toast } from "sonner";

/**
 * B425 — the exercises a /api/feedback save left out of the working loads:
 * logged on a session whose plan no longer has them (changed while it was
 * played). They are in the history as done; no load moved from them.
 */
export interface StaleExercise {
  exercise_id: string;
  name?: string;
}

function isStale(x: unknown): x is StaleExercise {
  return !!x && typeof x === "object" && typeof (x as StaleExercise).exercise_id === "string";
}

/** The toast text, or null when nothing was left out. */
export function describeStaleExercises(raw: unknown): { title: string; description: string } | null {
  if (!Array.isArray(raw)) return null;
  const names = raw.filter(isStale).map((x) => x.name || x.exercise_id.replace(/_/g, " "));
  if (names.length === 0) return null;
  return {
    title: "Loads not updated",
    description: `${names.join(", ")} ${names.length === 1 ? "is" : "are"} no longer in this session: saved as done, but no load was moved from ${names.length === 1 ? "it" : "them"}.`,
  };
}

/** Show the toast for a /api/feedback response (no-op when nothing was left out). */
export function notifyStaleExercises(raw: unknown): void {
  const msg = describeStaleExercises(raw);
  if (!msg) return;
  toast(msg.title, { description: msg.description, duration: 10000 });
}

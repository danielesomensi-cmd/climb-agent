/**
 * A335 (D289-3 f) — one label per day slot, everywhere a slot is shown as a
 * label (session meta line, actions sheet, other activities, dialogs, alert
 * cards). The session card had no "lunch" entry and printed the raw key:
 * «lunch» in lowercase next to «Morning» and «Evening».
 *
 * Sentences that mention a slot ("(Sun 13 Dec, lunch)") keep the plain word.
 */
export const SLOT_LABELS: Readonly<Record<string, string>> = {
  morning: "Morning",
  lunch: "Lunch",
  afternoon: "Afternoon",
  evening: "Evening",
};

/** "lunch" → "Lunch"; an unknown slot is capitalised, never shown raw. */
export function slotLabel(slot: string | null | undefined): string {
  if (!slot) return "";
  const known = SLOT_LABELS[slot];
  if (known) return known;
  const words = slot.replace(/_/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "";
}

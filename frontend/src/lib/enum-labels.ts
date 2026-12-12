/**
 * A336 (D289 §2) — human labels for the enums the app used to print raw
 * («warmup general» under an exercise name, «Discipline: lead» in Settings).
 * Unknown values fall back to `humanizeEnum` (underscores → spaces, first
 * letter upper case), never to the raw id.
 */

/** "pullup_bar" → "Pullup bar". Empty / missing → "". */
export function humanizeEnum(value: string | null | undefined): string {
  const s = (value ?? "").replace(/_/g, " ").replace(/\s+/g, " ").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : "";
}

/**
 * Catalog exercise categories (exercises.json `category`) and the block types
 * an instruction step carries as its category (session templates `type`).
 */
const CATEGORY_LABEL: Record<string, string> = {
  warmup_general: "Warm-up · general",
  warmup_specific: "Warm-up · specific",
  warmup: "Warm-up",
  activation: "Activation",
  technique: "Technique",
  main_strength: "Main strength",
  strength_accessory: "Strength accessory",
  power_endurance: "Power endurance",
  endurance: "Endurance",
  conditioning: "Conditioning",
  complementary: "Complementary",
  core: "Core",
  prehab: "Prehab",
  flexibility: "Flexibility",
  mobility: "Mobility",
  test: "Test",
  test_measurement: "Test",
  main: "Main set",
  main_set: "Main set",
  accessory: "Accessory",
  climbing: "Climbing",
  cooldown: "Cool-down",
  cooldown_prehab: "Cool-down · prehab",
};

/** Label shown under the exercise name in the player. */
export function exerciseCategoryLabel(category: string | null | undefined): string {
  if (!category) return "";
  return CATEGORY_LABEL[category] ?? humanizeEnum(category);
}

const DISCIPLINE_LABEL: Record<string, string> = {
  lead: "Lead",
  boulder: "Boulder",
  both: "Lead + Boulder",
  all_round: "All-round",
};

/**
 * Goal / outdoor-spot discipline. `verbose` keeps the long form Settings used
 * for the goal ("Both (Lead + Boulder)").
 */
export function disciplineLabel(
  discipline: string | null | undefined,
  opts: { verbose?: boolean } = {},
): string {
  if (!discipline) return "";
  if (discipline === "both") return opts.verbose ? "Both (Lead + Boulder)" : "Both";
  return DISCIPLINE_LABEL[discipline] ?? humanizeEnum(discipline);
}

const SLOT_LABEL: Record<string, string> = {
  morning: "Morning",
  lunch: "Lunch",
  afternoon: "Afternoon",
  evening: "Evening",
};

/** Availability / day slot ("lunch" → "Lunch"). */
export function slotLabel(slot: string | null | undefined): string {
  if (!slot) return "";
  return SLOT_LABEL[slot] ?? humanizeEnum(slot);
}

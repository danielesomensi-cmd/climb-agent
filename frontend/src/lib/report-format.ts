/**
 * B421 (D289-1) — what the weekly report shows for a session of «Day by Day»
 * and for a row of the Progression card. Pure, no React.
 *
 * Seen in production on 2026-12-12: «custom cs 7be1cd8c», «regeneration
 * easy», «back squat 30 → 32» (no unit) and a decrease painted red. The
 * backend now sends `name` per session and `exercise_name` / `unit` /
 * `load_kind` / `load_unit` per progression row; an older server without them
 * falls back to the id made readable.
 */
import type { WeeklyReportProgression, WeeklyReportSession } from "@/lib/types";
import { displayBoulderGrade, type BoulderGradeSystem } from "@/lib/gradeUtils";
import { formatSessionId } from "@/lib/key-sessions";

/** "limit_bouldering" → "Limit bouldering". */
function humanize(id: string | null | undefined): string {
  const s = (id ?? "").replace(/_/g, " ").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : "";
}

/** The session's name (the week card's title), else its id made readable. */
export function reportSessionName(s: Pick<WeeklyReportSession, "session_id" | "name">): string {
  return (s.name && s.name.trim()) || formatSessionId(s.session_id);
}

/** The exercise's catalog name, else its id made readable. */
export function progressionName(p: Pick<WeeklyReportProgression, "exercise_id" | "exercise_name">): string {
  return (p.exercise_name && p.exercise_name.trim()) || humanize(p.exercise_id);
}

/**
 * A grade of a progression row on its own scale (`grade_scale`, D289-fix).
 * Both scales are stored canonical upper case ("7A+", "6C+"), so the value
 * alone cannot tell a Font boulder grade from a French route grade:
 * - "font" → the athlete's boulder preference (Font / V);
 * - "french" → lower case ("6c+ → 7a"), never a V-grade;
 * - no scale (an older backend) → the value as sent.
 */
function grade(v: number | string, scale: WeeklyReportProgression["grade_scale"], system: BoulderGradeSystem): string {
  const g = String(v);
  if (scale === "font") return displayBoulderGrade(g, system);
  if (scale === "french") return g.toLowerCase();
  return g;
}

/** 32 → "32", 32.5 → "32.5", 17.25 → "17.3". */
function kg(v: number): string {
  return String(Math.round(v * 10) / 10);
}

export interface ProgressionValues {
  previous: string;
  current: string;
  /** Shown once after the current value ("kg", "kg per dumbbell", "kg total"); "" for grades. */
  unit: string;
}

/**
 * The two values of a progression row and their unit:
 * - weight added to the body (max hangs, weighted pull-ups) → "+18 → +16 kg";
 * - an implement / bar → "30 → 32 kg" ("kg per dumbbell" for a pair);
 * - body + added (a total entry) → "100 → 102.5 kg total";
 * - a grade → "7A → 7A+" (boulder grades in the athlete's Font / V preference),
 *   "6c+ → 7a" (route grades in French).
 */
export function progressionValues(p: WeeklyReportProgression, system: BoulderGradeSystem = "font"): ProgressionValues {
  const prev = p.previous_load;
  const curr = p.current_load;
  if (p.unit === "grade") {
    return { previous: grade(prev, p.grade_scale, system), current: grade(curr, p.grade_scale, system), unit: "" };
  }
  if (p.unit === "kg" && typeof prev === "number" && typeof curr === "number") {
    const signed = p.load_kind === "added";
    const fmt = (v: number) => (signed && v >= 0 ? `+${kg(v)}` : kg(v));
    const unit =
      p.load_kind === "total" ? "kg total"
        : p.load_kind === "load" && p.load_unit === "per_dumbbell" ? "kg per dumbbell"
          : "kg";
    return { previous: fmt(prev), current: fmt(curr), unit };
  }
  return { previous: String(prev), current: String(curr), unit: "" };
}

/**
 * Colours of a row: an increase is green; a decrease is NOT an alarm (a deload
 * or a performance block lowers loads on purpose) — muted, like a flat row.
 */
export function progressionTone(direction: WeeklyReportProgression["direction"]): { value: string; badge: string } {
  if (direction === "up") {
    return { value: "text-success font-medium", badge: "text-success bg-success/15 border-success/30" };
  }
  return {
    value: direction === "down" ? "text-muted-foreground" : "",
    badge: "text-muted-foreground bg-muted border-border",
  };
}

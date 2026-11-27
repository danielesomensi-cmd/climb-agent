/**
 * A332 — treadmill settings log: the incline and speed a cardio row was run at.
 *
 * A cardio row is paced by heart rate (A316): incline and speed are the knobs,
 * and nothing recorded them. The catalog says which settings a row asks for
 * (`attributes.cardio_log` on a resolved instance, `cardio_log` on a custom
 * row); the athlete's values travel on the feedback item as `cardio` and are
 * stored with the session's own actuals. "Last time" comes from
 * `GET /api/cardio-log/last`, a read over those stored rows.
 *
 * Record-only: the engine never reads these values. The inputs are pre-filled
 * with last time's settings, like the load field with the suggested load —
 * leaving them untouched records "same as last time".
 */

export type CardioField = "incline_pct" | "speed_kmh" | "recovery_speed_kmh";

/** The settings of one cardio row (only what was logged). */
export type CardioValues = Partial<Record<CardioField, number>>;

/** What the inputs hold while the athlete types. */
export type CardioInputs = Partial<Record<CardioField, string>>;

/** One entry of `GET /api/cardio-log/last`: the settings and the day they were logged. */
export type CardioLast = CardioValues & { date: string };

interface FieldMeta {
  label: string;
  unit: string;
  /** Bounds mirror `backend/engine/cardio_log.py` FIELDS (out of range is dropped server-side too). */
  min: number;
  max: number;
  step: number;
  /** A bare example value: the inputs are narrow (three in a row on a phone). */
  placeholder: string;
}

export const CARDIO_FIELD_META: Readonly<Record<CardioField, FieldMeta>> = {
  incline_pct: { label: "Incline", unit: "%", min: 0, max: 40, step: 0.5, placeholder: "6" },
  speed_kmh: { label: "Speed", unit: "km/h", min: 0.5, max: 30, step: 0.1, placeholder: "10.5" },
  recovery_speed_kmh: { label: "Recovery", unit: "km/h", min: 0.5, max: 30, step: 0.1, placeholder: "7" },
};

const FIELD_ORDER = Object.keys(CARDIO_FIELD_META) as CardioField[];

function isField(value: unknown): value is CardioField {
  return typeof value === "string" && value in CARDIO_FIELD_META;
}

/**
 * The settings an exercise row asks for: `cardio_log` on a custom row (attached
 * at read), `attributes.cardio_log` on a resolved instance (the resolver copies
 * the catalog attributes as they are). Unknown names are dropped.
 */
export function cardioFieldsOf(row: Record<string, unknown> | null | undefined): CardioField[] {
  const attributes = (row?.attributes ?? {}) as Record<string, unknown>;
  const raw = row?.cardio_log ?? attributes.cardio_log;
  if (!Array.isArray(raw)) return [];
  return raw.filter(isField).filter((f, i, all) => all.indexOf(f) === i);
}

/** `cardioFieldsOf`, or undefined for a row that logs nothing (keeps the guided state lean). */
export function cardioLogOrUndefined(row: Record<string, unknown> | null | undefined): CardioField[] | undefined {
  const fields = cardioFieldsOf(row);
  return fields.length > 0 ? fields : undefined;
}

function parseNumber(raw: string | undefined): number | undefined {
  if (raw == null) return undefined;
  const text = raw.trim().replace(",", ".");
  if (text === "") return undefined;
  const n = Number(text);
  return Number.isFinite(n) ? n : undefined;
}

/**
 * What the inputs hold, as values to send: only the fields this row asks for,
 * only numbers inside their bounds, one decimal. Undefined when nothing valid
 * is left (an empty row sends nothing).
 */
export function parseCardioInputs(
  fields: readonly CardioField[] | undefined,
  inputs: CardioInputs | undefined,
): CardioValues | undefined {
  const out: CardioValues = {};
  for (const field of fields ?? []) {
    const n = parseNumber(inputs?.[field]);
    const meta = CARDIO_FIELD_META[field];
    if (n != null && n >= meta.min && n <= meta.max) out[field] = Math.round(n * 10) / 10;
  }
  return Object.keys(out).length > 0 ? out : undefined;
}

/** Stored values (a resumed session, or last time's settings) as input strings. */
export function cardioInputsFrom(
  fields: readonly CardioField[] | undefined,
  values: CardioValues | null | undefined,
): CardioInputs {
  const out: CardioInputs = {};
  for (const field of fields ?? []) {
    const v = values?.[field];
    if (typeof v === "number" && Number.isFinite(v)) out[field] = String(v);
  }
  return out;
}

/** The `cardio` object of a stored `actual_exercises` row, or undefined. */
export function asCardioValues(raw: unknown): CardioValues | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const out: CardioValues = {};
  for (const field of FIELD_ORDER) {
    const v = (raw as Record<string, unknown>)[field];
    if (typeof v === "number" && Number.isFinite(v)) out[field] = v;
  }
  return Object.keys(out).length > 0 ? out : undefined;
}

/** "6% · 10.5 km/h · recovery 7 km/h" — the settings on one line, or "". */
export function formatCardio(values: CardioValues | null | undefined): string {
  if (!values) return "";
  const parts: string[] = [];
  if (values.incline_pct != null) parts.push(`${values.incline_pct}%`);
  if (values.speed_kmh != null) parts.push(`${values.speed_kmh} km/h`);
  if (values.recovery_speed_kmh != null) parts.push(`recovery ${values.recovery_speed_kmh} km/h`);
  return parts.join(" · ");
}

/** Compact relative age of an ISO day: "today", "yesterday", "6 days ago", "2 weeks ago"… */
export function formatDaysAgo(dateIso: string | null | undefined, now: Date = new Date()): string {
  if (!dateIso) return "";
  const then = new Date(`${dateIso.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(then.getTime())) return "";
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const days = Math.round((today.getTime() - then.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 14) return `${days} days ago`;
  if (days < 60) return `${Math.floor(days / 7)} weeks ago`;
  if (days < 365) return `${Math.floor(days / 30)} months ago`;
  const years = Math.floor(days / 365);
  return `${years} year${years > 1 ? "s" : ""} ago`;
}

/** "Last time: 6% · 10.5 km/h · recovery 7 km/h · 7 days ago", or null when never logged. */
export function cardioLastLabel(last: CardioLast | null | undefined, now: Date = new Date()): string | null {
  const settings = formatCardio(last);
  if (!last || !settings) return null;
  const ago = formatDaysAgo(last.date, now);
  return ago ? `Last time: ${settings} · ${ago}` : `Last time: ${settings}`;
}

/** The feedback-item field for one row: `{ cardio: {...} }`, or `{}` when nothing was logged. */
export function cardioItemFields(
  fields: readonly CardioField[] | undefined,
  values: CardioValues | null | undefined,
): Record<string, unknown> {
  if (!fields || fields.length === 0 || !values) return {};
  const out: CardioValues = {};
  for (const field of fields) {
    const v = values[field];
    if (typeof v === "number" && Number.isFinite(v)) out[field] = v;
  }
  return Object.keys(out).length > 0 ? { cardio: out } : {};
}

"use client";

/**
 * A332 — treadmill settings (incline / speed) of a cardio row, shared by the
 * guided player and the post-session dialog.
 *
 * Record-only and optional: an empty field sends nothing. The caller
 * pre-fills the inputs with last time's settings (`lib/cardio-log`), so
 * "nothing changed" costs no typing. Touch targets are ≥ 44 px.
 */

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { CARDIO_FIELD_META, type CardioField, type CardioInputs } from "@/lib/cardio-log";

export function CardioLogInputs({
  idPrefix,
  fields,
  inputs,
  onChange,
  hint,
}: {
  idPrefix: string;
  fields: readonly CardioField[];
  inputs: CardioInputs;
  onChange: (next: CardioInputs) => void;
  /** One muted line under the inputs (e.g. where the pre-fill comes from). */
  hint?: string | null;
}) {
  if (fields.length === 0) return null;
  return (
    <div className="space-y-1.5" data-testid="cardio-log-inputs">
      <p id={`${idPrefix}-cardio-label`} className="text-sm text-muted-foreground">
        Treadmill settings
      </p>
      <div className="grid grid-cols-3 gap-2" role="group" aria-labelledby={`${idPrefix}-cardio-label`}>
        {fields.map((field) => {
          const meta = CARDIO_FIELD_META[field];
          const id = `${idPrefix}-cardio-${field}`;
          return (
            <div key={field} className="space-y-1">
              <Label htmlFor={id} className="text-xs font-medium text-muted-foreground">
                {meta.label}
              </Label>
              <Input
                id={id}
                type="number"
                inputMode="decimal"
                step={meta.step}
                min={meta.min}
                max={meta.max}
                value={inputs[field] ?? ""}
                onChange={(e) => onChange({ ...inputs, [field]: e.target.value })}
                aria-describedby={`${id}-unit`}
                className="h-11 text-lg md:text-lg tabular-nums"
                placeholder={meta.placeholder}
              />
              <p id={`${id}-unit`} className="text-[11px] text-muted-foreground">
                {meta.unit}
              </p>
            </div>
          );
        })}
      </div>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

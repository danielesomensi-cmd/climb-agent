"use client";

/**
 * A337 (D289-4 phase 2) — «Sent 4 of 6»: the result of the row's target,
 * shared by the guided player, the post-session dialog and the custom
 * session player. Only rows that show the Target / Note box (A336,
 * `session_note`) render it.
 *
 * Optional and record-only: «Sent» starts empty and nothing is sent until it
 * is set; «of» starts at the prescription's count (lib/target-result) and can
 * be changed. One row at 390 px, 44 px touch targets, the same stepper look as
 * the A295 measures.
 */

import { Minus, Plus } from "lucide-react";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { tapFeedback } from "@/lib/haptics";
import { sessionNoteLabel, splitNote } from "@/lib/session-note";
import {
  TARGET_OF_MAX,
  setTargetOf,
  stepTargetDone,
  targetResultOverflow,
  type TargetResultDraft,
} from "@/lib/target-result";
import { CHIP, CHIP_OFF } from "@/components/training/measured-feedback-inputs";

export function TargetResultInput({
  id,
  value,
  onChange,
  category,
  note,
  className,
}: {
  /** Prefix of the element ids (the row's exercise id). */
  id: string;
  value: TargetResultDraft;
  onChange: (next: TargetResultDraft) => void;
  /** Catalog category: technique drills count «Sent», anything else «Done». */
  category?: string;
  /**
   * The row's note, when the Target box is not on the same screen (dialog,
   * custom player summary): its first line is repeated in the label.
   */
  note?: string;
  className?: string;
}) {
  const verb = sessionNoteLabel(category) === "Target" ? "Sent" : "Done";
  const lead = note ? splitNote(note).lead : "";
  const max = value.of ?? TARGET_OF_MAX;
  const incomplete = value.done != null && value.of == null;
  // «of» typed below «done»: nothing is changed for the athlete (the field
  // fires per keystroke), the value is just not sent until one is fixed.
  const overflow = targetResultOverflow(value);
  return (
    <div className={cn("space-y-1", className)} data-testid="target-result-input">
      <p id={`${id}-target-label`} className="text-xs text-muted-foreground">
        Target result
        {lead && (
          <>
            {": "}
            <span className="text-foreground">{lead}</span>
          </>
        )}
      </p>
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-labelledby={`${id}-target-label`}>
        <span className="text-sm text-muted-foreground">{verb}</span>
        <button
          type="button"
          aria-label="Target result: one fewer"
          onClick={() => onChange(stepTargetDone(value, -1))}
          onPointerDown={tapFeedback}
          disabled={value.done === 0}
          className={cn(CHIP, CHIP_OFF, "flex w-11 items-center justify-center px-0 disabled:opacity-40")}
        >
          <Minus className="size-4" />
        </button>
        <span
          className={cn(
            "min-w-[2rem] text-center text-lg font-semibold tabular-nums",
            value.done == null && "text-muted-foreground",
          )}
          aria-live="polite"
          data-testid="target-result-done"
        >
          {value.done == null ? "—" : value.done}
        </span>
        <button
          type="button"
          aria-label="Target result: one more"
          onClick={() => onChange(stepTargetDone(value, 1))}
          onPointerDown={tapFeedback}
          disabled={value.done != null && value.done >= max}
          className={cn(CHIP, CHIP_OFF, "flex w-11 items-center justify-center px-0 disabled:opacity-40")}
        >
          <Plus className="size-4" />
        </button>
        <label htmlFor={`${id}-target-of`} className="text-sm text-muted-foreground">
          of
        </label>
        <Input
          id={`${id}-target-of`}
          type="number"
          inputMode="numeric"
          min={1}
          max={TARGET_OF_MAX}
          step={1}
          value={value.of ?? ""}
          onChange={(e) => onChange(setTargetOf(value, e.target.value))}
          className="h-11 w-14 px-1 text-center text-lg md:text-lg tabular-nums"
          placeholder="?"
        />
        {value.done != null && (
          <button
            type="button"
            aria-label={lead ? `Clear target result: ${lead}` : "Clear target result"}
            onClick={() => onChange({ of: value.of })}
            className="min-h-[44px] min-w-[44px] px-1.5 text-xs text-muted-foreground underline underline-offset-4"
          >
            Clear
          </button>
        )}
      </div>
      {incomplete && (
        <p className="text-[11px] text-warning">Add how many it was out of to save it.</p>
      )}
      {overflow && (
        <p className="text-[11px] text-warning" data-testid="target-result-overflow">
          {verb} {value.done} is more than {value.of}: fix one of the two to save it.
        </p>
      )}
    </div>
  );
}

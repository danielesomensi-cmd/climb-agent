import { Crosshair, MessageSquare } from "lucide-react";
import { cn } from "@/lib/utils";
import { sessionNoteLabel, splitNote } from "@/lib/session-note";

/**
 * A336 (D289-4) — the note of this session for one row (the block's measurable
 * target, the coach's pinned note), right under the prescription instead of
 * grey italic inside "How to". First line emphasised. Used by the guided player
 * and the custom player.
 */
export function SessionNote({
  note,
  category,
  className,
}: {
  note: string;
  /** Catalog category of the row: "technique" → "Target", anything else → "Note". */
  category?: string;
  className?: string;
}) {
  const { lead, rest } = splitNote(note);
  if (!lead) return null;
  const label = sessionNoteLabel(category);
  const Icon = label === "Target" ? Crosshair : MessageSquare;
  return (
    <div
      data-testid="session-note"
      className={cn("space-y-0.5 rounded-md border border-primary/30 bg-primary/5 px-3 py-2 text-left", className)}
    >
      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-primary">
        <Icon className="size-3.5 shrink-0" aria-hidden="true" />
        {label}
      </p>
      <p className="text-sm font-medium text-foreground">{lead}</p>
      {rest && <p className="whitespace-pre-line text-sm text-muted-foreground">{rest}</p>}
    </div>
  );
}

"use client";

import { useEffect } from "react";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { SessionDrift } from "@/lib/session-drift";

/**
 * B425 — the session was changed in the plan while the player had it open
 * (the coach swapped an exercise, a regeneration re-resolved it). The athlete
 * chooses: take the plan's version (what is already done stays) or keep going
 * on this copy — then no working load moves for an exercise the session no
 * longer has (the server leaves them out).
 */
export function SessionChangedBox({
  drift,
  onUpdate,
  onKeep,
}: {
  drift: SessionDrift;
  onUpdate: () => void;
  onKeep: () => void;
}) {
  // It sits at the top of the page, above the exercise the athlete may have
  // scrolled down to: bring it into view when it appears.
  useEffect(() => {
    if (typeof window === "undefined") return;
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  }, []);

  return (
    <div role="alert" className="rounded-xl border border-warning/40 bg-warning-muted p-4 space-y-2 text-sm">
      <div className="flex items-start gap-2">
        <RefreshCw className="size-4 text-warning mt-0.5 shrink-0" />
        <p className="font-medium text-foreground">This session was changed in your plan</p>
      </div>
      {drift.added.length > 0 && (
        <p className="text-foreground"><span className="text-muted-foreground">New:</span> {drift.added.join(", ")}</p>
      )}
      {drift.removed.length > 0 && (
        <p className="text-foreground"><span className="text-muted-foreground">No longer in it:</span> {drift.removed.join(", ")}</p>
      )}
      <p className="text-xs text-muted-foreground">
        Update keeps what you have already done. If you keep going, loads are not updated for exercises that are no longer in the session.
      </p>
      <div className="flex gap-2 pt-1">
        <Button size="sm" onClick={onUpdate}>Update session</Button>
        <Button size="sm" variant="outline" onClick={onKeep}>Keep going</Button>
      </div>
    </div>
  );
}

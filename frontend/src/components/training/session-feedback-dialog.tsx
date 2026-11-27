"use client";

/**
 * A332 — the post-session FeedbackDialog as the pages mount it: the dialog
 * itself stays presentational, this wrapper feeds it the treadmill settings
 * logged last time for its cardio rows (the pre-fill of their inputs).
 *
 * The read fires only while the dialog is open on a session that has such a
 * row, and only once Clerk can sign it (`authReady`): a tokenless GET is a
 * 401, and a 401 online sends the user to /sign-in.
 */

import { FeedbackDialog } from "@/components/training/feedback-dialog";
import { useCardioLast } from "@/lib/hooks/queries/use-misc";

type DialogProps = Omit<React.ComponentProps<typeof FeedbackDialog>, "cardioLast">;

export function SessionFeedbackDialog({ authReady, ...props }: DialogProps & { authReady: boolean }) {
  const cardioIds = props.exercises
    .filter((ex) => (ex.cardioLog?.length ?? 0) > 0)
    .map((ex) => ex.exercise_id);
  const { data: cardioLast } = useCardioLast(cardioIds, props.open && authReady);
  return <FeedbackDialog {...props} cardioLast={cardioLast} />;
}

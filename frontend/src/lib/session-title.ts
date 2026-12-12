/**
 * A335 — what a session card calls a session, shared with the compact views
 * (/today «Tomorrow» card, /week collapsed past days) so they never name it
 * differently. Moved verbatim out of session-card.tsx.
 */
import type { SessionSlot } from "@/lib/types";
import { formatSessionName } from "@/lib/format";

export interface GymRef {
  gym_id?: string;
  name: string;
  equipment?: string[];
}

/**
 * B407 — a skipped session is stored as a regeneration_easy stub that carries
 * the session actually skipped (B367 `skipped_original`): the card shows that
 * one — its name, place and exercises — not the stub. Status stays the stub's.
 */
export function shownSession(session: SessionSlot): SessionSlot {
  const original = session.status === "skipped" ? session.skipped_original : null;
  return original ? { ...original, status: "skipped" } : session;
}

/** Session headline: the custom's own name, else the catalog session name. */
export function sessionTitle(session: SessionSlot): string {
  if (session.is_custom) return session.name || formatSessionName(session.session_id);
  return (session.resolved as Record<string, Record<string, string>> | undefined)?.session?.session_name
    || formatSessionName(session.session_id);
}

/** Resolve location display name */
export function sessionLocationLabel(session: SessionSlot, gyms?: GymRef[]): string {
  if (session.location !== "gym") return "Home";
  if (session.gym_id && gyms) {
    const gym = gyms.find((g) => (g.gym_id || g.name) === session.gym_id);
    if (gym) return gym.name;
  }
  if (gyms && gyms.length > 0 && gyms[0].name) return gyms[0].name;
  return "Gym";
}

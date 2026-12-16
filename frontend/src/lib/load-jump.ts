/**
 * B425 (INBOX-2026-11-09, point 3) — a load typed far above the suggested one
 * is asked about before the exercise is closed. On 09/11 the player saved
 * 70 kg (barbell, total) on a dumbbell exercise suggested at 34 kg per
 * dumbbell, and the next prescription doubled.
 *
 * Both conditions, so a small accessory (2 → 4 kg) never asks: more than
 * `LOAD_JUMP_RATIO` times the suggestion AND at least `LOAD_JUMP_MIN_KG` more.
 * Only upward: a lighter load is never a typo that doubles the next session.
 */
export const LOAD_JUMP_RATIO = 1.5;
export const LOAD_JUMP_MIN_KG = 5;

export interface LoadJump {
  used: number;
  suggested: number;
  /** used / suggested, one decimal. */
  ratio: number;
}

export function loadJump(used: number | undefined, suggested: number | undefined): LoadJump | null {
  if (used == null || !Number.isFinite(used)) return null;
  if (suggested == null || !Number.isFinite(suggested) || suggested <= 0) return null;
  if (used <= suggested * LOAD_JUMP_RATIO || used - suggested < LOAD_JUMP_MIN_KG) return null;
  return { used, suggested, ratio: Math.round((used / suggested) * 10) / 10 };
}

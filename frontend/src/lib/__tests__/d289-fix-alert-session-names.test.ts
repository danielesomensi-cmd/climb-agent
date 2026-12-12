/**
 * D289-fix (review of B421, F4) — an alert names a session as its card does.
 *
 * The lunch-rule refs ("<date> <session_id>") and the other side of a
 * finger_low_gap pair went through formatSessionId: a custom slot read
 * «Cs 51b1b0cf». Now the session's title in the plan (date + session_id),
 * else «Custom session» for a custom_ id (backend alert_text.humanize_id),
 * else the id made readable as before.
 */
import { describe, it, expect } from "vitest";
import { alertMessagesFor, alertSessionLabel, guardMessage, structureAlert, weekAlerts } from "@/lib/week-alerts";
import type { GuardWarning, SecondaryWarning, SessionSlot, WeekPlan } from "@/lib/types";

const CUSTOM_ID = "custom_cs_51b1b0cf";

function slot(over: Partial<SessionSlot>): SessionSlot {
  return { session_id: "x", location: "home", slot: "evening", status: "planned", ...over } as SessionSlot;
}

function plan(days: Record<string, SessionSlot[]>, secondary: SecondaryWarning[] = []): WeekPlan {
  return {
    weeks: [{ days: Object.entries(days).map(([date, sessions]) => ({ date, weekday: "x", sessions })) }],
    secondary_warnings: secondary,
  } as WeekPlan;
}

const PLAN = plan({
  "2026-10-07": [slot({ session_id: "treadmill_hiit_4x4", slot: "lunch" })],
  "2026-10-08": [
    slot({ session_id: CUSTOM_ID, is_custom: true, name: "Casa — trave + addominali", slot: "evening" }),
    slot({
      session_id: "finger_max",
      slot: "morning",
      resolved: { session: { session_name: "Finger Max Strength" } },
    }),
  ],
});

describe("alertSessionLabel", () => {
  it("the custom's name from the plan", () => {
    expect(alertSessionLabel(CUSTOM_ID, "2026-10-08", PLAN)).toBe("Casa — trave + addominali");
  });

  it("a catalog session's title from the plan", () => {
    expect(alertSessionLabel("finger_max", "2026-10-08", PLAN)).toBe("Finger Max Strength");
  });

  it("not in the plan (or no plan): «Custom session» for a custom id, never «Cs …»", () => {
    expect(alertSessionLabel(CUSTOM_ID, "2026-10-09", PLAN)).toBe("Custom session");
    expect(alertSessionLabel(CUSTOM_ID, "2026-10-08")).toBe("Custom session");
    expect(alertSessionLabel("finger_max", "2026-10-08")).toBe("Finger max");
  });

  it("a custom with no name in the plan is «Custom session»", () => {
    const p = plan({ "2026-10-08": [slot({ session_id: CUSTOM_ID, is_custom: true, name: "" })] });
    expect(alertSessionLabel(CUSTOM_ID, "2026-10-08", p)).toBe("Custom session");
  });
});

describe("structure alerts name the sessions from the plan", () => {
  const sw = (over: Partial<SecondaryWarning>): SecondaryWarning => ({
    date: "2026-10-07",
    slot: "lunch",
    session_id: "treadmill_hiit_4x4",
    focus: "hiit",
    code: "hiit_near_max",
    with: [`2026-10-08 ${CUSTOM_ID}`],
    ...over,
  });

  it("a custom ref reads by its name", () => {
    expect(structureAlert(sw({}), PLAN).message).toBe(
      "Treadmill Hiit 4x4 on Wed 7 Oct is HIIT less than 24 h before a max session (Casa — trave + addominali on Thu 8 Oct).",
    );
  });

  it("without the plan: «Custom session», never «Cs 51b1b0cf»", () => {
    const msg = structureAlert(sw({})).message;
    expect(msg).toContain("(Custom session on Thu 8 Oct)");
    expect(msg).not.toMatch(/Cs 51b1b0cf/i);
  });

  it("weekAlerts passes its plan down", () => {
    const p = { ...PLAN, secondary_warnings: [sw({})] } as WeekPlan;
    const [a] = weekAlerts([], p);
    expect(a.message).toContain("Casa — trave + addominali on Thu 8 Oct");
  });
});

describe("finger_low_gap: the other session of the pair", () => {
  const w = {
    code: "finger_low_gap",
    severity: "warning",
    detail: "gap",
    gap_h: 6,
    date: "2026-10-08",
    slot: "evening",
    session_id: "finger_aerobic_base",
    name: "Finger Aerobic Base",
    user_owned: false,
    with: [{ date: "2026-10-08", slot: "morning", session_id: CUSTOM_ID }],
    message: "BACKEND TEXT",
  } as GuardWarning;

  it("names a custom partner by its plan name, else «Custom session»", () => {
    const p = plan({
      "2026-10-08": [slot({ session_id: CUSTOM_ID, is_custom: true, name: "Trave mattina", slot: "morning" })],
    });
    expect(guardMessage(w, p)).toContain("from Trave mattina (same day, morning)");
    expect(guardMessage(w)).toContain("from Custom session (same day, morning)");
    expect(alertMessagesFor([w], "2026-10-08", "evening", p)[0]).toContain("Trave mattina");
  });

  it("a flagged custom with no name of its own is named from the plan", () => {
    const flagged = { ...w, session_id: CUSTOM_ID, name: null, slot: "morning", with: [] , detail: "per_day", low_count: 3 } as GuardWarning;
    const p = plan({
      "2026-10-08": [slot({ session_id: CUSTOM_ID, is_custom: true, name: "Trave mattina", slot: "morning" })],
    });
    expect(guardMessage(flagged, p)).toBe("Thu 8 Oct has 3 light finger sessions, at most 2 a day: Trave mattina is one too many.");
    expect(guardMessage(flagged)).toContain("Custom session is one too many");
  });
});

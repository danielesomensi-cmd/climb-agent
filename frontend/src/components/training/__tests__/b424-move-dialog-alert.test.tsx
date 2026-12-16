/**
 * @vitest-environment jsdom
 *
 * B424 — opening the Move dialog closes the alert of the previous action (it
 * covered the first slots for 10 s and took their taps), and only that one: the
 * A315 toast with Undo stays.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";

const toastMock = vi.hoisted(() => Object.assign(vi.fn(), { dismiss: vi.fn() }));
vi.mock("sonner", () => ({ toast: toastMock }));

import { MoveSessionDialog } from "@/components/training/move-session-dialog";
import { ACTION_ALERT_TOAST } from "@/lib/week-alerts";
import type { WeekPlan } from "@/lib/types";

const weekPlan = {
  weeks: [{ days: [{ date: "2099-12-16", weekday: "wed", sessions: [] }] }],
} as unknown as WeekPlan;

function dialog(open: boolean) {
  return (
    <MoveSessionDialog
      open={open}
      sessionId="custom_cs_x"
      fromDate="2099-12-17"
      fromSlot="evening"
      weekPlan={weekPlan}
      onClose={() => {}}
      onApply={() => {}}
    />
  );
}

describe("MoveSessionDialog", () => {
  beforeEach(() => toastMock.dismiss.mockReset());

  it("closes the action alert when it opens, not before", () => {
    const { rerender } = render(dialog(false));
    expect(toastMock.dismiss).not.toHaveBeenCalled();
    rerender(dialog(true));
    expect(toastMock.dismiss).toHaveBeenCalledTimes(1);
    expect(toastMock.dismiss).toHaveBeenCalledWith(ACTION_ALERT_TOAST);
  });
});

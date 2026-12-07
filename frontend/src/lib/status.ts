// Status language: icon + label + colour, never colour alone (PRD 10.4).
import type { CarStatus, StepStatus } from "./types";

export type Tone = "ok" | "warn" | "bad" | "muted" | "unknown";

export interface StatusLook { label: string; tone: Tone }

export function stepLook(status: StepStatus, step?: number): StatusLook {
  switch (status) {
    case "ok": return { label: "OK", tone: "ok" };
    case "weak": return { label: step === 1 ? "Slow" : "Weak", tone: "warn" };
    case "failing": return { label: "Failing", tone: "bad" };
    case "not_reached": return { label: "Not reached", tone: "muted" };
    default: return { label: "Not enough evidence", tone: "unknown" };
  }
}

export function evidenceLook(status: string): StatusLook {
  switch (status) {
    case "ok": return { label: "OK", tone: "ok" };
    case "in_line": return { label: "In line", tone: "ok" };
    case "below": return { label: "Below market", tone: "ok" };
    case "weak": return { label: "Weak", tone: "warn" };
    case "slow": return { label: "Slow", tone: "warn" };
    case "above": return { label: "Above market", tone: "warn" };
    case "poor": return { label: "Poor", tone: "bad" };
    case "well_above": return { label: "Well above", tone: "bad" };
    default: return { label: "Not enough evidence", tone: "unknown" };
  }
}

export function carStatusLook(status: CarStatus): StatusLook {
  switch (status) {
    case "late": return { label: "Late", tone: "bad" };
    case "at_risk": return { label: "At risk", tone: "warn" };
    case "on_track": return { label: "On track", tone: "ok" };
    case "sold": return { label: "Sold", tone: "muted" };
    default: return { label: "Unknown", tone: "unknown" };
  }
}

export const TONE_CLASSES: Record<Tone, string> = {
  ok: "bg-green-50 text-green-700",
  warn: "bg-amber-50 text-amber-800",
  bad: "bg-red-50 text-red-600",
  muted: "bg-canvas text-ink-3 border border-dashed border-ink-3",
  unknown: "bg-canvas text-ink-2 border border-line",
};

export const STEP_QUESTIONS: Record<number, string> = { 1: "Live?", 2: "Seen?", 3: "Clicked?", 4: "Reached out?", 5: "Closed?" };

export function isSimulated(fields: string[] | undefined, key: string): boolean {
  if (!fields) return false;
  return fields.some((f) => f === key || key.startsWith(f + ".") || f.startsWith(key + "."));
}

import { Check, CircleAlert, HelpCircle, Minus, X } from "lucide-react";
import { TONE_CLASSES, type Tone } from "../lib/status";

const ICONS: Record<Tone, typeof Check> = { ok: Check, warn: CircleAlert, bad: X, muted: Minus, unknown: HelpCircle };

/** Icon + label + colour, never colour alone (PRD 10.4). */
export function StatusPill({ tone, label, size = "md" }: { tone: Tone; label: string; size?: "sm" | "md" }) {
  const Icon = ICONS[tone];
  return (
    <span className={`chip ${TONE_CLASSES[tone]} ${size === "sm" ? "px-2 text-[11px]" : ""}`}>
      <Icon size={size === "sm" ? 11 : 13} strokeWidth={2.5} aria-hidden />
      {label}
    </span>
  );
}

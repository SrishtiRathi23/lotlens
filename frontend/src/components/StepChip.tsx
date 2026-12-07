import { STEP_QUESTIONS } from "../lib/status";

/** "4 Reached out?" chip for the failing step in lists. */
export function StepChip({ step, tone = "bad" }: { step: number | null; tone?: "bad" | "warn" | "muted" }) {
  if (!step) return <span className="chip bg-canvas text-ink-2 border border-line">No single step</span>;
  const cls = tone === "bad" ? "bg-red-50 text-red-600" : tone === "warn" ? "bg-amber-50 text-amber-800" : "bg-canvas text-ink-2";
  return (
    <span className={`chip ${cls}`}>
      <span className="num text-[12px]">{step}</span> {STEP_QUESTIONS[step]}
    </span>
  );
}

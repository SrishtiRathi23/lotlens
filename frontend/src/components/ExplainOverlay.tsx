import { AnimatePresence, motion } from "framer-motion";
import { createContext, useContext, type ReactNode } from "react";

/** "Explain this screen" (for the jury): numbered markers 1-6 with one-line explanations. */
export const ExplainContext = createContext(false);

export const PART_NOTES: Record<number, string> = {
  1: "How long the car has been on the lot vs how long similar cars take, and what the extra days cost.",
  2: "Where the days went, and the five buyer-journey steps compared with similar cars.",
  3: "The verdict: the earliest step still failing today, plus secondary issues and confidence.",
  4: "Evidence for the brief's three factors: listing completeness, photo quality and price position.",
  5: "Drafted fixes for the right team. Nothing happens until a person approves.",
  6: "Guardrails: the price is never changed, and views and leads are re-checked in 7 days.",
};

export function PartMarker({ n, title }: { n: number; title: string }) {
  const explain = useContext(ExplainContext);
  return (
    <div className="flex flex-col gap-1 mb-3">
      <div className="flex items-center gap-2">
        <span className={`num inline-flex h-6 w-6 items-center justify-center rounded-full text-xs transition-colors ${
          explain ? "bg-amber-500 text-ink" : "bg-ink text-white"}`} aria-hidden>{n}</span>
        <h2 className="text-base text-ink">{title}</h2>
      </div>
      <AnimatePresence initial={false}>
        {explain && (
          <motion.p initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
            className="text-sm text-amber-800 bg-amber-50 rounded-tile px-3 py-2 ml-8">{PART_NOTES[n]}</motion.p>
        )}
      </AnimatePresence>
    </div>
  );
}

export function ExplainProvider({ on, children }: { on: boolean; children: ReactNode }) {
  return <ExplainContext.Provider value={on}>{children}</ExplainContext.Provider>;
}

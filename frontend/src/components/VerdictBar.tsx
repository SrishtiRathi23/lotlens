import { useState } from "react";
import type { Diagnosis } from "../lib/types";
import { SimBadge } from "./SimBadge";

const PART_LABELS: Record<string, string> = {
  data_sufficiency: "Data sufficiency", peer_quality: "Peer quality", effect_strength: "Effect strength", agreement: "Evidence agreement",
};
const PART_HELP: Record<string, string> = {
  data_sufficiency: "Data collected vs the step's minimum",
  peer_quality: "How close the comparable cars are (level 1 = same model, year ±1)",
  effect_strength: "How far below similar cars the step sits",
  agreement: "Share of evidence checks that point at the same step",
};

/** Verdict bar (asphalt panel): main problem in white, the step in amber, secondary issues,
 *  confidence meter with its four parts on hover or focus (PRD 10.3, part 3). */
export function VerdictBar({ d }: { d: Diagnosis }) {
  const [open, setOpen] = useState(false);
  const v = d.verdict;
  const parts = v.text.split(/(Step \d)/);
  let highlighted = false;
  return (
    <div className="rounded-card bg-asphalt text-white p-5 shadow-elev-2" style={{ boxShadow: "var(--elev-2), inset 0 1px 0 rgba(255,255,255,.08)" }}>
      <div className="flex flex-wrap items-start gap-4 justify-between">
        <div className="min-w-0 flex-1">
          <p className="text-lg leading-snug font-display font-semibold">
            {parts.map((p, i) => {
              if (/^Step \d$/.test(p) && !highlighted) {
                highlighted = true;
                return <span key={i} className="text-amber-500">{p}</span>;
              }
              return <span key={i}>{p}</span>;
            })}
          </p>
          {v.main_step === null && v.label === "No single broken step found" && (
            <p className="mt-1 text-sm text-white/70">LotLens never invents a cause: no step is clearly failing yet.</p>
          )}
          {v.secondary.length > 0 && (
            <ul className="mt-3 space-y-1 text-sm text-white/80">
              {v.secondary.map((s) => (
                <li key={s.step}><span className="text-amber-500 font-semibold">Secondary: Step {s.step}.</span> {s.text}</li>
              ))}
            </ul>
          )}
        </div>
        <div className="relative w-56 shrink-0">
          <button type="button" className="w-full text-left rounded-tile bg-white/5 hover:bg-white/10 p-3 transition-colors"
            onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
            aria-describedby="confidence-parts" aria-label={`Confidence ${d.confidence.label}, score ${d.confidence.score.toFixed(2)}`}>
            <div className="flex items-center justify-between text-xs uppercase tracking-wider text-white/60">
              <span>Confidence</span><span className="num normal-case text-sm text-white">{d.confidence.score.toFixed(2)}</span>
            </div>
            <div className="num text-lg">{d.confidence.label}</div>
            <div className="mt-2 h-2 rounded-full bg-white/10 overflow-hidden">
              <div className="h-full rounded-full" style={{ width: `${d.confidence.score * 100}%`,
                background: d.confidence.label === "High" ? "#2E8B57" : d.confidence.label === "Medium" ? "#E39B12" : "#C8372D" }} />
            </div>
            <div className="mt-1 text-[11px] text-white/60">Hover or focus to see why</div>
          </button>
          <div id="confidence-parts" role="tooltip"
            className={`absolute right-0 top-full mt-2 z-20 w-72 rounded-tile bg-white text-ink p-3 shadow-elev-3 transition-opacity ${open ? "opacity-100" : "opacity-0 pointer-events-none"}`}>
            <div className="label mb-2">Confidence = average of four parts</div>
            {Object.entries(d.confidence.parts).map(([k, val]) => (
              <div key={k} className="mb-1.5">
                <div className="flex justify-between text-sm"><span>{PART_LABELS[k] || k}</span><span className="num">{val.toFixed(2)}</span></div>
                <div className="h-1.5 rounded-full bg-line overflow-hidden"><div className="h-full bg-green-700" style={{ width: `${val * 100}%` }} /></div>
                <div className="text-[11px] text-ink-2">{PART_HELP[k]}</div>
              </div>
            ))}
            <div className="text-[11px] text-ink-2">High ≥ 0.75 · Medium 0.50–0.74 · Low &lt; 0.50 (Low says “Possible”).</div>
          </div>
          <div className="mt-2 flex justify-end"><SimBadge onDark /></div>
        </div>
      </div>
    </div>
  );
}

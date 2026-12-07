import { motion, useReducedMotion } from "framer-motion";
import type { Step } from "../lib/types";
import { fmtInt } from "../lib/format";
import { stepLook } from "../lib/status";
import { StatusPill } from "./StatusPill";

const FACE: Record<string, { front: string; top: string; side: string; border: string }> = {
  ok: { front: "#E4F3EA", top: "#F2FAF5", side: "#C7E6D3", border: "#2E8B57" },
  warn: { front: "#FDF1D8", top: "#FEF8EB", side: "#F6DCA6", border: "#E39B12" },
  bad: { front: "#FBE8E5", top: "#FDF3F1", side: "#F2C6BF", border: "#C8372D" },
  muted: { front: "#F4F3EF", top: "#FAF9F6", side: "#E4E0D8", border: "#8C867C" },
  unknown: { front: "#F4F3EF", top: "#FAF9F6", side: "#E4E0D8", border: "#E4E0D8" },
};

/** Journey staircase: five extruded blocks rising left to right (PRD 10.2). The failing step
 *  glows red and sinks 8 px; not-reached steps are pale and dashed. Changed steps flip on Y. */
export function StepStair({ steps, mainStep }: { steps: Step[]; mainStep: number | null }) {
  const reduce = useReducedMotion();
  return (
    <ol className="grid grid-cols-5 gap-3 items-end pt-4" style={{ perspective: "900px" }} aria-label="Buyer journey steps">
      {steps.map((s, i) => {
        const look = stepLook(s.status, s.n);
        const face = FACE[look.tone];
        const height = 142 + i * 18;   // the lowest block still fits value, unit and p-value
        const sink = s.status === "failing" ? 8 : 0;
        const depth = 10;
        return (
          <li key={s.n} className="relative" style={{ height: height + depth }}>
            <motion.div key={`${s.n}-${s.status}-${s.value}`} className="absolute inset-0"
              initial={reduce ? false : { rotateY: 90, opacity: 0 }} animate={{ rotateY: 0, opacity: 1, y: sink }}
              transition={{ duration: 0.3, ease: "easeOut" }} style={{ transformStyle: "preserve-3d" }}>
              {/* top face */}
              <div className="absolute left-[10px] right-0 top-0" style={{ height: depth, background: face.top,
                transform: "skewX(-45deg)", transformOrigin: "bottom left", borderTop: `1px solid ${face.border}33` }} />
              {/* side face */}
              <div className="absolute right-0 bottom-[10px]" style={{ top: depth, width: depth, background: face.side,
                transform: "skewY(-45deg)", transformOrigin: "top left" }} />
              {/* front face */}
              <div className={`absolute left-0 bottom-0 right-[10px] rounded-b-tile p-2.5 flex flex-col gap-1.5 ${
                s.status === "not_reached" ? "border-2 border-dashed" : "border"}`}
                style={{ top: depth, background: face.front, borderColor: s.status === "not_reached" ? "#8C867C" : `${face.border}55`,
                  boxShadow: s.status === "failing" ? "0 0 0 2px #C8372D, 0 10px 30px rgba(200,55,45,.35)" : "var(--elev-1)" }}>
                <div className="flex items-center justify-between gap-1">
                  <span className="num text-lg leading-none text-ink">{s.n}</span>
                  {mainStep === s.n && <span className="chip bg-red-600 text-white px-1.5 text-[10px]">Main</span>}
                </div>
                <div className="text-sm font-semibold text-ink leading-tight">{s.question}</div>
                <StatusPill tone={look.tone} label={look.label} size="sm" />
                <StepNumbers s={s} />
              </div>
            </motion.div>
          </li>
        );
      })}
    </ol>
  );
}

function StepNumbers({ s }: { s: Step }) {
  if (s.value === undefined || s.value === null || s.status === "not_reached") {
    return <span className="text-[11px] text-ink-2 leading-tight mt-auto">{s.reason || ""}</span>;
  }
  return (
    <div className="mt-auto text-[11px] leading-tight text-ink-2">
      <div><span className="num text-sm text-ink">{fmtInt(s.value)}</span> vs {s.peer === null || s.peer === undefined ? "–" : fmtInt(s.peer)}</div>
      <div className="truncate" title={s.unit || ""}>{s.unit}</div>
      {s.p_value !== undefined && s.p_value !== null && s.status !== "ok" && <div>p = {s.p_value.toFixed(3)}</div>}
      {s.status === "insufficient" && s.reason && <div>{s.reason}</div>}
    </div>
  );
}

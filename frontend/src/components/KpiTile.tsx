import type { ReactNode } from "react";
import { CountUp } from "./CountUp";
import { SimBadge } from "./SimBadge";
import { Tilt } from "./Tilt";

export function KpiTile({ label, value, format, sub, tone = "ink", simulated = false, icon }:
  { label: string; value: number | null; format?: (n: number) => string; sub?: ReactNode; tone?: "ink" | "red" | "amber" | "green";
    simulated?: boolean; icon?: ReactNode }) {
  const colour = { ink: "text-ink", red: "text-red-600", amber: "text-amber-800", green: "text-green-700" }[tone];
  return (
    <Tilt className="tile p-4 flex flex-col gap-1 min-w-0">
      <div className="flex items-center justify-between gap-2">
        <span className="label flex items-center gap-1.5">{icon}{label}</span>
        {simulated && <SimBadge />}
      </div>
      <div className={`num text-xl ${colour}`}>{value === null ? "–" : <CountUp value={value} format={format} />}</div>
      {sub && <div className="text-xs text-ink-2">{sub}</div>}
    </Tilt>
  );
}

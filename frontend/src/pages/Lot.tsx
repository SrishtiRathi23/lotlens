import { useQuery } from "@tanstack/react-query";
import { AlarmClock, CircleDollarSign, Gauge, TriangleAlert } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { KpiTile } from "../components/KpiTile";
import { LateCarList } from "../components/LateCarList";
import { Page } from "../components/Layout";
import { api } from "../lib/api";
import { fmtInt, fmtMoney, fmtRate } from "../lib/format";

// The 3D bundle loads after first paint and never blocks the list (PRD 10.2).
const LotScene = lazy(() => import("../three/LotScene"));

function hasWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

function LotFallback({ label }: { label: string }) {
  return <img src="/lot-fallback.png" alt={label} className="w-full h-full object-cover" />;
}

export default function Lot() {
  const summary = useQuery({ queryKey: ["summary"], queryFn: api.summary });
  const [show3d, setShow3d] = useState(false);
  const no3d = typeof window !== "undefined" && new URLSearchParams(window.location.search).get("no3d") === "1";
  const webgl = typeof window !== "undefined" && hasWebGL();
  useEffect(() => {
    // wait for first paint before pulling in three.js
    const id = window.setTimeout(() => setShow3d(true), 150);
    return () => window.clearTimeout(id);
  }, []);
  const s = summary.data;
  const label = s ? `${fmtInt(s.cars_on_lot)} cars: ${fmtInt(s.late_count)} late, ${fmtInt(s.at_risk_count)} at risk` : "Demo Motors lot";

  return (
    <Page>
      <section className="grid grid-cols-1 lg:grid-cols-[3fr_2fr] gap-6 items-stretch">
        <div className="card-raised overflow-hidden relative min-h-[360px] lg:min-h-[440px]" style={{ background: "#ECE9E2" }}>
          {/* fade the top of the scene so the heading stays readable over the cars */}
          <div className="absolute inset-x-0 top-0 h-28 z-[5] pointer-events-none" aria-hidden
            style={{ background: "linear-gradient(#ECE9E2 0%, rgba(236,233,226,0.9) 55%, rgba(236,233,226,0) 100%)" }} />
          <div className="absolute left-5 top-4 z-10 pointer-events-none">
            <h1 className="text-xl text-ink">Why isn't it selling?</h1>
            <p className="text-sm text-ink-2 max-w-sm">Each light is a car on the lot: red = late, amber = at risk. Click one to open its diagnosis.</p>
          </div>
          <div className="absolute inset-0" role="img" aria-label={label}>
            {no3d || !webgl ? <LotFallback label={label} /> : show3d ? (
              <Suspense fallback={<LotFallback label={label} />}><LotScene ariaLabel={label} /></Suspense>
            ) : <LotFallback label={label} />}
          </div>
          <div className="absolute right-4 bottom-3 z-10 flex gap-3 text-xs text-ink-2 bg-white/80 rounded-full px-3 py-1 pointer-events-none">
            <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-red-600" aria-hidden />Late</span>
            <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-amber-500" aria-hidden />At risk</span>
            <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-ink-3" aria-hidden />On track</span>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-4 content-start">
          <KpiTile label="Late cars" value={s?.late_count ?? null} tone="red" simulated icon={<AlarmClock size={13} aria-hidden />}
            sub={s ? `Past their expected days, of ${fmtInt(s.cars_on_lot)} on the lot` : undefined} />
          <KpiTile label="At risk" value={s?.at_risk_count ?? null} tone="amber" simulated icon={<TriangleAlert size={13} aria-hidden />}
            sub="Not late yet, but a journey step is failing" />
          <KpiTile label="Cost of extra days" value={s?.total_cost_of_extra_days ?? null} format={(n) => fmtMoney(n)} simulated
            icon={<CircleDollarSign size={13} aria-hidden />}
            sub={s ? `${fmtInt(s.total_extra_days)} extra days × $${s.holding_cost_per_day} a day` : undefined} />
          <KpiTile label="Caught by day 15" value={s?.caught_by_day_15 ?? null} tone="green" simulated icon={<Gauge size={13} aria-hidden />}
            sub={s ? <>of {fmtInt(s.late_cars_checked)} late cars were flagged by day 15{s.early_catch_rate !== null ? <> · test set {fmtRate(s.early_catch_rate)} vs {fmtRate(s.early_catch_rate_flat_rule)} for a 45-day rule</> : null}</> : undefined} />
          <p className="col-span-2 text-xs text-ink-2">Holding cost ${s?.holding_cost_per_day ?? 40} a day (NCM Associates estimate; a config value). {s && s.not_enough_evidence_count > 0 ? `${fmtInt(s.not_enough_evidence_count)} flagged cars say “Not enough evidence” instead of guessing.` : ""}</p>
        </div>
      </section>
      {summary.isError && <p className="mt-4 text-sm text-red-600" role="alert">Could not reach the LotLens server.</p>}
      <LateCarList />
    </Page>
  );
}

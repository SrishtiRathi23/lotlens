import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Info, LockKeyhole, Pencil, RefreshCcw, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AskPanel } from "../components/AskPanel";
import { DiffBanner } from "../components/DiffBanner";
import { EditDrawer } from "../components/EditDrawer";
import { ListingCard, PhotoCard, PriceCard } from "../components/EvidenceCard";
import { ExplainProvider, PartMarker } from "../components/ExplainOverlay";
import { FixCard } from "../components/FixCard";
import { KpiTile } from "../components/KpiTile";
import { Page } from "../components/Layout";
import { ProvenanceBox } from "../components/ProvenanceBox";
import { SimBadge } from "../components/SimBadge";
import { StepStair } from "../components/StepStair";
import { TimelineRail } from "../components/TimelineRail";
import { VerdictBar } from "../components/VerdictBar";
import { api, ApiError } from "../lib/api";
import { carName, fmtInt, fmtMoney } from "../lib/format";
import { isSimulated } from "../lib/status";
import type { DiffItem } from "../lib/types";

const STATUS_BADGE: Record<string, { text: (x: number) => string; cls: string }> = {
  late: { text: (x) => `LATE CAR · +${x} days`, cls: "bg-red-600 text-white" },
  at_risk: { text: () => "AT RISK · a step is failing", cls: "bg-amber-500 text-ink" },
  on_track: { text: () => "ON TRACK", cls: "bg-green-700 text-white" },
  sold: { text: () => "SOLD", cls: "bg-ink-3 text-white" },
  unknown: { text: () => "STATUS UNKNOWN", cls: "bg-ink-3 text-white" },
};

export default function Car() {
  const { stockId = "" } = useParams();
  const [drawer, setDrawer] = useState(false);
  const [explain, setExplain] = useState(false);
  const [diff, setDiff] = useState<DiffItem[] | null>(null);
  const q = useQuery({ queryKey: ["car", stockId], queryFn: () => api.car(stockId), retry: (n, e) => !(e instanceof ApiError && e.status === 404) && n < 2 });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, staleTime: 60_000 });
  const summary = useQuery({ queryKey: ["summary"], queryFn: api.summary, staleTime: 60_000 });

  if (q.isLoading) return <Page><div className="space-y-4">{[200, 120, 260, 180].map((h, i) => <div key={i} className="card animate-pulse" style={{ height: h }} />)}</div></Page>;
  if (q.isError || !q.data) {
    const nf = q.error instanceof ApiError && q.error.status === 404;
    return (
      <Page>
        <div className="card p-10 text-center">
          <p className="font-semibold">{nf ? `There is no car #${stockId} on the Demo Motors lot.` : "Could not load this car."}</p>
          <Link to="/" className="btn btn-ghost mt-4 no-underline">Back to the lot</Link>
        </div>
      </Page>
    );
  }
  const car = q.data;
  const d = car.diagnosis;
  const badge = STATUS_BADGE[d.status] || STATUS_BADGE.unknown;
  const visibleFixes = car.fixes;

  return (
    <Page>
      <ExplainProvider on={explain}>
        <Link to="/" className="inline-flex items-center gap-1 text-sm font-semibold no-underline mb-3"><ArrowLeft size={15} aria-hidden />Late-car list</Link>
        <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_320px] gap-6 items-start">
          <div className="space-y-6 min-w-0">
            <DiffBanner items={diff} onClose={() => setDiff(null)} />

            {/* 1. header + KPIs */}
            <section className="card p-5" aria-labelledby="car-title">
              <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h1 id="car-title" className="text-xl">#{car.stock_id} · {carName(d.car)}</h1>
                    <span className={`chip font-semibold ${badge.cls}`}>{badge.text(d.extra_days)}</span>
                    {car.edited && <span className="chip bg-amber-50 text-amber-800">Edited in this demo</span>}
                  </div>
                  <p className="text-sm text-ink-2 mt-1">
                    {fmtMoney(car.listing.price)} asking · {fmtInt(d.car.mileage)} miles{d.car.drivetrain ? ` · ${d.car.drivetrain}` : ""}{d.car.colour ? ` · ${d.car.colour}` : ""} · VIN {d.car.vin || "–"}
                  </p>
                  {d.pinned_fields.length > 0 && (
                    <p className="text-xs text-ink-2 mt-1 inline-flex items-center gap-1" title={d.pinned_fields.join(", ")}>
                      <LockKeyhole size={12} aria-hidden />Stage 2 deck example: the shopper numbers are pinned to the deck ({d.pinned_fields.length} fields)
                      {isSimulated(car.simulated_fields, "listing.price") ? ", and the mileage, price, description and photos are the team's demo listing." : "."}
                    </p>
                  )}
                </div>
              </div>
              <PartMarker n={1} title="How late is it, and what does it cost?" />
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <KpiTile label="Days on lot" value={d.age_days} simulated />
                <KpiTile label="Expected (similar cars)" value={d.expected_days} simulated sub="Survival model" />
                <KpiTile label="Extra days" value={d.extra_days} tone={d.extra_days > 0 ? "red" : "ink"} simulated />
                <KpiTile label="Cost of extra days" value={d.cost_of_extra_days} format={(n) => fmtMoney(n)} tone={d.extra_days > 0 ? "red" : "ink"}
                  simulated sub={`$${summary.data?.holding_cost_per_day ?? 40} a day holding cost`} />
              </div>
            </section>

            {/* 2. timeline + journey */}
            <section className="card p-5" aria-labelledby="journey-title">
              <PartMarker n={2} title="Where the days went, and where buyers drop off" />
              <span id="journey-title" className="sr-only">Timeline and journey steps</span>
              <TimelineRail d={d} />
              <div className="mt-6 flex items-center justify-between">
                <h3 className="text-sm font-semibold">Buyer journey vs similar cars{d.peer_group.n ? ` (${fmtInt(d.peer_group.n)} cars, match level ${d.peer_group.level})` : ""}</h3>
                <SimBadge />
              </div>
              <StepStair steps={d.steps} mainStep={d.verdict.main_step} />
            </section>

            {/* 3. verdict */}
            <section aria-label="Verdict">
              <PartMarker n={3} title="Verdict" />
              <VerdictBar d={d} />
            </section>

            {/* 4. evidence */}
            <section aria-label="Evidence">
              <PartMarker n={4} title="Evidence: listing, photos, price" />
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-stretch">
                <ListingCard car={car} />
                <PhotoCard car={car} />
                <PriceCard car={car} />
              </div>
              <p className="text-xs text-ink-2 mt-2">Timing: {d.evidence.timing.reason}</p>
            </section>

            {/* 5. fixes */}
            <section aria-label="Drafted fixes">
              <PartMarker n={5} title="Drafted fixes (a person approves each one)" />
              {visibleFixes.length === 0
                ? <div className="card p-5 text-sm text-ink-2">No fix is drafted: {d.verdict.main_step === null ? "LotLens found no failing step or weak evidence to act on." : "nothing in the evidence points to a listing or team action."}</div>
                : <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">{visibleFixes.map((f) => <FixCard key={`${f.fix_id}-${f.status}-${f.draft_text.length}`} fix={f} stockId={car.stock_id} />)}</div>}
            </section>

            {/* 6. guardrails */}
            <section aria-label="Guardrails">
              <PartMarker n={6} title="Guardrails" />
              <div className="card p-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
                <span className="inline-flex items-center gap-2 font-semibold"><ShieldCheck size={16} className="text-green-700" aria-hidden />Price unchanged</span>
                <span className="inline-flex items-center gap-2 font-semibold"><RefreshCcw size={16} className="text-green-700" aria-hidden />Re-checks views and leads in 7 days</span>
                <span className="text-ink-2 text-xs ml-auto">Never sets the price · every claim shows its evidence · a person approves every fix · simulated data is labelled</span>
              </div>
            </section>
          </div>

          {/* right sticky column */}
          {/* capped at the viewport and scrollable, so the Ask panel stays reachable on 800-900 px tall screens */}
          <aside className="space-y-4 xl:sticky xl:top-20 xl:self-start xl:max-h-[calc(100vh-6rem)] xl:overflow-y-auto xl:p-1 xl:-m-1">

            <div className="card p-4 space-y-3">
              <button className="btn btn-primary w-full" onClick={() => setDrawer(true)}><Pencil size={15} aria-hidden />Edit listing</button>
              <button className={`btn w-full ${explain ? "bg-amber-50 text-amber-800 border border-amber-500" : "btn-ghost"}`} aria-pressed={explain} onClick={() => setExplain(!explain)}>
                <Info size={15} aria-hidden />{explain ? "Hide explanations" : "Explain this screen"}
              </button>
            </div>
            <ProvenanceBox car={car} />
            <AskPanel stockId={car.stock_id} />
          </aside>
        </div>
        <EditDrawer car={car} asOf={health.data?.data_as_of || d.computed_at.slice(0, 10)} open={drawer} onClose={() => setDrawer(false)} onDiff={setDiff} />
      </ExplainProvider>
    </Page>
  );
}

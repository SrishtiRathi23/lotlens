import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { carName, fmtMoney } from "../lib/format";
import { STEP_QUESTIONS } from "../lib/status";
import type { CarListItem } from "../lib/types";
import { SimBadge } from "./SimBadge";
import { StepChip } from "./StepChip";
import { Tilt } from "./Tilt";

const AGE_BANDS = ["0-15", "16-30", "31-45", "45+"];
const PAGE = 40;

function Toggle({ on, onClick, children, label }: { on: boolean; onClick: () => void; children: React.ReactNode; label?: string }) {
  return (
    <button type="button" aria-pressed={on} aria-label={label} onClick={onClick}
      className={`chip border transition-colors ${on ? "bg-ink text-white border-ink" : "bg-white text-ink-2 border-line hover:bg-raised"}`}>
      {children}
    </button>
  );
}

/** Age vs expected mini bar: expected marker, extra days in red (late) or amber (at risk). */
function AgeBar({ c }: { c: CarListItem }) {
  const exp = c.expected_days ?? 0;
  const span = Math.max(c.age_days, exp, 1) * 1.1;
  const within = Math.min(c.age_days, exp || c.age_days);
  return (
    <div className="w-40" aria-label={`${c.age_days} days on lot, expected ${exp}`}>
      <div className="relative h-2.5 rounded-full bg-line overflow-hidden">
        <div className="absolute inset-y-0 left-0 bg-ink-3/60" style={{ width: `${(within / span) * 100}%` }} />
        {c.extra_days > 0 && (
          <div className={`absolute inset-y-0 ${c.status === "late" ? "bg-red-600" : "bg-amber-500"}`}
            style={{ left: `${(exp / span) * 100}%`, width: `${(c.extra_days / span) * 100}%` }} />
        )}
        {c.expected_days !== null && <div className="absolute -top-0.5 -bottom-0.5 w-0.5 bg-ink" style={{ left: `${(exp / span) * 100}%` }} />}
      </div>
      <div className="mt-1 text-[11px] text-ink-2">
        <span className="num text-ink text-xs">{c.age_days}</span> vs {exp} days
        {c.extra_days > 0
          ? <span className={`ml-1 font-semibold ${c.status === "late" ? "text-red-600" : "text-amber-800"}`}>+{c.extra_days}</span>
          : <span className="ml-1 font-semibold text-amber-800">at risk</span>}
      </div>
    </div>
  );
}

function ConfidenceDot({ label }: { label: string }) {
  const colour = label === "High" ? "#1F6F4A" : label === "Medium" ? "#E39B12" : "#C8372D";
  return <span className="inline-flex items-center gap-1.5 text-xs text-ink-2"><span className="h-2.5 w-2.5 rounded-full" style={{ background: colour }} aria-hidden />{label}</span>;
}

export function LateCarList() {
  const [step, setStep] = useState<number | null>(null);
  const [band, setBand] = useState<string | null>(null);
  const [nee, setNee] = useState(false);
  const [sort, setSort] = useState("cost");
  const [search, setSearch] = useState("");
  const [shown, setShown] = useState(PAGE);
  const q = useQuery({
    queryKey: ["cars", step, band, nee, sort],
    queryFn: () => api.cars({ status: "flagged", step, age_band: band, evidence: nee ? "insufficient" : null, sort, limit: 2000 }),
    placeholderData: (prev) => prev,
  });

  const items = useMemo(() => {
    const all = q.data?.items || [];
    const s = search.trim().toLowerCase().replace(/^#/, "");
    if (!s) return all;
    return all.filter((c) => c.stock_id.toLowerCase().includes(s) || (c.vin || "").toLowerCase().includes(s));
  }, [q.data, search]);

  function reset() { setStep(null); setBand(null); setNee(false); setSearch(""); setShown(PAGE); }

  return (
    <section aria-labelledby="list-title" className="mt-10">
      <div className="flex flex-wrap items-end justify-between gap-3 mb-3">
        <div>
          <h2 id="list-title" className="text-xl">Late-car list</h2>
          <p className="text-sm text-ink-2">Late and at-risk cars, ranked by the cost of their extra days. {q.data ? `${items.length} of ${q.data.total} shown by filter.` : ""}</p>
        </div>
        <SimBadge title="Status, expected days, steps and confidence come from the simulated shopper history." />
      </div>

      <div className="card p-3 flex flex-col gap-3 mb-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="label mr-1">Failing step</span>
          {[1, 2, 3, 4, 5].map((n) => (
            <Toggle key={n} on={step === n} onClick={() => { setStep(step === n ? null : n); setNee(false); setShown(PAGE); }} label={`Step ${n} ${STEP_QUESTIONS[n]}`}>
              <span className="num">{n}</span> {STEP_QUESTIONS[n]}
            </Toggle>
          ))}
          <Toggle on={nee} onClick={() => { setNee(!nee); setStep(null); setShown(PAGE); }}>Not enough evidence</Toggle>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="label mr-1">Age</span>
          {AGE_BANDS.map((b) => <Toggle key={b} on={band === b} onClick={() => { setBand(band === b ? null : b); setShown(PAGE); }}>{b.replace("-", "–")} days</Toggle>)}
          <div className="ml-auto flex items-center gap-2">
            <label className="relative">
              <span className="sr-only">Search by stock number or VIN</span>
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" aria-hidden />
              <input value={search} onChange={(e) => { setSearch(e.target.value); setShown(PAGE); }} placeholder="Stock # or VIN"
                className="rounded-tile border border-line bg-white pl-8 pr-3 py-1.5 text-sm w-48" />
            </label>
            <label className="text-sm text-ink-2 flex items-center gap-1.5">Sort
              <select value={sort} onChange={(e) => setSort(e.target.value)} className="rounded-tile border border-line bg-white px-2 py-1.5 text-sm text-ink">
                <option value="cost">Cost of extra days</option>
                <option value="age">Age</option>
                <option value="confidence">Confidence</option>
              </select>
            </label>
          </div>
        </div>
      </div>

      {q.isError && <div className="card p-6 text-sm text-red-600" role="alert">Could not load the list. Is the LotLens server running?</div>}
      {q.isLoading && <div className="space-y-2">{Array.from({ length: 6 }).map((_, i) => <div key={i} className="tile h-[72px] animate-pulse" />)}</div>}
      {q.data && items.length === 0 && (
        <div className="card p-10 text-center">
          <p className="text-ink font-semibold">No late cars match these filters.</p>
          <button className="mt-3 btn btn-ghost" onClick={reset}>Clear filters</button>
        </div>
      )}
      <ol className="space-y-2">
        {items.slice(0, shown).map((c) => (
          <li key={c.stock_id}>
            <Tilt max={2} className="tile hover:bg-raised">
              <Link to={`/car/${c.stock_id}`} className="no-underline text-ink grid grid-cols-[88px_minmax(0,1.4fr)_170px_minmax(0,1.6fr)_90px_96px_20px] items-center gap-4 px-4 py-3">
                <span className="num text-base">#{c.stock_id}{c.is_hero && <span className="block text-[10px] font-sans font-semibold text-amber-800">DEMO CAR</span>}</span>
                <span className="min-w-0">
                  <span className="block font-semibold truncate">{carName(c)}</span>
                  <span className="block text-xs text-ink-2">{fmtMoney(c.price)}{c.status === "at_risk" ? " · At risk" : " · Late"}</span>
                </span>
                <AgeBar c={c} />
                <span className="min-w-0 flex items-center gap-2">
                  {c.verdict_label === "Not enough evidence"
                    ? <span className="chip bg-canvas text-ink-2 border border-line">Not enough evidence</span>
                    : <StepChip step={c.main_step} />}
                  <span className="text-sm text-ink-2 truncate" title={c.headline || ""}>{c.headline}</span>
                </span>
                <ConfidenceDot label={c.confidence_label} />
                <span className="text-right">
                  <span className="num block text-base">{fmtMoney(c.cost_of_extra_days)}</span>
                  <span className="text-[11px] text-ink-2">extra days cost</span>
                </span>
                <ChevronRight size={16} className="text-ink-3" aria-hidden />
              </Link>
            </Tilt>
          </li>
        ))}
      </ol>
      {items.length > shown && (
        <div className="mt-4 text-center">
          <button className="btn btn-ghost" onClick={() => setShown(shown + PAGE)}>Show {Math.min(PAGE, items.length - shown)} more</button>
        </div>
      )}
    </section>
  );
}

import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Page } from "../components/Layout";
import { SimBadge } from "../components/SimBadge";
import { api, ApiError } from "../lib/api";
import { fmtInt, fmtRate } from "../lib/format";

// Chart palette from PRD 10.1 (no blue, indigo, violet or purple).
const C = { brand: "#1F6F4A", copper: "#B5652B", olive: "#7A8A3A", sand: "#C9B48A", ink2: "#5C5850", line: "#E4E0D8", amber: "#E39B12", red: "#C8372D" };
const MODEL_COLOURS: Record<string, string> = {
  flat_45_day_rule: C.sand, linear_regression_sold_only: C.copper, lightgbm_sold_only: C.olive, survival_weibull_aft: C.brand,
};
const axis = { stroke: C.ink2, fontSize: 12 };

function Section({ title, children, sub, simulated = true }: { title: string; children: React.ReactNode; sub?: string; simulated?: boolean }) {
  return (
    <section className="card p-5">
      <div className="flex flex-wrap items-start justify-between gap-2 mb-3">
        <div><h2 className="text-lg">{title}</h2>{sub && <p className="text-sm text-ink-2 max-w-3xl">{sub}</p>}</div>
        {simulated && <SimBadge label="Simulated history" />}
      </div>
      {children}
    </section>
  );
}

function Big({ value, label, tone = "ink" }: { value: string; label: string; tone?: "ink" | "green" | "red" }) {
  const cls = { ink: "text-ink", green: "text-green-700", red: "text-red-600" }[tone];
  return <div className="tile p-4"><div className={`num text-xl ${cls}`}>{value}</div><div className="text-xs text-ink-2">{label}</div></div>;
}

/** Amber-scale heatmap: planted step (rows) x diagnosed main step (columns). */
function Confusion({ matrix }: { matrix: Record<string, Record<string, number>> }) {
  const rows = Object.keys(matrix);
  const cols = ["step_1", "step_2", "step_3", "step_4", "step_5", "none"];
  const max = Math.max(1, ...rows.flatMap((r) => cols.map((c) => matrix[r][c] || 0)));
  const name = (k: string) => (k === "none" ? "None" : `Step ${k.split("_")[1]}`);
  return (
    <div className="overflow-x-auto">
      <table className="text-sm border-separate" style={{ borderSpacing: 4 }}>
        <caption className="text-left text-xs text-ink-2 pb-1">Rows: planted fault's step. Columns: main step LotLens named.</caption>
        <thead><tr><th />{cols.map((c) => <th key={c} className="text-xs font-medium text-ink-2 px-2">{name(c)}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r}>
              <th className="text-xs font-medium text-ink-2 text-right pr-2">{name(r)}</th>
              {cols.map((c) => {
                const v = matrix[r][c] || 0;
                const t = v / max;
                const diag = c === r;
                return (
                  <td key={c} className={`num text-center w-16 h-11 rounded-md ${diag ? "ring-2 ring-ink" : ""}`}
                    style={{ background: v ? `rgba(227,155,18,${0.12 + 0.88 * t})` : "#F4F3EF", color: t > 0.55 ? "#1D1C1A" : "#5C5850" }}>
                    {v}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Evaluation() {
  const q = useQuery({ queryKey: ["evaluation"], queryFn: api.evaluation, retry: false });
  if (q.isLoading) return <Page><div className="card h-64 animate-pulse" /></Page>;
  if (q.isError || !q.data) {
    return <Page><div className="card p-8"><p className="font-semibold">Evaluation results are not available.</p>
      <p className="text-sm text-ink-2 mt-1">{q.error instanceof ApiError && q.error.status === 404 ? "Run make eval to produce docs/evaluation_results.json." : "Could not reach the LotLens server."}</p></div></Page>;
  }
  const r = q.data;
  const models = (r.models?.models || []) as { name: string; label: string; c_index: number; mae_days_sold: number }[];
  const ec = r.early_catch || {};
  const earlyRows = [
    { key: "lotlens", fill: C.brand }, { key: "survival_late_flag_only", fill: C.olive },
    { key: "linear_regression_late_flag", fill: C.copper }, { key: "flat_45_day_rule", fill: C.sand },
  ].filter((x) => ec[x.key]).map((x) => ({ label: ec[x.key].label, rate: Math.round((ec[x.key].rate ?? 0) * 1000) / 10, fill: x.fill }));
  const pf = r.planted_faults || {};
  const hon = r.honesty || {};
  const prov = r.provenance || {};
  const calib = (r.models?.calibration || []) as { decile: number; predicted_median: number; actual_median_km: number | null }[];

  return (
    <Page>
      <div className="mb-6">
        <h1 className="text-2xl">Evaluation</h1>
        <p className="text-sm text-ink-2 mt-1 max-w-3xl">Every number on this page is read from <code>docs/evaluation_results.json</code>, written by <code>ml/evaluate.py</code> (run {r.generated_at}). Shopper behaviour is simulated with known causes so the diagnosis can be scored; real-world lift needs a dealer pilot.</p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
        <Big value={(models.find((m) => m.name === r.models?.best_c_index_model)?.c_index ?? 0).toFixed(3)} label={`Best C-index: ${models.find((m) => m.name === r.models?.best_c_index_model)?.label ?? "–"}`} tone="green" />
        <Big value={fmtRate(ec.lotlens?.rate)} label={`Late cars caught by day 15 (45-day rule: ${fmtRate(ec.flat_45_day_rule?.rate)})`} tone="green" />
        <Big value={fmtRate(pf.accuracy)} label={`Planted faults: correct main step (n = ${fmtInt(pf.n)}, target 80%)`} />
        <Big value={fmtRate(hon.rate)} label={`Honesty test: "Not enough evidence" when data is deleted (target 100%)`} tone={hon.rate === 1 ? "green" : "red"} />
      </div>

      <div className="space-y-6">
        <Section title="Data: what is real, what is simulated" simulated={false}
          sub={`${prov.source === "open" ? "Open data (cars.com snapshot)" : prov.source === "kaggle" ? "Kaggle CarGurus dataset" : prov.source ?? ""} · ${prov.region ?? ""} · ${fmtInt(prov.cars?.current)} recent cars (the test set; some sold, the rest on the lot) + ${fmtInt(prov.cars?.history)} in the sales history · ${fmtInt(prov.market_listings)} market listings · VIN decoded for ${fmtRate(prov.vin_decoded_share)}`}>
          <div className="grid md:grid-cols-2 gap-4 text-sm">
            <div><div className="label mb-1">Real</div><ul className="list-disc pl-5 space-y-1 text-ink-2">{(prov.real || []).map((x: string) => <li key={x}>{x}</li>)}</ul></div>
            <div><div className="label mb-1">Simulated (seeded, labelled in the app)</div><ul className="list-disc pl-5 space-y-1 text-ink-2">{(prov.simulated || []).map((x: string) => <li key={x}>{x}</li>)}</ul></div>
          </div>
        </Section>

        <Section title="Expected days: survival model vs baselines" sub={`Train on the older 80% of cars by purchase date, test on the newer 20% (split ${r.models?.split?.cutoff}; ${fmtInt(r.models?.split?.test_n)} test cars, ${fmtInt(r.models?.split?.test_censored_n)} still unsold). C-index: 0.5 = no better than chance.`}>
          <div className="grid lg:grid-cols-[3fr_2fr] gap-6 items-center">
            <div className="h-64">
              <ResponsiveContainer>
                <BarChart data={models} layout="vertical" margin={{ left: 10, right: 40 }}>
                  <CartesianGrid horizontal={false} stroke={C.line} />
                  <XAxis type="number" domain={[0.45, "auto"]} tick={axis} stroke={C.line} tickFormatter={(v) => Number(v).toFixed(2)} />
                  <YAxis type="category" dataKey="label" width={210} tick={axis} stroke={C.line} />
                  <Tooltip cursor={{ fill: "rgba(201,180,138,.15)" }} formatter={(v: number) => v.toFixed(3)} />
                  <Bar dataKey="c_index" name="C-index" radius={[0, 6, 6, 0]} isAnimationActive={false}>
                    {models.map((m) => <Cell key={m.name} fill={MODEL_COLOURS[m.name] || C.sand} />)}
                    <LabelList dataKey="c_index" position="right" formatter={(v: number) => v.toFixed(3)} style={{ fill: "#1D1C1A", fontSize: 12, fontWeight: 600 }} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <table className="text-sm w-full">
              <thead><tr className="text-xs text-ink-2"><th className="text-left font-medium py-1">Model</th><th className="text-right font-medium">C-index</th><th className="text-right font-medium">MAE (sold, days)</th></tr></thead>
              <tbody>{models.map((m) => (
                <tr key={m.name} className="border-t border-line"><td className="py-1.5 pr-2">{m.label}</td><td className="text-right num">{m.c_index.toFixed(3)}</td><td className="text-right num">{m.mae_days_sold.toFixed(1)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <p className="text-xs text-ink-2 mt-3">MAE is measured on sold test cars only, where sold-only models have the advantage; the survival model also learns from cars that have not sold yet, which is why it ranks cars better.</p>
        </Section>

        <Section title="Early catch: flagged by day 15" sub={ec.definition}>
          <div className="h-56">
            <ResponsiveContainer>
              <BarChart data={earlyRows} layout="vertical" margin={{ left: 10, right: 50 }}>
                <CartesianGrid horizontal={false} stroke={C.line} />
                <XAxis type="number" domain={[0, 100]} tick={axis} stroke={C.line} unit="%" />
                <YAxis type="category" dataKey="label" width={300} tick={axis} stroke={C.line} />
                <Tooltip cursor={{ fill: "rgba(201,180,138,.15)" }} formatter={(v: number) => `${v}%`} />
                <Bar dataKey="rate" name="Caught by day 15" radius={[0, 6, 6, 0]} isAnimationActive={false}>
                  {earlyRows.map((x) => <Cell key={x.label} fill={x.fill} />)}
                  <LabelList dataKey="rate" position="right" formatter={(v: number) => `${v}%`} style={{ fill: "#1D1C1A", fontSize: 12, fontWeight: 600 }} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="text-xs text-ink-2">{fmtInt(ec.n_cars)} late test cars. False alarms: {fmtRate(ec.false_alarms?.rate)} of {fmtInt(ec.false_alarms?.n_cars)} cars that sold on time were flagged by day 15.</p>
        </Section>

        <Section title="Planted-fault test" sub={pf.definition}>
          <div className="grid lg:grid-cols-[auto_1fr] gap-6 items-start">
            <Confusion matrix={pf.confusion_matrix || {}} />
            <div className="space-y-3">
              <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
                <Big value={fmtRate(pf.accuracy)} label="Correct main step (target 80%)" />
                <Big value={fmtRate(pf.precision_when_named)} label={`Right step when a step is named (n = ${fmtInt(pf.named_n)})`} />
                <Big value={fmtRate(pf.named_in_verdict)} label="Planted step named (main or secondary)" />
                <Big value={fmtRate(pf.evidence_agreement?.rate)} label="Evidence card agrees (target 85%)" />
              </div>
              <table className="text-sm w-full">
                <thead><tr className="text-xs text-ink-2"><th className="text-left font-medium py-1">Planted fault</th><th className="text-right font-medium">Step</th><th className="text-right font-medium">Cars</th><th className="text-right font-medium">Correct</th></tr></thead>
                <tbody>{Object.entries(pf.per_fault || {}).map(([k, v]: [string, any]) => (
                  <tr key={k} className="border-t border-line"><td className="py-1.5">{v.action}</td><td className="text-right num">{v.step}</td><td className="text-right num">{fmtInt(v.n)}</td><td className="text-right num">{fmtRate(v.accuracy)}</td></tr>
                ))}</tbody>
              </table>
              {pf.by_confidence && (
                <p className="text-xs text-ink-2">Accuracy by confidence: {Object.entries(pf.by_confidence).map(([k, v]: [string, any]) => `${k} ${fmtRate(v.accuracy)} (n = ${v.n})`).join(" · ")}</p>
              )}
              {pf.note && <p className="text-xs text-ink-2 leading-relaxed">{pf.note}</p>}
            </div>
          </div>
        </Section>

        <div className="grid lg:grid-cols-2 gap-6">
          <Section title="Honesty test" sub={hon.definition}>
            <table className="text-sm w-full">
              <tbody>{Object.entries(hon.variants || {}).map(([k, v]: [string, any]) => (
                <tr key={k} className="border-t border-line"><td className="py-1.5">{k.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase())}</td><td className="text-right num">{fmtInt(v.passed)} / {fmtInt(v.n)}</td><td className="text-right num">{fmtRate(v.rate)}</td></tr>
              ))}</tbody>
            </table>
          </Section>
          <Section title="No-price guarantee and grounding" simulated={false} sub="Scans of every API response and every drafted description.">
            <ul className="text-sm space-y-2">
              <li><span className="num">{fmtInt(r.no_price?.violations)}</span> price recommendations found in {fmtInt(r.no_price?.responses_scanned)} API responses and {fmtInt(r.no_price?.drafts_scanned)} drafts.</li>
              <li><span className="num">{fmtRate(r.grounding?.rate)}</span> of {fmtInt(r.grounding?.n)} description drafts name only real features (after the post-check).</li>
              {r.grounding?.note && <li className="text-xs text-ink-2">{r.grounding.note}</li>}
            </ul>
          </Section>
        </div>

        <Section title="Calibration: predicted vs actual median days" sub="Test cars grouped by predicted-days decile; actual medians use Kaplan–Meier so unsold cars count.">
          <div className="h-64">
            <ResponsiveContainer>
              <LineChart data={calib} margin={{ left: 0, right: 20, top: 10 }}>
                <CartesianGrid stroke={C.line} />
                <XAxis dataKey="decile" tick={axis} stroke={C.line} label={{ value: "Predicted-days decile", position: "insideBottom", offset: -2, fill: C.ink2, fontSize: 12 }} height={40} />
                <YAxis tick={axis} stroke={C.line} unit=" d" />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line type="monotone" dataKey="predicted_median" name="Predicted median" stroke={C.brand} strokeWidth={2} dot={{ r: 3, fill: C.brand }} isAnimationActive={false} />
                <Line type="monotone" dataKey="actual_median_km" name="Actual median (KM)" stroke={C.copper} strokeWidth={2} dot={{ r: 3, fill: C.copper }} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Section>
      </div>
    </Page>
  );
}

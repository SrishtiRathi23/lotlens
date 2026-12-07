import { Database, FlaskConical } from "lucide-react";
import type { CarDetail } from "../lib/types";

/** What is real and what is simulated for this car (PRD 6 and 10.3). */
export function ProvenanceBox({ car }: { car: CarDetail }) {
  const p = car.provenance;
  return (
    <section className="card p-4 text-sm" aria-labelledby="prov-title">
      <h3 id="prov-title" className="text-sm font-semibold mb-2">Where this data comes from</h3>
      <div className="label flex items-center gap-1.5 mb-1"><Database size={12} aria-hidden />Real</div>
      <ul className="list-disc pl-5 space-y-0.5 text-ink-2 mb-3">{p.real.map((r) => <li key={r}>{r}</li>)}</ul>
      <div className="label flex items-center gap-1.5 mb-1"><FlaskConical size={12} aria-hidden />Simulated</div>
      <ul className="list-disc pl-5 space-y-0.5 text-ink-2">{p.simulated.map((r) => <li key={r}>{r}</li>)}</ul>
      <p className="text-xs text-ink-3 mt-3">{p.dealer}{p.region ? ` · ${p.region}` : ""}{p.source === "open" ? " · source: cars.com open data" : p.source === "kaggle" ? " · source: Kaggle CarGurus dataset" : p.source ? ` · source: ${p.source}` : ""}</p>
      {car.vin_decode.available && car.vin_decode.fields && (
        <details className="mt-3">
          <summary className="cursor-pointer text-xs font-semibold text-green-700">VIN decode (NHTSA vPIC)</summary>
          <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
            {Object.entries(car.vin_decode.fields).map(([k, v]) => (
              <div key={k} className="contents"><dt className="text-ink-2">{k}</dt><dd className="text-ink truncate">{v}</dd></div>
            ))}
          </dl>
        </details>
      )}
    </section>
  );
}

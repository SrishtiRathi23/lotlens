import { ArrowRight, Eye, Hand, MousePointerClick, PhoneCall, Store, ShieldCheck } from "lucide-react";
import { Page } from "../components/Layout";

const STEPS = [
  { n: 1, q: "Live?", icon: Store, what: "Days from purchase to a live listing (repair + photos)", owner: "Service and photo teams" },
  { n: 2, q: "Seen?", icon: Eye, what: "Search views per live day", owner: "Pricing and merchandising" },
  { n: 3, q: "Clicked?", icon: MousePointerClick, what: "Listing views ÷ search views", owner: "Photo team (main photo)" },
  { n: 4, q: "Reached out?", icon: PhoneCall, what: "Leads ÷ listing views", owner: "Listing and photo teams" },
  { n: 5, q: "Closed?", icon: Hand, what: "Test drives ÷ leads", owner: "Lead team (BDC)" },
];

function Box({ title, lines, tone = "white" }: { title: string; lines: string[]; tone?: "white" | "asphalt" | "sand" }) {
  const cls = tone === "asphalt" ? "bg-asphalt text-white" : tone === "sand" ? "bg-[rgba(201,180,138,.25)] text-ink" : "bg-white text-ink";
  return (
    <div className={`rounded-card p-4 shadow-elev-1 border border-line ${cls}`}>
      <div className="font-display font-semibold mb-1">{title}</div>
      <ul className={`text-xs space-y-0.5 ${tone === "asphalt" ? "text-white/75" : "text-ink-2"}`}>{lines.map((l) => <li key={l}>{l}</li>)}</ul>
    </div>
  );
}

export default function How() {
  return (
    <Page>
      <h1 className="text-2xl">How LotLens works</h1>
      <p className="text-ink-2 mt-1 max-w-3xl">One loop per late car: <strong className="text-ink">Explain → Fix → Verify</strong>. Explain before you discount.</p>

      <section className="mt-8">
        <h2 className="text-lg mb-3">Follow the buyer: five journey steps</h2>
        <ol className="grid grid-cols-1 md:grid-cols-5 gap-3">
          {STEPS.map((s) => (
            <li key={s.n} className="card p-4" style={{ transform: `translateY(${-s.n * 4}px)` }}>
              <div className="flex items-center gap-2"><span className="num text-xl">{s.n}</span><s.icon size={18} className="text-green-700" aria-hidden /></div>
              <div className="font-display font-semibold mt-1">{s.q}</div>
              <p className="text-xs text-ink-2 mt-1">{s.what}</p>
              <p className="text-xs text-ink-3 mt-2">Owner: {s.owner}</p>
            </li>
          ))}
        </ol>
        <div className="card-raised mt-4 p-5 bg-asphalt text-white" style={{ background: "#2B2A27" }}>
          <p className="font-display text-lg">The main problem is the <span className="text-amber-500">earliest step still failing today</span>.</p>
          <p className="text-sm text-white/75 mt-1">A step that was only slow in the past, like a late listing, is a secondary issue. Order matters: nobody contacts a dealer about a car they never saw. Each step compares the car with similar cars over its live days only; it fails when the ratio is below 0.60 and the test is significant (p &lt; 0.05), and is weak between 0.60 and 0.80. Too little data means “Not enough evidence”, never a guess.</p>
        </div>
      </section>

      <section className="mt-10">
        <h2 className="text-lg mb-3">Architecture</h2>
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_auto_1fr_auto_1fr_auto_1fr] gap-3 items-center">
          <Box tone="sand" title="Sources" lines={["Real listings (cars.com, Chicago metro)", "Real descriptions for length comparables", "NHTSA vPIC VIN decode (real)", "Seeded simulator (shopper history)"]} />
          <ArrowRight className="mx-auto text-ink-3 rotate-90 lg:rotate-0" aria-hidden />
          <Box title="Offline build (ml/)" lines={["build_dataset → simulate", "train: survival model + 3 baselines", "export → lotlens_app.db", "evaluate → results.json"]} />
          <ArrowRight className="mx-auto text-ink-3 rotate-90 lg:rotate-0" aria-hidden />
          <Box tone="asphalt" title="Backend (FastAPI)" lines={["Diagnoser: days + 5 steps", "Evidence: listing, photos, price", "Fix drafts + post-check", "Gemini optional, cached; template fallback"]} />
          <ArrowRight className="mx-auto text-ink-3 rotate-90 lg:rotate-0" aria-hidden />
          <Box title="Frontend (React)" lines={["Lot overview: 3D + KPIs", "Late-car list", "Diagnosis card + edit drawer", "Evaluation page"]} />
        </div>
        <p className="text-xs text-ink-2 mt-2">The app only reads lotlens_app.db and evaluation_results.json; it never retrains during the demo. Demo edits go to a temporary copy that Reset restores.</p>
      </section>

      <section className="mt-10">
        <h2 className="text-lg mb-3">Guardrails</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
          {["LotLens never sets, suggests or implies a price. Price position is evidence only.",
            "Every claim shows its evidence: value, value for similar cars, and a one-line reason.",
            "A person approves every fix. Drafts name only features from the VIN decode or options list.",
            "Simulated data carries a flask badge. Car facts and prices are real listings; description text is simulated."].map((g) => (
            <div key={g} className="card p-4 text-sm flex gap-2"><ShieldCheck size={18} className="text-green-700 shrink-0" aria-hidden />{g}</div>
          ))}
        </div>
      </section>
    </Page>
  );
}

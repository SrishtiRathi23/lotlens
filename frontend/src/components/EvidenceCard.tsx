import { useQuery } from "@tanstack/react-query";
import { motion, useReducedMotion } from "framer-motion";
import { Camera, FileText, Tag } from "lucide-react";
import type { ReactNode } from "react";
import { api } from "../lib/api";
import { fmtInt, pricePhrase } from "../lib/format";
import { evidenceLook, isSimulated } from "../lib/status";
import type { CarDetail, Photo } from "../lib/types";
import { PriceStrip } from "./PriceStrip";
import { SimBadge } from "./SimBadge";
import { StatusPill } from "./StatusPill";
import { Tilt } from "./Tilt";

/** Shell shared by the three evidence cards: title, status, value vs peers, one-line reason.
 *  The card flips on the Y axis when its status changes after an edit (PRD 10.2). */
function Shell({ icon, title, status, flipKey, simulated, children }:
  { icon: ReactNode; title: string; status: string; flipKey: string; simulated?: boolean; children: ReactNode }) {
  const reduce = useReducedMotion();
  const look = evidenceLook(status);
  return (
    <motion.div key={flipKey} initial={reduce ? false : { rotateY: 90, opacity: 0 }} animate={{ rotateY: 0, opacity: 1 }}
      transition={{ duration: 0.3, ease: "easeOut" }} style={{ perspective: 900 }} className="h-full">
      <Tilt className="card p-4 h-full flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-ink flex items-center gap-2">{icon}{title}</h3>
          <StatusPill tone={look.tone} label={look.label} size="sm" />
        </div>
        {children}
        {simulated && <div className="mt-auto pt-1"><SimBadge /></div>}
      </Tilt>
    </motion.div>
  );
}

export function ListingCard({ car }: { car: CarDetail }) {
  const e = car.diagnosis.evidence.listing_completeness;
  const listed = new Set(e.features_listed || []);
  return (
    <Shell icon={<FileText size={16} aria-hidden />} title="Listing completeness" status={e.status}
      flipKey={`lc-${e.status}-${e.score}`} simulated={isSimulated(car.simulated_fields, "listing.description")}>
      <div className="flex items-baseline gap-3">
        <span className="num text-xl">{e.score ?? "–"}</span><span className="text-xs text-ink-2">/ 100 score</span>
      </div>
      <div className="text-sm text-ink-2"><span className="num text-ink">{fmtInt(e.words)}</span> words vs <span className="num text-ink">{fmtInt(e.peer_words)}</span> for similar cars</div>
      <div className="flex flex-wrap gap-1.5">
        {car.listing.features.map((f) => listed.has(f)
          ? <span key={f} className="chip bg-green-50 text-green-700">{f}</span>
          : <span key={f} className="chip bg-red-50 text-red-600 line-through decoration-1" title="Real feature (VIN decode or options) not mentioned in the description">{f}</span>)}
        {car.listing.features.length === 0 && <span className="text-xs text-ink-2">No decoded features for this car.</span>}
      </div>
      {e.missing_features.length > 0 && <p className="text-xs text-ink-2">Struck through: real features not in the description.</p>}
      <p className="text-sm text-ink">{e.reason}</p>
    </Shell>
  );
}

export function angleName(a: string, caption?: string | null) {
  if (a === "other" && caption) return caption;
  return a.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

function Thumb({ p, main }: { p: Photo; main: boolean }) {
  const flagged = p.blur === "high" || p.lighting === "dim";
  return (
    <div className={`relative aspect-[4/3] rounded-md overflow-hidden border ${flagged ? "border-amber-500" : "border-line"} bg-raised`}
      title={`${angleName(p.angle, p.caption)}${p.blur === "high" ? " · blurry" : ""}${p.lighting === "dim" ? " · dark" : ""}`}>
      {p.path
        ? <img src={p.path} alt={`${angleName(p.angle, p.caption)} photo`} className="w-full h-full object-cover" loading="lazy" />
        : <div className="w-full h-full" style={{ background: "linear-gradient(160deg,#FBFAF8 0%,#E4E0D8 100%)" }}>
            <Camera size={14} className="absolute top-1.5 right-1.5 text-ink-3" aria-hidden />
          </div>}
      <span className="absolute bottom-0 inset-x-0 bg-white/85 text-[10px] leading-4 px-1 truncate text-ink">
        {main ? "Main · " : ""}{angleName(p.angle, p.caption)}
      </span>
      {flagged && <span className="absolute top-1 left-1 chip bg-amber-50 text-amber-800 px-1.5 text-[10px] leading-4">{p.blur === "high" ? "Blurry" : "Dark"}</span>}
    </div>
  );
}

export function PhotoCard({ car }: { car: CarDetail }) {
  const e = car.diagnosis.evidence.photo_quality;
  const active = car.listing.photos.filter((p) => p.is_active).sort((a, b) => a.position - b.position);
  const shown = active.slice(0, 8);
  return (
    <Shell icon={<Camera size={16} aria-hidden />} title="Photo quality" status={e.status} flipKey={`pq-${e.status}-${e.count}`}
      simulated={isSimulated(car.simulated_fields, "listing.photos.angle")}>
      <div className="text-sm text-ink-2"><span className="num text-xl text-ink">{e.count}</span> photos vs <span className="num text-ink">{fmtInt(e.peer_count)}</span> for similar cars</div>
      <div className="grid grid-cols-4 gap-1.5">
        {shown.map((p, i) => <Thumb key={p.photo_id} p={p} main={i === 0} />)}
        {e.missing_angles.slice(0, Math.max(0, 8 - shown.length) || 4).map((a) => (
          <div key={a} className="aspect-[4/3] rounded-md border-2 border-dashed border-ink-3 flex items-center justify-center text-center p-1">
            <span className="text-[10px] leading-3 text-ink-2">Missing: {angleName(a)}</span>
          </div>
        ))}
      </div>
      {active.length > shown.length && <p className="text-xs text-ink-2">+{active.length - shown.length} more photos online</p>}
      {(e.blurry > 0 || e.dark > 0) && <p className="text-xs text-amber-800">{e.blurry} blurry · {e.dark} dark</p>}
      <p className="text-sm text-ink">{e.reason}</p>
    </Shell>
  );
}

export function PriceCard({ car }: { car: CarDetail }) {
  const e = car.diagnosis.evidence.price_position;
  const q = useQuery({ queryKey: ["peerPrices", car.stock_id, car.listing.price], queryFn: () => api.peerPrices(car.stock_id) });
  return (
    <Shell icon={<Tag size={16} aria-hidden />} title="Price position" status={e.status} flipKey={`pp-${e.status}-${e.pct_vs_peers}`}
      simulated={isSimulated(car.simulated_fields, "listing.price")}>
      <div className="text-sm text-ink-2"><span className="num text-xl text-ink">{e.pct_vs_peers === null ? "–" : `${e.pct_vs_peers > 0 ? "+" : ""}${e.pct_vs_peers.toFixed(1)}%`}</span> {e.pct_vs_peers === null ? "" : pricePhrase(e.pct_vs_peers).replace(/^[\d.]+% /, "")}</div>
      <div className="text-xs text-ink-2">{fmtInt(e.peer_n)} similar listings{e.high_supply ? ` · many similar cars nearby (${fmtInt(e.supply_n)})` : ""}</div>
      {q.data ? <PriceStrip data={q.data} /> : <div className="h-[84px] rounded-md bg-raised animate-pulse" aria-hidden />}
      <p className="text-sm text-ink">{e.reason}</p>
      <p className="text-xs font-semibold text-ink-2">Evidence only. LotLens does not suggest prices.</p>
    </Shell>
  );
}

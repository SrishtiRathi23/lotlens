import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Camera, CameraOff, Loader2, RotateCcw, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../lib/api";
import { featuresInText } from "../lib/features";
import { fmtDate, fmtMoney, wordCount } from "../lib/format";
import type { CarDetail, DiffItem, EditBody } from "../lib/types";
import { angleName } from "./EvidenceCard";

/** Edit-listing drawer (flow C, the jury moment): photos on/off, description, asking price and
 *  listing date, then Re-diagnose. The server re-runs the same diagnoser and returns a diff. */
export function EditDrawer({ car, asOf, open, onClose, onDiff }:
  { car: CarDetail; asOf: string; open: boolean; onClose: () => void; onDiff: (d: DiffItem[]) => void }) {
  const qc = useQueryClient();
  const L = car.listing;
  const [active, setActive] = useState<Set<string>>(new Set());
  const [text, setText] = useState("");
  const [price, setPrice] = useState("");
  const [listedOn, setListedOn] = useState("");
  const panel = useRef<HTMLDivElement>(null);

  // load the current listing every time the drawer opens
  useEffect(() => {
    if (!open) return;
    setActive(new Set(L.photos.filter((p) => p.is_active).map((p) => p.photo_id)));
    setText(L.description || "");
    setPrice(String(L.price));
    setListedOn(L.listed_on || "");
    setTimeout(() => panel.current?.focus(), 50);
  }, [open, L]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const listed = useMemo(() => featuresInText(text, L.feature_synonyms), [text, L.feature_synonyms]);

  const body: EditBody = useMemo(() => {
    const b: EditBody = {};
    const was = L.photos.filter((p) => p.is_active).map((p) => p.photo_id);
    const now = L.photos.filter((p) => active.has(p.photo_id)).map((p) => p.photo_id);
    if (was.join(",") !== now.join(",")) b.photos_active = now;
    if (text.trim() !== (L.description || "").trim()) b.description = text;
    const pn = Number(price);
    if (price !== "" && pn !== L.price) b.price = pn;
    if (listedOn && listedOn !== (L.listed_on || "")) b.listed_on = listedOn;
    return b;
  }, [active, text, price, listedOn, L]);
  const changed = Object.keys(body).length > 0;
  const priceError = price !== "" && (!(Number(price) > 0) || Number(price) > 1_000_000) ? "Enter a price between $1 and $1,000,000." : null;
  const textError = !text.trim() && L.description ? "Description cannot be empty." : null;

  const edit = useMutation({
    mutationFn: () => api.edit(car.stock_id, body),
    onSuccess: (res) => {
      onDiff(res.diff);
      qc.invalidateQueries({ queryKey: ["car", car.stock_id] });
      qc.invalidateQueries({ queryKey: ["cars"] });
      qc.invalidateQueries({ queryKey: ["summary"] });
      onClose();
    },
  });
  const reset = useMutation({
    mutationFn: () => api.reset(car.stock_id),
    onSuccess: () => {
      onDiff([{ kind: "reset", key: "reset", text: "Original listing restored" }]);
      qc.invalidateQueries({ queryKey: ["car", car.stock_id] });
      qc.invalidateQueries({ queryKey: ["cars"] });
      qc.invalidateQueries({ queryKey: ["summary"] });
      onClose();
    },
  });

  function toggle(id: string) {
    setActive((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id); else n.add(id);
      return n;
    });
  }
  const busy = edit.isPending || reset.isPending;
  const err = edit.error || reset.error;

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div className="fixed inset-0 z-40 bg-ink/20" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} aria-hidden />
          <motion.aside ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="edit-title"
            className="fixed right-0 top-0 bottom-0 z-50 w-full max-w-[560px] bg-surface shadow-elev-3 flex flex-col outline-none"
            initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }} transition={{ type: "tween", duration: 0.25, ease: "easeOut" }}>
            <header className="flex items-center justify-between px-5 py-4 border-b border-line">
              <div>
                <h2 id="edit-title" className="text-lg">Edit listing · #{car.stock_id}</h2>
                <p className="text-xs text-ink-2">Demo edits change this copy of the listing only. Reset restores the original.</p>
              </div>
              <button className="p-2 text-ink-2 hover:text-ink" onClick={onClose} aria-label="Close the edit drawer"><X size={18} /></button>
            </header>

            <div className="flex-1 overflow-y-auto px-5 py-4 space-y-6">
              <section>
                <div className="flex items-center justify-between mb-2">
                  <h3 className="text-sm font-semibold">Photos <span className="text-ink-2 font-normal">· {active.size} of {L.photos.length} online</span></h3>
                  <div className="flex gap-2">
                    <button type="button" className="text-xs font-semibold text-green-700 hover:text-ink" onClick={() => setActive(new Set(L.photos.map((p) => p.photo_id)))}>All on</button>
                    <button type="button" className="text-xs font-semibold text-green-700 hover:text-ink"
                      onClick={() => setActive(new Set(L.photos.filter((p) => active.has(p.photo_id)).slice(0, Math.max(0, active.size - 10)).map((p) => p.photo_id)))}>Switch off 10</button>
                    <button type="button" className="text-xs font-semibold text-green-700 hover:text-ink"
                      onClick={() => setActive(new Set(L.photos.filter((p) => active.has(p.photo_id)).slice(0, 5).map((p) => p.photo_id)))}>Keep 5</button>
                  </div>
                </div>
                <div className="grid grid-cols-5 gap-2">
                  {L.photos.map((p) => {
                    const on = active.has(p.photo_id);
                    return (
                      <button key={p.photo_id} type="button" onClick={() => toggle(p.photo_id)} aria-pressed={on}
                        aria-label={`${angleName(p.angle, p.caption)} photo: ${on ? "online" : "off"}`}
                        className={`relative aspect-[4/3] rounded-md border text-left overflow-hidden transition ${on ? "border-green-500 bg-raised" : "border-dashed border-ink-3 bg-canvas opacity-60"}`}>
                        {p.path ? <img src={p.path} alt="" className="w-full h-full object-cover" /> : null}
                        <span className="absolute top-1 right-1 text-ink-2">{on ? <Camera size={12} /> : <CameraOff size={12} />}</span>
                        <span className="absolute bottom-0 inset-x-0 bg-white/85 text-[9px] leading-3 px-1 py-0.5 truncate">{angleName(p.angle, p.caption)}</span>
                      </button>
                    );
                  })}
                </div>
              </section>

              <section>
                <div className="flex items-center justify-between mb-1">
                  <label htmlFor="desc" className="text-sm font-semibold">Description</label>
                  <span className="text-xs text-ink-2"><span className="num">{wordCount(text)}</span> words</span>
                </div>
                <textarea id="desc" rows={8} value={text} onChange={(e) => setText(e.target.value)} maxLength={5000}
                  className="w-full rounded-tile border border-line bg-white p-3 text-sm leading-relaxed" aria-describedby="feature-chips" />
                <div id="feature-chips" className="mt-2 flex flex-wrap gap-1.5" aria-live="polite">
                  {L.features.map((f) => listed.has(f)
                    ? <span key={f} className="chip bg-green-50 text-green-700">Listed: {f}</span>
                    : <span key={f} className="chip bg-red-50 text-red-600">Not listed: {f}</span>)}
                </div>
                {textError && <p className="text-xs text-red-600 mt-1">{textError}</p>}
              </section>

              <section className="grid grid-cols-2 gap-4">
                <div>
                  <label htmlFor="price" className="text-sm font-semibold">Asking price ($)</label>
                  <input id="price" type="number" min={1} step={1} value={price} onChange={(e) => setPrice(e.target.value)}
                    className="mt-1 w-full rounded-tile border border-line bg-white px-3 py-2 text-sm" aria-describedby="price-note" />
                  <p id="price-note" className="text-xs text-ink-2 mt-1">Demo only. LotLens never sets prices.</p>
                  {L.price !== L.original_price && <p className="text-xs text-ink-2">Original: {fmtMoney(L.original_price)}</p>}
                  {priceError && <p className="text-xs text-red-600">{priceError}</p>}
                </div>
                <div>
                  <label htmlFor="listed" className="text-sm font-semibold">Listing date</label>
                  <input id="listed" type="date" value={listedOn} min={L.acquired_on} max={asOf} onChange={(e) => setListedOn(e.target.value)}
                    className="mt-1 w-full rounded-tile border border-line bg-white px-3 py-2 text-sm" />
                  <p className="text-xs text-ink-2 mt-1">Bought {fmtDate(L.acquired_on)}{L.original_listed_on ? ` · originally live ${fmtDate(L.original_listed_on)}` : " · not live yet"}</p>
                </div>
              </section>
            </div>

            <footer className="border-t border-line px-5 py-4 flex items-center gap-3">
              <button className="btn btn-primary" disabled={!changed || busy || !!priceError || !!textError} onClick={() => edit.mutate()}>
                {edit.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden /> : null}Re-diagnose
              </button>
              <button className="text-sm font-semibold text-green-700 hover:text-ink inline-flex items-center gap-1" disabled={busy} onClick={() => reset.mutate()}>
                <RotateCcw size={14} aria-hidden />Reset
              </button>
              {!changed && <span className="text-xs text-ink-2">Change something to re-diagnose.</span>}
              {err && <span className="text-xs text-red-600" role="alert">{err instanceof ApiError ? err.message : "Something went wrong."}</span>}
            </footer>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}

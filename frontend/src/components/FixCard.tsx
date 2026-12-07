import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Check, ClipboardList, FileText, Pencil, PhoneCall, Wrench, X } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "../lib/api";
import { fmtInt } from "../lib/format";
import type { Fix, Followup } from "../lib/types";
import { SimBadge } from "./SimBadge";

const ICON: Record<string, typeof FileText> = {
  description_rewrite: FileText, photo_checklist: ClipboardList, repair_alert: Wrench, lead_followup: PhoneCall,
};

function stamp(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
}

/** One drafted fix (PRD 10.3, part 5). Nothing changes until a person clicks Approve. */
export function FixCard({ fix, stockId }: { fix: Fix; stockId: string }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(fix.draft_text);
  const Icon = ICON[fix.type] || FileText;
  const decided = fix.status !== "proposed";
  const m = useMutation({
    mutationFn: (v: { decision: "approve" | "edit" | "dismiss"; text?: string }) => api.decide(fix.fix_id, v.decision, v.text),
    onSuccess: () => {
      setEditing(false);
      qc.invalidateQueries({ queryKey: ["car", stockId] });
    },
  });

  return (
    <article className={`card p-4 flex flex-col gap-3 ${fix.status === "dismissed" ? "opacity-60" : ""}`} aria-label={fix.title}>
      <header className="flex flex-wrap items-center gap-2 justify-between">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-flex h-8 w-8 items-center justify-center rounded-tile bg-canvas text-ink"><Icon size={16} aria-hidden /></span>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-ink leading-tight">{fix.title}</h3>
            <div className="text-xs text-ink-2">For: {fix.team}{fix.details.step ? ` · Step ${fix.details.step}` : ""}</div>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="chip bg-canvas text-ink-2 border border-line" title={fix.source === "template" ? "Written from the template (no model call)" : `Source: ${fix.source}`}>
            {fix.details.tag || (fix.source === "template" ? "Template draft" : "Gemini draft")}
          </span>
          {fix.status === "approved" && <span className="chip bg-green-50 text-green-700"><Check size={12} aria-hidden />Approved</span>}
          {fix.status === "edited" && <span className="chip bg-green-50 text-green-700"><Check size={12} aria-hidden />Edited &amp; approved</span>}
          {fix.status === "dismissed" && <span className="chip bg-canvas text-ink-2 border border-line"><X size={12} aria-hidden />Dismissed</span>}
        </div>
      </header>

      {editing ? (
        <div>
          <label className="label" htmlFor={`fix-${fix.fix_id}`}>Edit the draft</label>
          <textarea id={`fix-${fix.fix_id}`} value={text} onChange={(e) => setText(e.target.value)} rows={7} maxLength={5000}
            className="mt-1 w-full rounded-tile border border-line bg-white p-3 text-sm leading-relaxed" />
        </div>
      ) : (
        <div className="rounded-tile bg-raised border border-line p-3 text-sm leading-relaxed whitespace-pre-line text-ink">{fix.draft_text}</div>
      )}

      {fix.type === "description_rewrite" && Array.isArray(fix.details.features_used) && fix.details.features_used.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-ink-2">
          Uses only real features:
          {(fix.details.features_used as string[]).map((f) => <span key={f} className="chip bg-green-50 text-green-700">{f}</span>)}
        </div>
      )}

      {m.isError && <p className="text-sm text-red-600" role="alert">{m.error instanceof ApiError ? m.error.message : "Could not save the decision."}</p>}

      <footer className="flex flex-wrap items-center gap-2">
        {editing ? (
          <>
            <button className="btn btn-primary" disabled={m.isPending || !text.trim()} onClick={() => m.mutate({ decision: "edit", text })}>
              <Check size={15} aria-hidden />Save &amp; approve
            </button>
            <button className="btn btn-ghost" onClick={() => { setEditing(false); setText(fix.draft_text); }}>Cancel</button>
          </>
        ) : (
          <>
            <button className="btn btn-primary" disabled={m.isPending || fix.status === "approved"} onClick={() => m.mutate({ decision: "approve" })}>
              <Check size={15} aria-hidden />{fix.status === "approved" ? "Approved" : "Approve"}
            </button>
            <button className="btn btn-ghost" disabled={m.isPending} onClick={() => { setText(fix.draft_text); setEditing(true); }}>
              <Pencil size={15} aria-hidden />Edit
            </button>
            <button className="btn btn-ghost" disabled={m.isPending || fix.status === "dismissed"} onClick={() => m.mutate({ decision: "dismiss" })}>
              <X size={15} aria-hidden />Dismiss
            </button>
          </>
        )}
        {decided && fix.decided_at && <span className="text-xs text-ink-2 ml-auto">Decision logged {stamp(fix.decided_at)}</span>}
      </footer>

      <AnimatePresence>{fix.followup && (fix.status === "approved" || fix.status === "edited") && <FollowupView f={fix.followup} />}</AnimatePresence>
    </article>
  );
}

const ROWS: { key: keyof NonNullable<Followup["before"]>; label: string }[] = [
  { key: "srp", label: "Search views" }, { key: "vdp", label: "Listing views" }, { key: "leads", label: "Leads" }, { key: "test_drives", label: "Test drives" },
];

/** Simulated 7-day follow-up (Stretch S2): same car, same days, with and without the fix. */
function FollowupView({ f }: { f: Followup }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="rounded-tile border border-line p-3 bg-white">
      <div className="flex items-center justify-between gap-2 mb-2">
        <span className="text-sm font-semibold">Next {f.days} days: without vs with this fix</span>
        <SimBadge label="Simulated follow-up" />
      </div>
      {!f.available || !f.before || !f.after ? (
        <p className="text-sm text-ink-2">{f.note}</p>
      ) : (
        <>
          <table className="w-full text-sm">
            <thead><tr className="text-xs text-ink-2"><th className="text-left font-medium py-1">Step</th><th className="text-right font-medium">Without fix</th><th className="text-right font-medium">With fix</th><th className="text-right font-medium">Change</th></tr></thead>
            <tbody>
              {ROWS.map(({ key, label }) => {
                const b = f.before![key], a = f.after![key], diff = a - b;
                return (
                  <tr key={key} className="border-t border-line">
                    <td className="py-1">{label}</td>
                    <td className="text-right num">{fmtInt(b)}</td>
                    <td className="text-right num">{fmtInt(a)}</td>
                    <td className={`text-right num ${diff > 0 ? "text-green-700" : diff < 0 ? "text-red-600" : "text-ink-2"}`}>{diff > 0 ? "+" : ""}{fmtInt(diff)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {f.note && <p className="text-xs text-ink-2 mt-2">{f.note}</p>}
        </>
      )}
    </motion.div>
  );
}

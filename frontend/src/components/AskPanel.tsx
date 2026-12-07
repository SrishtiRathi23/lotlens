import { useMutation } from "@tanstack/react-query";
import { Loader2, MessageSquare, Send } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "../lib/api";
import type { AskResponse } from "../lib/types";

const SUGGESTIONS = ["Why is this car aging?", "What should the photo team do first?", "Should we drop the price?", "How sure are you?"];

/** Ask LotLens (Stretch S1): answers only from this car's diagnosis; refuses price advice. */
export function AskPanel({ stockId }: { stockId: string }) {
  const [q, setQ] = useState("");
  const [log, setLog] = useState<{ q: string; a: AskResponse }[]>([]);
  const m = useMutation({
    mutationFn: (question: string) => api.ask(stockId, question),
    onSuccess: (a, question) => { setLog((l) => [...l, { q: question, a }].slice(-6)); setQ(""); },
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (q.trim()) m.mutate(q.trim());
  }
  return (
    <section className="card p-4" aria-labelledby="ask-title">
      <h3 id="ask-title" className="text-sm font-semibold flex items-center gap-2 mb-2"><MessageSquare size={15} aria-hidden />Ask LotLens</h3>
      <div className="space-y-3 max-h-72 overflow-y-auto" aria-live="polite">
        {log.length === 0 && <p className="text-xs text-ink-2">Answers come only from this car's diagnosis. LotLens never gives price advice.</p>}
        {log.map((x, i) => (
          <div key={i} className="text-sm">
            <p className="font-semibold text-ink">{x.q}</p>
            <p className="text-ink-2 whitespace-pre-line">{x.a.answer}</p>
            {x.a.cited_fields.length > 0 && <p className="text-[11px] text-ink-3 mt-0.5">From: {x.a.cited_fields.slice(0, 4).join(", ")}</p>}
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-1.5 my-2">
        {SUGGESTIONS.map((s) => (
          <button key={s} type="button" className="chip bg-canvas text-ink-2 border border-line hover:bg-raised" onClick={() => m.mutate(s)} disabled={m.isPending}>{s}</button>
        ))}
      </div>
      <form onSubmit={submit} className="flex gap-2">
        <label htmlFor="ask" className="sr-only">Ask a question about this car</label>
        <input id="ask" value={q} onChange={(e) => setQ(e.target.value)} maxLength={500} placeholder="Ask about this car"
          className="flex-1 min-w-0 rounded-tile border border-line bg-white px-3 py-2 text-sm" />
        <button className="btn btn-primary px-3" disabled={m.isPending || !q.trim()} aria-label="Send question">
          {m.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}
        </button>
      </form>
      {m.isError && <p className="text-xs text-red-600 mt-1" role="alert">{m.error instanceof ApiError ? m.error.message : "Could not answer."}</p>}
    </section>
  );
}

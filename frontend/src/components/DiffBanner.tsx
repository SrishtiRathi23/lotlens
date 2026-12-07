import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, X } from "lucide-react";
import type { DiffItem } from "../lib/types";

/** Slides in after a re-diagnosis: "Photo quality: OK → Poor · Main problem: Step 4 → none". */
export function DiffBanner({ items, onClose }: { items: DiffItem[] | null; onClose: () => void }) {
  return (
    <AnimatePresence>
      {items && (
        <motion.div role="status" aria-live="polite" initial={{ opacity: 0, y: -16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -16 }}
          transition={{ duration: 0.25, ease: "easeOut" }}
          className="card-raised border-l-4 border-l-amber-500 px-4 py-3 flex items-start gap-3">
          <ArrowRight size={18} className="text-amber-800 mt-0.5 shrink-0" aria-hidden />
          <div className="flex-1 min-w-0">
            <div className="text-sm font-semibold text-ink">Re-diagnosed</div>
            {items.length === 0
              ? <p className="text-sm text-ink-2">Nothing in the diagnosis changed.</p>
              : <p className="text-sm text-ink">{items.map((d) => d.text).join(" · ")}</p>}
          </div>
          <button className="text-ink-2 hover:text-ink p-1" onClick={onClose} aria-label="Close the change summary"><X size={16} /></button>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

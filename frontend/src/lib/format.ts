// Formatting helpers: numbers with units, dates as "Dec 4, 2026" (PRD 10.5).
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function fmtInt(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "–";
  return Math.round(n).toLocaleString("en-US");
}

export function fmtMoney(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "–";
  return `$${Math.round(n).toLocaleString("en-US")}`;
}

export function fmtPct(n: number | null | undefined, digits = 1): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "–";
  return `${n.toFixed(digits)}%`;
}

/** 0.873 -> "87%" (rates stored as 0-1). */
export function fmtRate(r: number | null | undefined, digits = 0): string {
  if (r === null || r === undefined || Number.isNaN(r)) return "–";
  return `${(r * 100).toFixed(digits)}%`;
}

/** "2026-12-04" -> "Dec 4, 2026" (no time-zone shifts: the date is parsed as text). */
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return iso;
  return `${MONTHS[m - 1]} ${d}, ${y}`;
}

export function fmtDays(n: number | null | undefined): string {
  if (n === null || n === undefined) return "–";
  return `${fmtInt(n)} ${Math.abs(n) === 1 ? "day" : "days"}`;
}

/** Signed price position: -1.2 -> "1.2% below similar cars". Evidence only, never a price. */
export function pricePhrase(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) return "Not enough comparables";
  if (pct === 0) return "Level with similar cars";
  return `${Math.abs(pct).toFixed(1)}% ${pct < 0 ? "below" : "above"} similar cars`;
}

export function carName(c: { year: number; make: string; model: string; trim?: string | null }): string {
  return [c.year, c.make, c.model, c.trim].filter(Boolean).join(" ");
}

export function wordCount(text: string | null | undefined): number {
  return (text || "").split(/\s+/).filter(Boolean).length;
}

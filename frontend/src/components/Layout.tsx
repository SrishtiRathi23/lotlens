import { useQuery } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";
import type { ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { api } from "../lib/api";
import { fmtDate } from "../lib/format";

/** LotLens wordmark: graphite text with an amber lens dot (PRD 10.3). */
export function Wordmark() {
  return (
    <span className="font-display font-bold text-lg tracking-tight text-ink inline-flex items-baseline">
      L<span className="relative inline-block">o<span className="absolute left-1/2 top-[52%] -translate-x-1/2 -translate-y-1/2 h-1.5 w-1.5 rounded-full bg-amber-500" aria-hidden /></span>tLens
    </span>
  );
}

export function TopBar() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, staleTime: 60_000 });
  const asOf = health.data ? fmtDate(health.data.data_as_of) : "…";
  const nav = ({ isActive }: { isActive: boolean }) =>
    `text-sm font-semibold no-underline px-2 py-1 rounded-md ${isActive ? "text-ink bg-white shadow-elev-1" : "text-ink-2 hover:text-ink"}`;
  return (
    <header className="sticky top-0 z-30 bg-canvas/90 backdrop-blur border-b border-line">
      <div className="mx-auto max-w-[1360px] px-6 h-14 flex items-center gap-4">
        <Link to="/" className="no-underline" aria-label="LotLens home"><Wordmark /></Link>
        <span className="hidden md:inline text-sm text-ink-2 truncate">Demo Motors · Used inventory · Data as of {asOf}</span>
        <span className="chip text-ink-2 hidden sm:inline-flex" style={{ background: "rgba(201,180,138,.25)" }}
          title="Shopper activity (views, leads, test drives), lot dates and description text come from a seeded simulator. Car facts and prices are real listings.">
          <FlaskConical size={12} aria-hidden />Simulated shopper data
        </span>
        <nav className="ml-auto flex items-center gap-1" aria-label="Main">
          <NavLink to="/" end className={nav}>Lot</NavLink>
          <NavLink to="/evaluation" className={nav}>Evaluation</NavLink>
          <NavLink to="/how" className={nav}>How it works</NavLink>
        </nav>
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="mx-auto max-w-[1360px] px-6 py-8 text-xs text-ink-2 flex flex-wrap gap-x-6 gap-y-2 border-t border-line mt-12">
      <span>LotLens never sets the price.</span>
      <span>Every claim shows its evidence.</span>
      <span>A person approves every fix.</span>
      <span>Simulated data is labelled.</span>
      <span className="ml-auto">Demo Motors is fictional · Tek-Qubit 2026 · Team Hackfinity</span>
    </footer>
  );
}

export function Page({ children }: { children: ReactNode }) {
  return <main id="main" className="mx-auto max-w-[1360px] px-6 py-6">{children}</main>;
}

import type { Diagnosis } from "../lib/types";
import { fmtDate, fmtDays } from "../lib/format";

/** "Where the days went": an extruded bar (repair amber, photos light amber, live graphite)
 *  with an "expected" pin standing up at the expected day (PRD 10.2). */
export function TimelineRail({ d }: { d: Diagnosis }) {
  const t = d.timeline;
  const age = d.age_days;
  const expected = d.expected_days ?? 0;
  const span = Math.max(age, expected, 1) * 1.08;
  const repair = t.listed_on ? t.repair_days ?? 0 : t.in_recon ? age : t.repair_days ?? 0;
  const photo = t.listed_on ? t.photo_days ?? 0 : t.in_recon ? 0 : Math.max(0, age - (t.repair_days ?? 0));
  const live = t.listed_on ? Math.max(0, age - repair - photo) : 0;
  const pct = (x: number) => `${(x / span) * 100}%`;
  const peerRepair = t.peer_repair_days ?? 0;
  const peerPhoto = t.peer_photo_days ?? 0;
  const segs = [
    { key: "repair", days: repair, label: t.in_recon ? "In repair (so far)" : "Repair", cls: "bg-amber-500", text: "text-ink" },
    { key: "photo", days: photo, label: t.listed_on ? "Photos" : "Waiting for photos", cls: "bg-[#F2C46D]", text: "text-ink" },
    { key: "live", days: live, label: "Live", cls: "bg-asphalt", text: "text-white" },
  ].filter((s) => s.days > 0);

  return (
    <div className="pt-8" aria-label={`Timeline: ${repair} days repair, ${photo} days photos, ${live} days live; expected ${expected} days`}>
      <div className="relative h-12" style={{ perspective: "900px" }}>
        {/* extruded bar: front face + top face */}
        <div className="absolute inset-x-0 bottom-0 h-9 flex rounded-tile overflow-hidden shadow-elev-2"
          style={{ transform: "rotateX(14deg)", transformOrigin: "bottom" }}>
          {segs.map((s) => (
            <div key={s.key} className={`${s.cls} ${s.text} relative flex items-center justify-center text-xs font-semibold overflow-hidden`}
              style={{ width: pct(s.days), boxShadow: "inset 0 2px 0 rgba(255,255,255,.35), inset 0 -3px 0 rgba(0,0,0,.12)" }}
              title={`${s.label}: ${fmtDays(s.days)}`}>
              <span className="truncate px-1">{s.days >= span * 0.08 ? `${s.label} ${s.days}d` : `${s.days}d`}</span>
            </div>
          ))}
          <div className="flex-1 bg-line/60" />
        </div>
        {/* expected pin */}
        {d.expected_days !== null && (
          <div className="absolute bottom-0 flex flex-col items-center" style={{ left: pct(expected), transform: "translateX(-50%)" }}>
            <span className="chip bg-ink text-white text-[11px] -mb-0.5 shadow-elev-1">Expected {expected}d</span>
            <span className="w-0.5 h-11 bg-ink" />
            <span className="w-2.5 h-2.5 rounded-full bg-ink -mt-1 shadow-elev-1" />
          </div>
        )}
      </div>
      {/* peer rail */}
      <div className="mt-3 flex items-center gap-2 text-xs text-ink-2">
        <span className="w-24 shrink-0">Similar cars</span>
        <div className="relative h-2 flex-1 rounded-full bg-line overflow-hidden">
          <div className="absolute inset-y-0 left-0 flex">
            <div className="bg-amber-500/60" style={{ width: `${(peerRepair / span) * 100}%`, minWidth: peerRepair ? 2 : 0 }} />
            <div className="bg-[#F2C46D]/70" style={{ width: `${(peerPhoto / span) * 100}%`, minWidth: peerPhoto ? 2 : 0 }} />
          </div>
        </div>
      </div>
      <div className="mt-3 grid grid-cols-2 md:grid-cols-4 gap-3 text-sm">
        <Fact label="Bought" value={fmtDate(t.acquired_on)} />
        <Fact label="Repair" value={`${fmtDays(t.repair_days)}${t.in_recon ? " so far" : ""}`} peer={t.peer_repair_days} />
        <Fact label="Photos" value={t.photo_days === null ? "Not yet" : fmtDays(t.photo_days)} peer={t.peer_photo_days} />
        <Fact label={t.listed_on ? "Went live" : "Live"} value={t.listed_on ? `${fmtDate(t.listed_on)} (day ${t.time_to_live})` : "Not live yet"}
          peer={t.peer_time_to_live} peerLabel="day" />
      </div>
    </div>
  );
}

function Fact({ label, value, peer, peerLabel = "days" }: { label: string; value: string; peer?: number | null; peerLabel?: string }) {
  return (
    <div>
      <div className="label">{label}</div>
      <div className="text-ink font-medium">{value}</div>
      {peer !== undefined && peer !== null && (
        <div className="text-xs text-ink-2">similar cars: {peerLabel === "day" ? `day ${peer}` : `${peer} ${peerLabel}`}</div>
      )}
    </div>
  );
}

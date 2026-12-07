import { useMemo } from "react";
import type { PeerPrices } from "../lib/types";
import { fmtMoney } from "../lib/format";

/** 2D strip chart of comparable listing prices with this car marked (PRD 10.3, part 4).
 *  Evidence only: no target, band or suggested price is ever drawn. */
export function PriceStrip({ data }: { data: PeerPrices }) {
  const W = 320, H = 84, PAD = 14;
  const points = useMemo(() => {
    const all = [...data.prices, data.car_price];
    const lo = Math.min(...all), hi = Math.max(...all);
    const span = Math.max(hi - lo, 1);
    const x = (p: number) => PAD + ((p - lo) / span) * (W - 2 * PAD);
    // deterministic jitter so the strip looks the same on every render
    const peers = data.prices.map((p, i) => ({ x: x(p), y: 30 + (((i * 37) % 23) - 11) }));
    return { peers, car: x(data.car_price), median: data.median ? x(data.median) : null, lo, hi };
  }, [data]);

  if (data.prices.length === 0) return <p className="text-sm text-ink-2">No comparable listings to plot.</p>;
  return (
    <figure className="mt-2">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label={`Prices of ${data.prices.length} similar listings from ${fmtMoney(points.lo)} to ${fmtMoney(points.hi)}; this car is ${fmtMoney(data.car_price)}`}>
        <line x1={PAD} x2={W - PAD} y1={30} y2={30} stroke="#E4E0D8" strokeWidth={1} />
        {points.peers.map((p, i) => <circle key={i} cx={p.x} cy={p.y} r={3.2} fill="#C9B48A" fillOpacity={0.75} />)}
        {points.median !== null && (
          <g>
            <line x1={points.median} x2={points.median} y1={12} y2={48} stroke="#5C5850" strokeDasharray="3 3" strokeWidth={1} />
            <text x={points.median} y={10} textAnchor="middle" fontSize={9} fill="#5C5850">median</text>
          </g>
        )}
        <g>
          <line x1={points.car} x2={points.car} y1={14} y2={50} stroke="#1D1C1A" strokeWidth={2} />
          <circle cx={points.car} cy={30} r={6} fill="#1D1C1A" stroke="#fff" strokeWidth={2} />
          <text x={Math.min(Math.max(points.car, 40), W - 40)} y={64} textAnchor="middle" fontSize={10} fontWeight={600} fill="#1D1C1A">
            This car {fmtMoney(data.car_price)}
          </text>
        </g>
        <text x={PAD} y={H - 4} fontSize={9} fill="#8C867C">{fmtMoney(points.lo)}</text>
        <text x={W - PAD} y={H - 4} fontSize={9} fill="#8C867C" textAnchor="end">{fmtMoney(points.hi)}</text>
      </svg>
      <figcaption className="text-xs text-ink-2">{data.prices.length} similar listings{data.level ? ` (match level ${data.level})` : ""}</figcaption>
    </figure>
  );
}

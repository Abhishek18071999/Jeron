"use client";

import { useState } from "react";
import { industry, stress, type Mark } from "@/lib/scenarios";

const money = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", maximumFractionDigits: 0,
});

export function SectorShock({ marks }: { marks: Mark[] }) {
  const sectors = [...new Set(marks.map(industry))];
  const [selected, select] = useState(sectors[0]);
  const [decline, setDecline] = useState(20);
  const [rest, setRest] = useState(5);
  const target = sectors.includes(selected) ? selected : sectors[0];
  const result = stress(marks, target, decline, rest);
  if (!result.total) return <p>No priced positions with positive value.</p>;
  return (
    <div className="space-y-4 text-sm">
      <div className="grid items-end gap-4 sm:grid-cols-3">
        <label className="min-w-0">Industry
          <select className="mt-2 block w-full rounded border border-line bg-surface p-2"
            value={target} onChange={e => select(e.target.value)}>
            {sectors.map(s => <option key={s}>{s}</option>)}
          </select>
        </label>
        <label>Industry fall · {decline}%
          <input type="range" min="0" max="100" value={decline}
            className="mt-2 block w-full accent-accent" onChange={e => setDecline(e.target.valueAsNumber)} />
        </label>
        {sectors.length > 1 && <label>Other holdings fall · {rest}%
          <input type="range" min="0" max="100" value={rest}
            className="mt-2 block w-full accent-accent" onChange={e => setRest(e.target.valueAsNumber)} />
        </label>}
      </div>
      {result.missing.length > 0 && <p className="text-warn">Partial estimate. Excluded without usable prices: {result.missing.join(", ")}.</p>}
      <div aria-live="polite" className="rounded-lg border border-line p-3 tabular-nums">
        <p className="font-semibold">Loss {money.format(result.loss)} · {result.pct?.toFixed(1)}% of priced holdings</p>
        <p className="text-muted">Value falls from {money.format(result.total)} to {money.format(result.total - result.loss)}</p>
      </div>
      {result.loss > 0 && <div className="space-y-2">
        <p className="text-xs text-muted">Largest contributions to the estimated loss</p>
        {result.ranked.filter(([, v]) => v > 0).slice(0, 5).map(([ticker, v]) => (
          <div key={ticker} className="grid grid-cols-[minmax(5rem,1fr)_2fr_auto] items-center gap-3 text-xs">
            <span className="truncate" title={ticker}>{ticker}</span>
            <div className="h-2 overflow-hidden rounded bg-line">
              <div className="h-full bg-warn" style={{ width: (100 * v / result.loss) + "%" }} />
            </div>
            <span className="tabular-nums">{money.format(v)} · {(100 * v / result.loss).toFixed(1)}%</span>
          </div>
        ))}
      </div>}
    </div>
  );
}

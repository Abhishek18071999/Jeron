"use client";

import { useState } from "react";
import { allocate, impliedGrowth } from "@/lib/allocation";
import type { Mark } from "@/lib/scenarios";

const fmt = new Intl.NumberFormat("en-IN",{ style:"currency",currency:"INR",maximumFractionDigits:0 });

export function Allocation({marks,capital,cap,volatility}:{marks:Mark[];capital:number;cap:number;volatility:Record<string,number|null>}) {
  const [limit,setLimit] = useState(15);
  const [weighted,setWeighted] = useState(false);
  const inverse = allocate(marks,capital,cap,limit,volatility);
  const plan = weighted && inverse ? inverse : allocate(marks,capital,cap,limit);
  if (!plan) return <p>Allocation needs positive capital, a valid sector cap and a price and industry for every holding.</p>;
  return <div className="space-y-3 text-sm">
    {inverse ? <label className="flex items-center gap-2">
      <input type="checkbox" checked={weighted} onChange={e => setWeighted(e.target.checked)} />
      Weight by inverse annualized volatility
    </label> : <p className="text-xs text-muted">Equal weights only. Volatility estimates are missing or zero.</p>}
    <label>Individual cap · {limit}% of capital
      <input type="range" min="1" max="100" value={limit} onChange={e => setLimit(e.target.valueAsNumber)}
        className="mt-2 block w-full" />
    </label>
    <p>Industry cap {cap}% · Unallocated {fmt.format(plan.residual)} · Total absolute changes {fmt.format(plan.turnover)}</p>
    <div className="overflow-x-auto"><table className="w-full text-right tabular-nums">
      <thead><tr><th className="text-left">Stock</th><th>Current</th><th>Scenario</th><th>Difference</th></tr></thead>
      <tbody>{plan.rows.map(row => <tr key={row.ticker} className="border-t border-line">
        <td className="py-2 text-left">{row.ticker}</td><td>{fmt.format(row.current)}</td>
        <td>{fmt.format(row.target)}</td><td>{fmt.format(row.difference)}</td>
      </tr>)}</tbody></table></div>
    <p className="text-xs text-muted">Distributes current holdings value equally or in proportion to inverse volatility until caps bind. Correlations are excluded. Caps use configured capital.
      Ignores tax, lots, stops, pending orders and trading costs. No orders or settings change.</p>
  </div>;
}

export function Valuation({pe}:{pe:number}) {
  const [multiple,setMultiple] = useState(20);
  const [rate,setRate] = useState(10);
  const [years,setYears] = useState(5);
  const needed = impliedGrowth(pe,multiple,rate,years);
  return <details className="mt-3 text-sm">
    <summary className="cursor-pointer">Valuation assumptions · current P/E {pe.toFixed(1)}×</summary>
    <div className="my-3 grid gap-4 sm:grid-cols-3">
      <label>Future P/E · {multiple}×<input className="block w-full" type="range" min="1" max="100" value={multiple} onChange={e => setMultiple(e.target.valueAsNumber)} /></label>
      <label>Annual price return · {rate}%<input className="block w-full" type="range" min="0" max="40" value={rate} onChange={e => setRate(e.target.valueAsNumber)} /></label>
      <label>Years · {years}<input className="block w-full" type="range" min="1" max="20" value={years} onChange={e => setYears(e.target.valueAsNumber)} /></label>
    </div>
    <p aria-live="polite">Required annual EPS growth under these assumptions: {needed?.toFixed(1)}%. Excludes dividends, fees and taxes.</p>
  </details>;
}

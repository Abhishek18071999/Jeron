import type { Mark } from "./scenarios.ts";

// Distribute each remaining tranche proportionally until a stock or sector binds.
export function allocate(marks: Mark[], capital: number, sectorPct: number, stockPct: number,
  volatility?: Record<string,number | null>) {
  if (!Number.isFinite(capital) || capital <= 0 ||
      ![sectorPct,stockPct].every(x => x > 0 && x <= 100)) return null;
  const stocks = new Map<string,{ticker:string; sector:string; current:number}>();
  for (const m of marks) {
    const v = Number(m.value);
    const sector = m.sector?.trim();
    const old = stocks.get(m.ticker);
    if (!sector || sector === "Unknown" || !m.value?.trim() || !(v > 0) ||
        !Number.isFinite(v) || (old && old.sector !== sector)) return null;
    stocks.set(m.ticker,{ ticker:m.ticker, sector, current:v+(old?.current ?? 0) });
  }
  const all = [...stocks.values()];
  const weights = all.map(s => volatility ? 1 / (volatility[s.ticker] ?? 0) : 1);
  if (weights.some(w => !Number.isFinite(w) || w <= 0)) return null;
  const targets = all.map(() => 0);
  const available = new Map(all.map(s => [s.sector, capital * sectorPct / 100]));
  const limit = capital * stockPct / 100;
  let budget = all.reduce((sum,s) => sum+s.current,0);
  const epsilon = 1e-9;
  for (let pass = 0; pass <= all.length && budget > epsilon; pass++) {
    const active = all.map((_,i) => i).filter(i =>
      limit-targets[i] > epsilon && available.get(all[i].sector)! > epsilon);
    if (!active.length) break;
    const sectorWeights = new Map<string, number>();
    let step = budget / active.reduce((s,i) => s+weights[i],0);
    for (const i of active) {
      const sector = all[i].sector;
      sectorWeights.set(sector, (sectorWeights.get(sector) ?? 0) + weights[i]);
      step = Math.min(step,(limit-targets[i])/weights[i]);
    }
    for (const [sector, weight] of sectorWeights) step = Math.min(step,available.get(sector)!/weight);
    for (const i of active) {
      const sector = all[i].sector;
      const delta = step * weights[i];
      targets[i] += delta;
      budget -= delta;
      available.set(sector,available.get(sector)!-delta);
    }
  }
  const rows = all.map((s,i) => ({...s,target:targets[i],difference:targets[i]-s.current}));
  budget = Math.max(budget,0);
  return { rows, residual:budget, turnover:rows.reduce((s,r) => s+Math.abs(r.difference),0) };
}

export function impliedGrowth(pe: number, terminal: number, hurdle: number, years: number) {
  if (![pe,terminal,hurdle,years].every(Number.isFinite) || pe <= 0 || terminal <= 0 ||
      hurdle <= -100 || years < 1 || years > 50 || !Number.isInteger(years)) return null;
  return 100*((pe/terminal)**(1/years)*(1+hurdle/100)-1);
}

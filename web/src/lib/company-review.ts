import type { StockFundamentals, StockShareholding } from "./api.ts";

export function cashReview(f: StockFundamentals | null) {
  if (f?.financial !== false) return null;
  const years = f.health?.cash_flow ?? [];
  const valid = years.flatMap(y => y.profit === null ? [] : [{
    end: y.year_end, cash: y.operating_cash_flow, profit: y.profit,
    gap: y.profit - y.operating_cash_flow,
  }]);
  if (!valid.length) return null;
  const profit = valid.reduce((s, y) => s + y.profit, 0);
  const cash = valid.reduce((s, y) => s + y.cash, 0);
  return { years: valid, conversion: profit > 0 ? cash / profit : null,
    divergence: valid.filter(y => y.profit > 0 && y.cash < 0).length };
}

export function ownership(h: StockShareholding | null) {
  const rows = h?.quarters.filter(q => q.regular).slice(0, 5) ?? [];
  const steps = rows.slice(1).map((b, i) => {
    const a = rows[i];
    const months = (Number(a.quarter_end.slice(0, 4)) - Number(b.quarter_end.slice(0, 4))) * 12
      + Number(a.quarter_end.slice(5, 7)) - Number(b.quarter_end.slice(5, 7));
    if (months !== 3 || a.fii_pct === null || b.fii_pct === null ||
        a.dii_pct === null || b.dii_pct === null) return null;
    const foreign = a.fii_pct - b.fii_pct;
    const domestic = a.dii_pct - b.dii_pct;
    return { foreign, domestic, combined: foreign + domestic };
  });
  let streak = 0;
  for (const step of steps) {
    if (!step || Math.round(step.combined * 100) <= 0) break;
    streak++;
  }
  return { latest: steps[0] ?? null, streak, end: rows[0]?.quarter_end };
}

export function screen(f: StockFundamentals | null, h: StockShareholding | null) {
  const c = cashReview(f);
  const o = ownership(h);
  const sales = f?.facts.sales_growth;
  const eps = f?.facts.eps_growth;
  const flags = [...new Set([f?.rejected, h?.reject, ...(h?.flags ?? []),
    ...(f?.health?.warnings ?? [])].filter(Boolean))];
  const recent = (end?: string, day?: string, days = 200) => {
    if (!end || !day) return false;
    const age = (Date.parse(day) - Date.parse(end)) / 86400000;
    return age >= 0 && age <= days;
  };
  const complete = recent(f?.quarters[0]?.period_end, f?.as_of) && recent(o.end,h?.as_of)
    && recent(c?.years[0]?.end, f?.as_of, 550) && sales != null && eps != null && c?.conversion != null && o.latest != null;
  const label = flags.length || c?.divergence ? "Review warnings" :
    !complete ? "Incomplete" :
    sales > 0 && eps > 0 && (c.conversion ?? 0) >= 1 && o.streak >= 2 ? "Matches" : "Outside filter";
  return { label, flags, c, o, sales, eps };
}

import type { BacktestTrade, JournalEntry, Candle, EquityPoint } from "./api.ts";

export function discipline(entries: JournalEntry[]) {
  const groups = [true, false, null].map(plan => {
    const rows = entries.filter(e => e.followed_plan === plan);
    const risks = rows.flatMap(e => e.position.r_multiple === null ? [] : [Number(e.position.r_multiple)]);
    return { label: plan === null ? "Unrecorded" : plan ? "Followed" : "Deviated",
      count: rows.length, pnl: rows.reduce((s,e) => s + Number(e.position.realised_pnl),0),
      n: risks.length, mean: risks.length ? risks.reduce((s,r) => s+r,0)/risks.length : null };
  });
  const buys = entries.flatMap(e => e.fills.filter(f => f.side === "buy").map(f => ({ f, e })));
  const matched = buys.filter(({e}) => e.signal && !e.basis_note && Number(e.signal.entry_high) > 0);
  const above = matched.filter(({f,e}) => Number(f.price) > Number(e.signal?.entry_high));
  const excess = above.reduce((s,{f,e}) => s + f.shares * (Number(f.price) - Number(e.signal?.entry_high)), 0);
  const late = matched.filter(({f,e}) => e.signal && f.trade_date > e.signal.valid_until);
  const exceptions = entries.flatMap(e => {
    const notes: string[] = [];
    const buys = e.fills.filter(f => f.side === "buy");
    const day = e.position.first_date;
    if (e.followed_plan === false) notes.push("Marked off plan");
    if (e.signal && !e.basis_note) {
      const signal = e.signal;
      if (buys.some(f => Number(f.price) > Number(signal.entry_high))) notes.push("Above entry ceiling");
      if (buys.some(f => f.trade_date > signal.valid_until)) notes.push("After expiry");
      const shares = buys.filter(f => f.trade_date === day).reduce((s,f) => s + f.shares,0);
      if (signal.shares > 0 && shares > signal.shares) notes.push("First day above planned size");
    }
    return notes.length ? [{ id:e.id, ticker:e.ticker, day, notes }] : [];
  });
  const fills = entries.flatMap(e => e.fills);
  return { exceptions, groups, total: buys.length, matched: matched.length, above: above.length, excess, late: late.length,
    charges: fills.reduce((s,f) => s + Number(f.charges),0), estimated: fills.filter(f => f.charges_estimated).length };
}

export function afterExit(candles: Candle[], date: string) {
  const prices = [...candles].sort((a,b) => a.time.localeCompare(b.time));
  const start = prices.findIndex(c => c.time === date);
  const base = Number(prices[start]?.close);
  if (start < 0 || !(base > 0)) return [];
  return [5,10,20,60,120].flatMap(n => {
    const slice = prices.slice(start+1,start+n+1);
    if (slice.length < n) return [];
    const changes = slice.map(c => 100*(Number(c.close)/base-1));
    return [{ n, end: slice[n-1].time, change: changes[n-1], high: Math.max(...changes), low: Math.min(...changes) }];
  });
}

export function exits(trades: BacktestTrade[]) {
  const groups = new Map<string, BacktestTrade[]>();
  for (const t of trades) {
    if (t.open_at_end) continue;
    const key = (t.segment === "oos" ? "Test" : "Holdout") + " · " + t.exit_reason;
    const group = groups.get(key) ?? [];
    group.push(t);
    groups.set(key,group);
  }
  return [...groups].map(([label, rows]) => {
    const net = rows.reduce((s,t) => s + Number(t.net_pnl),0);
    const turnover = rows.reduce((s,t) => s + t.shares*(Number(t.entry_price)+Number(t.exit_price)),0);
    return { label, count: rows.length, net, stressed: net - turnover * 0.001,
      mean: rows.reduce((s,t) => s + Number(t.r_multiple),0)/rows.length };
  });
}

export function windows(points: EquityPoint[], length = 252) {
  const spreads: number[] = [];
  for (let i = length; i < points.length; i++) {
    const a = points[i-length], b = points[i];
    if (!a.benchmark || !b.benchmark || a.equity <= 0) continue;
    spreads.push(100*(b.equity/a.equity-b.benchmark/a.benchmark));
  }
  if (!spreads.length) return null;
  return { count: spreads.length, wins: spreads.filter(x => x > 0).length,
    worst: Math.min(...spreads), best: Math.max(...spreads) };
}

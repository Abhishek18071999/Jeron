type Quarter = {
  period_end: string;
  consolidated: boolean;
  revenue: number | null;
  net_profit: number | null;
};

function index(day: string) {
  const month = ["03-31", "06-30", "09-30", "12-31"].indexOf(day.slice(5));
  return month < 0 ? null : Number(day.slice(0, 4)) * 4 + month;
}

export function growth(rows: Quarter[]) {
  const latest = rows[0]; // API returns newest first.
  if (!latest) return null;
  const current = index(latest.period_end);
  if (current === null) return null;
  function rate(offset: number, field: "revenue" | "net_profit") {
    const at = (n: number) => rows.find(q =>
      q.consolidated === latest.consolidated && index(q.period_end) === n
    )?.[field];
    const now = at(offset);
    const base = at(offset - 4);
    if (now == null || base == null || base <= 0) return null;
    const result = 100 * (now - base) / base;
    return Number.isFinite(result) ? result : null;
  }
  return (["revenue", "net_profit"] as const).map(field => {
    const now = rate(current, field);
    const previous = rate(current - 1, field);
    return { field, now, previous, change: now == null || previous == null ? null : now - previous };
  });
}

// Company intelligence (docs/plans/company-intel-v1.md): formatting and the filter
// links of the Big money, News pulse and Calendar pages. Pure, tested in intel.test.ts.

// ₹ in crore (1 crore = 10 million), or lakh below one crore.
export function crore(value: number | string | null | undefined, signed = false): string {
  if (value === null || value === undefined || value === "") return "-";
  const n = Number(value);
  const sign = n < 0 ? "-" : signed && n > 0 ? "+" : "";
  const a = Math.abs(n);
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 1 })} cr`;
  return `${sign}₹${(a / 1e5).toLocaleString("en-IN", { maximumFractionDigits: 1 })} lakh`;
}

export const SCOPES = [
  { key: "nifty500", label: "Nifty 500" },
  { key: "all", label: "All NSE" },
  { key: "mine", label: "My stocks" },
] as const;
export type Scope = (typeof SCOPES)[number]["key"];

export function scopeOf(value: string | undefined): Scope {
  return SCOPES.some((s) => s.key === value) ? (value as Scope) : "nifty500";
}

export function daysOf(value: string | undefined, allowed: readonly number[], fallback: number): number {
  const n = Number.parseInt(value ?? "", 10);
  return allowed.includes(n) ? n : fallback;
}

// A page's link with its filters; defaults are left out so links stay short.
export function filterHref(
  path: string,
  filters: Record<string, string | number | undefined>,
  defaults: Record<string, string | number>,
): string {
  const q = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "" && String(value) !== String(defaults[key] ?? "")) {
      q.set(key, String(value));
    }
  }
  const text = q.toString();
  return text ? `${path}?${text}` : path;
}

// The market's verdict on an announcement: the stock against the Nifty 500, in words.
export function verdictText(pct: number | null): string {
  if (pct === null) return "market's move not known yet";
  const sign = pct > 0 ? "+" : "";
  return `stock ${sign}${pct.toFixed(1)}% against the Nifty 500 around it`;
}

// Did the market agree with the label? Same direction, and a move of at least 1%.
export function verdictAgrees(sentiment: number, pct: number | null): boolean | null {
  if (pct === null || sentiment === 0 || Math.abs(pct) < 1) return null;
  return Math.sign(pct) === Math.sign(sentiment);
}

// Calendar rows grouped by day, in order.
export function byDay<T extends { day: string }>(rows: T[]): [string, T[]][] {
  const out = new Map<string, T[]>();
  for (const row of rows) out.set(row.day, [...(out.get(row.day) ?? []), row]);
  return [...out.entries()];
}

export type Mark = { ticker: string; sector: string | null; value: string | null };

export const industry = (m: Mark) => m.sector?.trim() || "Unclassified";

export function stress(marks: Mark[], target: string, decline: number, rest: number) {
  if (![decline, rest].every(n => Number.isFinite(n) && n >= 0 && n <= 100)) {
    throw new RangeError("Declines must be between 0 and 100");
  }
  const missing: string[] = [];
  const losses = new Map<string, number>();
  let total = 0;
  for (const m of marks) {
    const value = Number(m.value);
    if (!m.value?.trim() || !Number.isFinite(value) || value < 0) {
      missing.push(m.ticker);
      continue;
    }
    total += value;
    const loss = value * (industry(m) === target ? decline : rest) / 100;
    losses.set(m.ticker, (losses.get(m.ticker) ?? 0) + loss);
  }
  const ranked = [...losses].sort((a, b) => b[1] - a[1]);
  const loss = ranked.reduce((sum, [, amount]) => sum + amount, 0);
  return { total, loss, missing, ranked, pct: total > 0 ? loss / total * 100 : null };
}

type Sector = { stocks: number; pct_above_ema200: number | null };

export function participation(sectors: Sector[], breadth: number | null, gap: number | null) {
  const eligible = sectors.filter(s => s.stocks >= 3 && s.pct_above_ema200 !== null);
  const strong = eligible.filter(s => Number(s.pct_above_ema200) > 50).length;
  let message = "Trend comparison unavailable";
  if (gap !== null && breadth !== null) {
    if (gap === 0 || breadth === 50) message = "Trend or breadth at its midpoint";
    else if (gap > 0) message = breadth > 50
      ? "Index and majority of stocks above their averages"
      : "Index above its average, majority of stocks at or below theirs";
    else message = breadth > 50
      ? "Index below its average, majority of stocks above theirs"
      : "Index below its average, majority of stocks at or below theirs";
  }
  return { strong, covered: eligible.length, message };
}

// US formatting and the US session clock (decision 0021, docs/plans/US5.md). Pure: no
// fetch, no env, so the browser and `npm test` can use it.

// Dollars with US grouping: $1,234.56; the US pages never show rupees.
export const usd = (value: number | string | null | undefined, digits = 2) => {
  if (value === null || value === undefined || value === "") return "-";
  const n = Number(value);
  if (!Number.isFinite(n)) return "-";
  const text = Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${n < 0 ? "-" : ""}$${text}`;
};

// A clock time in a zone as "HH:MM".
const hm = (d: Date, timeZone: string) =>
  d.toLocaleTimeString("en-GB", { timeZone, hour: "2-digit", minute: "2-digit", hour12: false });

// The calendar date (YYYY-MM-DD) and weekday (0 Sunday) of `d` in New York.
function nyParts(d: Date): { date: string; weekday: number; minutes: number } {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const hour = Number(get("hour")) % 24;
  return {
    date: `${get("year")}-${get("month")}-${get("day")}`,
    weekday: days.indexOf(get("weekday")),
    minutes: hour * 60 + Number(get("minute")),
  };
}

export type UsSession = { open: boolean; text: string };

// Where the US session is at `now`, said for someone in India. `holidays` are NYSE
// holiday dates (YYYY-MM-DD); weekends are always closed. 09:30-16:00 New York.
export function usSession(now: Date, holidays: readonly string[] = []): UsSession {
  const p = nyParts(now);
  const trading = p.weekday >= 1 && p.weekday <= 5 && !holidays.includes(p.date);
  const openAt = 9 * 60 + 30;
  const closeAt = 16 * 60;
  if (trading && p.minutes >= openAt && p.minutes < closeAt) {
    const left = closeAt - p.minutes;
    return { open: true, text: `US market open: closes in ${Math.floor(left / 60)}h ${left % 60}m (16:00 New York)` };
  }
  // Find the next open: today if before 09:30 on a trading day, else the next trading day.
  for (let step = 0; step < 10; step++) {
    const probe = new Date(now.getTime() + step * 86_400_000);
    const q = nyParts(probe);
    const isTrading = q.weekday >= 1 && q.weekday <= 5 && !holidays.includes(q.date);
    if (!isTrading) continue;
    if (step === 0 && p.minutes >= openAt) continue;
    const minutesAway = step * 24 * 60 + (openAt - p.minutes);
    const at = new Date(now.getTime() + minutesAway * 60_000);
    const hours = Math.floor(minutesAway / 60);
    return {
      open: false,
      text: `US market opens in ${hours}h ${minutesAway % 60}m (09:30 New York, ${hm(at, "Asia/Kolkata")} IST)`,
    };
  }
  return { open: false, text: "US market closed" };
}

// "pass"/"warn"/"fail" to a badge tone.
export const qualityTone = (status: string | null | undefined): "good" | "warn" | "bad" | "neutral" =>
  status === "pass" ? "good" : status === "warn" ? "warn" : status === "fail" ? "bad" : "neutral";

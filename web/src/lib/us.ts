// The US instance's API (decision 0021, docs/plans/US5.md). Server-side only: the US
// backend has its own URL and token (JERON_API_URL_US, JERON_US_API_TOKEN), so a US
// page can never read India's data, and India's pages never read the US's.

import { tokenFrom } from "./api-token";

export const usApiUrl = () => process.env.JERON_API_URL_US ?? "http://localhost:8001";

function usHeaders(): Record<string, string> {
  const token = tokenFrom("JERON_US_API_TOKEN", "JERON_US_API_TOKEN_FILE");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export type UsResult<T> = { ok: true; data: T } | { ok: false; error: string };

export async function getUsJson<T>(path: string): Promise<UsResult<T>> {
  try {
    const res = await fetch(`${usApiUrl()}${path}`, { headers: usHeaders(), cache: "no-store" });
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      return { ok: false, error: typeof body?.detail === "string" ? body.detail : `HTTP ${res.status}` };
    }
    return { ok: true, data: (await res.json()) as T };
  } catch {
    return {
      ok: false,
      error: "The US instance is not running. Start it with: docker compose --profile us up -d",
    };
  }
}

export type UsDataReport = {
  date: string;
  status: "pass" | "warn" | "fail";
  members: number | null;
  with_bar: number | null;
  coverage: number | null;
  problems: string[];
  warnings: string[];
  missing: string[];
};

export type UsScanRow = { rank: number; symbol: string; score: number; close: number; sector: string | null };

export type UsScan = {
  date: string;
  status: string;
  universe_size: number;
  reasons: string[];
  exclusions: Record<string, { count: number; symbols: string[] }>;
  rows: UsScanRow[];
};

export type UsPaperAccount = {
  strategy_key: string;
  strategy_version: string;
  research_only: boolean;
  start_date: string;
  as_of: string | null;
  capital: number | null;
  equity: number | null;
  return_pct: number | null;
  max_drawdown_pct: number | null;
  open_positions: number | null;
  closed_trades: number | null;
};

export type UsSignal = {
  ticker: string;
  strategy_version: string;
  research_only: boolean;
  entry_low: number | null;
  entry_high: number | null;
  valid_until: string | null;
  stop: number | null;
  t1: number | null;
  shares: number | null;
};

export type UsGateT = {
  window: [string, string];
  strategy_pre_tax: number;
  strategy_indian_tax: number;
  strategy_after_tax: number;
  spy_after_tax?: number;
  passed: boolean | null;
  note?: string;
};

export type UsBacktest = {
  run_id: number;
  strategy_version: string;
  strategy_name: string;
  created_at: string | null;
  label: string | null;
  trades: number | null;
  expectancy_r: number | null;
  profit_factor: number | null;
  cagr: number | null;
  max_drawdown_pct: number | null;
  benchmark_cagr: number | null;
  gates_passed: number;
  gates_total: number;
  gate_t: UsGateT | null;
  live_eligible: boolean;
};

export type UsOverview = {
  market: "us";
  instance: { name: string; currency: string; timezone: string; session_open: string; session_close: string; benchmark: string };
  data: UsDataReport | null;
  scan: UsScan | null;
  paper: UsPaperAccount[];
  signals: { date: string | null; rows: UsSignal[] };
  backtests: UsBacktest[];
  baseline: string;
  backups: { newest: string | null; newest_at: string | null; count: number; restore_ok: boolean | null; problem: string | null } | null;
};

export type UsPosition = {
  entry_id: number;
  symbol: string;
  shares: number;
  avg_entry: number | null;
  last_close: number | null;
  last_close_date: string | null;
  value: number | null;
  pnl: number | null;
  stop: number | null;
  action: string;
  first_buy: string | null;
};

export type UsLotTax = {
  symbol: string;
  bought: string;
  shares: number;
  gain: number;
  long_term_on: string;
  days_left: number;
  tax_now: number;
  tax_after: number;
};

export type UsPortfolio = { as_of: string; positions: UsPosition[]; value: number; lots: UsLotTax[]; notes: string[] };

export const usCli = (job: string) => `docker compose exec backend-us python -m app.cli ${job}`;

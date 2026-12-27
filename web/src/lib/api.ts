// Server-side calls to the Jeron backend. JERON_API_URL is read at request time,
// so the same build works locally and inside Docker Compose.
export const apiUrl = () => process.env.JERON_API_URL ?? "http://localhost:8000";

import { tokenFrom } from "./api-token";

// The token the backend requires (backend/app/api/security.py): JERON_API_TOKEN, else the
// file the backend made (lib/api-token.ts). Server-side only: no NEXT_PUBLIC_ prefix, and
// client components import this module's types alone.
export function apiHeaders(extra?: Record<string, string>): Record<string, string> {
  const token = tokenFrom("JERON_API_TOKEN", "JERON_API_TOKEN_FILE");
  return { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...extra };
}

export type Health = { status: "ok" | "degraded"; database: "ok" | "unreachable" };

export async function fetchHealth(): Promise<Health | null> {
  try {
    const res = await fetch(`${apiUrl()}/health`, { headers: apiHeaders(), cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as Health;
  } catch {
    return null;
  }
}

// --- Market data (M1) -------------------------------------------------------------

export type QualityStatus = "pass" | "warn" | "fail";

export type QualitySummary = {
  trade_date: string;
  status: QualityStatus;
  reasons: string[];
};

export type DataStatus = {
  coverage: { source: string; first_date: string | null; last_date: string | null; days: number }[];
  instruments: number;
  corporate_actions: number;
  latest_quality: QualitySummary | null;
  scan_allowed: boolean;
};

export type QualityCheck = {
  name: string;
  status: QualityStatus;
  message: string;
  items: Record<string, string>[];
  item_count: number;
};

export type QualityReport = QualitySummary & { checks: QualityCheck[] };

export type Prices = { open: string; high: string; low: string; close: string; volume: number };

export type SpotRow = {
  trade_date: string;
  series: string;
  raw: Prices;
  prev_close: string | null;
  second_source_close: string | null;
  diff_pct: string | null;
  close_mismatch: boolean;
  factor: string;
  adjusted: Prices;
  ema20: number | null;
  ema50: number | null;
  ema200: number | null;
  rsi14: number | null;
  atr14: number | null;
  macd: number | null;
  macd_signal: number | null;
  adx14: number | null;
};

export type AdjustmentLogEntry = {
  ex_date: string;
  action_type: string;
  description: string;
  source: string;
  factor: string | null;
  applied: boolean;
  price_confirms: boolean | null;
  confirmed_by_second_source: boolean | null;
};

export type SpotCheck = {
  symbol: string;
  requested_date: string;
  include_dividends: boolean;
  rows: SpotRow[];
  adjustments: AdjustmentLogEntry[];
  notes: string[];
};

// --- Scanner (M2) -------------------------------------------------------------------

export type ScanRunSummary = {
  id: number;
  trade_date: string;
  score_version: string;
  status: "ok" | "blocked";
  universe_size: number;
  duration_seconds: string | null;
  reasons: string[];
  created_at: string;
};

export type ScanComponent = {
  key: string;
  label: string;
  value: number | null;
  points: number;
  max_points: number;
};

export type ScanIndicators = {
  sessions: number;
  close: number;
  rsi14: number | null;
  adx14: number | null;
  atr_pct: number | null;
  volume_ratio: number | null;
  below_52w_high_pct: number;
  return_3m: number | null;
  rs_3m: number | null;
  rs_6m: number | null;
  support: number | null;
  resistance: number | null;
  [key: string]: number | null;
};

export type ScanResult = {
  rank: number;
  symbol: string;
  score: string;
  close: string;
  in_nifty500: boolean;
  sector: string | null;
  components: ScanComponent[];
  indicators: ScanIndicators;
};

export type ScanExclusion = { rule: string; label: string; count: number; symbols: string[] };

export type ScanView = {
  run: ScanRunSummary;
  details: {
    candidates?: number;
    exclusions?: ScanExclusion[];
    notes?: string[];
    security_list_date?: string | null;
    asm_list_date?: string | null;
    reasons?: string[];
  };
  total_results: number;
  results: ScanResult[];
};

// --- Backtests (M3) -----------------------------------------------------------------

export type TradeStats = {
  trades: number;
  wins: number;
  win_rate: number;
  avg_r: number;
  expectancy_r: number;
  profit_factor: number | string;
  net_pnl: number;
  avg_win_r: number;
  avg_loss_r: number;
  avg_sessions: number;
};

// backend app/backtest/stats.py risk_profile
export type RiskProfile = {
  sortino: number;
  max_losing_streak: number;
  max_winning_streak: number;
  longest_underwater_sessions: number;
  max_drawdown_sessions: number;
  recovery_sessions: number | null; // null: not recovered by the end of the period
  exposure_pct: number;
  trades_per_year: number;
  turnover: number;
};

export type CurveStats = {
  start_value: number;
  end_value: number;
  total_return: number;
  cagr: number;
  max_drawdown_pct: number;
  sharpe: number;
  volatility: number;
  sessions: number;
};

export type Gate = { key: string; label: string; value: string; passed: boolean };

export type BacktestRunSummary = {
  id: number;
  strategy_key: string;
  strategy_version: string;
  strategy_name: string;
  tier: string;
  data_start: string;
  data_end: string;
  oos_start: string;
  holdout_start: string;
  live_eligible: boolean;
  fingerprint: string;
  created_at: string;
  trades: TradeStats;
  curve: CurveStats;
  gates: Gate[];
};

export type TaxView = {
  pre_tax_pnl: number;
  interest?: number; // engine-v2 onwards: idle cash at a liquid-fund rate
  estimated_tax: number;
  post_tax_pnl: number;
  years: { fy: string; stcg: number; ltcg: number; dividends: number; interest?: number; tax: number; loss_carried: number }[];
};

export type BacktestSummary = {
  periods: { data: string[]; first_tradable: string; out_of_sample: string[]; holdout: string[] };
  out_of_sample: {
    trades: TradeStats;
    curve: CurveStats;
    // Missing on runs made before 2026-10-25.
    profile?: RiskProfile;
    benchmark: CurveStats;
    by_year: Record<string, TradeStats>;
    by_regime: Record<string, TradeStats>;
    yearly_returns: Record<string, number>;
    benchmark_yearly_returns: Record<string, number>;
    deflated_sharpe: number;
    variants_tried: number;
    tax: TaxView;
  };
  holdout: { trades: TradeStats; curve: CurveStats; profile?: RiskProfile; benchmark: CurveStats };
  gates: Gate[];
  // M8 part 2: idle cash in Nifty 500 instead of a liquid fund; never in the gates.
  // Missing on runs made before it.
  cash_sweep?: { out_of_sample: CurveStats; holdout: CurveStats; note: string };
  schedule: { from: string; variant: string; params: Record<string, number> }[];
  skipped_entries: Record<string, number>;
  exit_reasons: Record<string, number>;
  brake_events: { date: string; event: string }[];
  rules: string[];
  notes: string[];
  live_eligible: boolean;
  // The confidence engine (decision 0018); missing on runs made before 2026-10-26.
  confidence?: Confidence;
  pnl_breakdown?: { out_of_sample: PnlBreakdown; holdout: PnlBreakdown };
  provenance?: { code: string; git: string | null; data: string; data_end: string; settings: string };
};

export type Interval = { estimate: number | null; low: number | null; high: number | null };

export type EvidenceRating = "strong" | "moderate" | "weak" | "insufficient";

export type EvidenceCheck = { key: string; label: string; value: string; passed: boolean | null };

export type Evidence = { rating: EvidenceRating; summary: string; checks: EvidenceCheck[]; notes: string[] };

export type Confidence = {
  version: string;
  level: number;
  resamples: number;
  out_of_sample: {
    trades: number;
    expectancy_r: Interval;
    profit_factor: Interval;
    win_rate: Interval;
    positive_share: number;
  } | null;
  holdout: Confidence["out_of_sample"];
  curve: { max_drawdown_pct: Interval; cagr: Interval; drawdown_95_pct: number; block_sessions: number } | null;
  order: { losing_streak_median: number; losing_streak_95: number; drawdown_r_median: number; drawdown_r_95: number } | null;
  concentration: {
    trades: number;
    total_r: number;
    top_share: number | null;
    without_top_r: number | null;
    best_year: string | null;
    without_best_year_r: number | null;
    best_sector: string | null;
    best_sector_share: number | null;
    without_best_sector_r: number | null;
    sectors_known: number;
  } | null;
  scenarios: { key: string; label: string; trades: number; expectancy_r: number; profit_factor: number | string }[];
  grid: { label: string; trades: number; expectancy_r: number; chosen: boolean }[];
  evidence: Evidence;
};

export type PnlBreakdown = {
  before_slippage: number;
  slippage: number;
  gross_pnl: number;
  charges: number;
  dividends: number;
  net_pnl: number;
};

export type StrategyStatus = "research" | "paper" | "small capital" | "approved" | "retired";

export type StrategyHealth = {
  verdict: "too early" | "on track" | "ordinary variance" | "watch" | "deteriorating";
  detail: string;
  trades: number;
  expectancy_r: number | null;
  percentile: number | null;
  backtest_expectancy_r: number | null;
  flags: { key: string; text: string }[];
  false_retirement: number | null;
};

export type StrategyRow = {
  key: string;
  version: string;
  name: string;
  tier: string;
  status: { status: StrategyStatus; since: string | null; reason: string; set_by: "jeron" | "owner" };
  run_id: number | null;
  run_date: string | null;
  live_eligible: boolean;
  failed_gates: string[];
  evidence: Evidence | null;
  account_id: number | null;
  stage: string | null;
  paper_gate: { name: string; status: string; detail: string } | null;
  real_gate: { name: string; status: string; detail: string } | null;
  health: StrategyHealth | null;
  history: { status: StrategyStatus; reason: string; set_by: string; at: string }[];
};

export type EquityPoint = {
  date: string;
  equity: number;
  drawdown_pct: number;
  benchmark: number | null;
  sweep?: number;
};

export type BacktestVariant = {
  window: string;
  label: string;
  params: Record<string, number>;
  train_start: string;
  train_end: string;
  trades: number;
  expectancy_r: string;
  sharpe: string;
  chosen: boolean;
};

export type BacktestView = {
  run: BacktestRunSummary;
  summary: BacktestSummary;
  equity: EquityPoint[];
  variants: BacktestVariant[];
  runs_of_strategy: number;
};

export type BacktestTrade = {
  seq: number;
  segment: "oos" | "holdout";
  symbol: string;
  variant: string;
  signal_date: string;
  entry_date: string;
  exit_date: string;
  entry_price: string;
  stop_price: string;
  target_price: string;
  exit_price: string;
  shares: number;
  exit_reason: string;
  gross_pnl: string;
  charges: string;
  dividends: string;
  net_pnl: string;
  r_multiple: string;
  regime: string;
  score: string;
  sessions: number;
  open_at_end: boolean;
};

export type SamplePick = { symbol: string; trade_date: string; reason: string };

// --- Signals and paper trading (M4) ----------------------------------------------------

export type PaperAccountSummary = {
  as_of?: string;
  equity?: number;
  return_pct?: number;
  drawdown_pct?: number;
  max_drawdown_pct?: number;
  heat_pct?: number;
  open_positions?: number;
  pending_orders?: number;
  closed_trades?: TradeStats;
  skipped_today?: Record<string, number>;
  brake_events?: { date: string; event: string }[];
  notes?: string[];
};

export type PaperAccount = {
  id: number;
  strategy_key: string;
  strategy_version: string;
  strategy_name: string;
  tier: string;
  params_label: string;
  backtest_run_id: number;
  live_eligible: boolean;
  stage: "paper" | "research only";
  start_date: string;
  last_date: string | null;
  capital: string;
  status: string;
  rules: Record<string, unknown>;
  summary: PaperAccountSummary;
};

export type PaperTrade = {
  seq: number;
  signal_id: string | null;
  ticker: string;
  status: "open" | "closed";
  signal_date: string;
  entry_date: string;
  entry_price: string;
  initial_stop: string;
  target_t1: string;
  shares: number;
  current_stop: string | null;
  last_close: string | null;
  shares_held: number;
  exit_date: string | null;
  exit_price: string | null;
  exit_reason: string | null;
  charges: string;
  dividends: string;
  net_pnl: string;
  r_multiple: string;
  sessions: number;
  exits: { date: string; price: string; shares: number; reason: string }[];
};

export type PaperDay = {
  trade_date: string;
  equity: string;
  drawdown_pct: string;
  heat_pct: string;
  open_positions: number;
};

// The spec's section 4 schema, as the backend stores it (prices as strings).
export type SignalPayload = {
  signal_id: string;
  created_at: string;
  data_as_of: string;
  ticker: string;
  setup_name: string;
  strategy_version: string;
  tier: string;
  direction: "long";
  why: string[];
  entry_zone: { low: string; high: string; valid_until: string };
  stop: { price: string; type: string; reason: string };
  targets: { t1: string; t2: string; basis: string };
  risk_reward_t1: string;
  risk_reward_t2: string;
  expected_holding: { min_days: number; max_days: number };
  shares: number;
  capital_at_risk: string;
  exit_plan: string;
  time_stop_days: number;
  invalidation: string;
  event_risk: string;
  conviction: number;
  brains_breakdown: {
    technical: string;
    fundamental: string | null;
    news: string | null;
    combined: string;
  };
  backtest_stats: {
    trades: number;
    win_rate: string;
    avg_R: string;
    expectancy_R: string;
    profit_factor: string | null;
    max_drawdown_pct: string;
    period: string;
  };
  research_only: boolean;
  notes: string[];
};

export type SignalView = {
  signal_id: string;
  version: number;
  account_id: number;
  strategy_key: string;
  ticker: string;
  signal_date: string;
  research_only: boolean;
  late: boolean;
  created_at: string;
  payload: SignalPayload;
};

export type PaperAccountView = {
  account: PaperAccount;
  open_trades: PaperTrade[];
  closed_trades: PaperTrade[];
  days: PaperDay[];
  signals: SignalView[];
};

// --- Paper review (docs/plans/paper-review-v1.md): simulated results only ------------

export type ReviewTrade = {
  seq: number;
  ticker: string;
  signal_date: string;
  entry_date: string;
  entry_price: string;
  initial_stop: string;
  target_t1: string;
  shares: number;
  exit_date: string | null;
  exit_price: string | null;
  exit_reason: string | null;
  charges: string;
  net_pnl: string;
  r: number;
  sessions: number;
  sector: string | null;
  score: number | null;
  why: string[];
  current_stop?: string | null;
  last_close?: string | null;
  shares_held?: number;
  value?: number;
  pct_of_equity?: number | null;
};

export type ReviewGroup = {
  dimension: string;
  label: string;
  value: string;
  trades: number;
  win_rate: number;
  avg_r: number;
  interval: [number, number] | null;
  net_pnl: number;
  loss_r: number;
};

export type MissedLine = { count: number; measured: number; avg_move_r: number | null; share_up: number | null };

export type CurveNumbers = {
  total_return: number;
  cagr: number;
  max_drawdown_pct: number;
  sharpe: number;
  volatility: number;
  sessions: number;
};

export type Proposal = {
  id: number;
  strategy_version: string;
  account_id: number;
  dimension: string;
  group_value: string;
  text: string;
  evidence: { review_version: string; group: ReviewGroup; rest: ReviewGroup };
  created_at: string;
  status: "proposed" | "passed backtest" | "failed backtest" | "could not test";
  backtest: {
    reason?: string;
    data?: [string, string];
    out_of_sample_from?: string;
    holdout?: [string, string];
    base?: Record<string, number>;
    filtered?: Record<string, number>;
    fails?: string[];
  } | null;
  validated_at: string | null;
  forward: {
    since: string;
    trades: number;
    skipped: { trades: number; avg_r: number | null; net_pnl: number };
    kept: { trades: number; avg_r: number | null; net_pnl: number };
  } | null;
  forward_at: string | null;
};

export type PaperReview = {
  journal: {
    open: ReviewTrade[];
    closed: ReviewTrade[];
    allocation: {
      equity: number;
      invested: number;
      cash: number;
      cash_pct: number | null;
      sectors: { sector: string; value: number; pct_of_equity: number | null }[];
    };
  };
  performance: {
    trades: {
      trades: number;
      wins: number;
      win_rate: number | null;
      avg_win_r: number | null;
      avg_loss_r: number | null;
      payoff_ratio: number | null;
      expectancy_r: number | null;
      expectancy_interval: [number, number] | null;
      sample_note: string | null;
      profit_factor: number | null;
      net_pnl: number;
      charges: number;
      charges_pct_of_gains: number | null;
      avg_sessions: number | null;
    };
    curve: CurveNumbers | null;
    profile: {
      sortino: number;
      max_losing_streak: number;
      max_winning_streak: number;
      longest_underwater_sessions: number;
      exposure_pct: number;
      trades_per_year: number;
    } | null;
    benchmark: CurveNumbers | null;
    excess_return: number | null;
    cash_rate_pct: number | null;
    backtest: {
      trades: TradeStats | null;
      max_drawdown_pct: number | null;
      sharpe: number | null;
      holdout: TradeStats | null;
    } | null;
  };
  plan: {
    exits: { exit: string; trades: number; avg_r: number; net_pnl: number }[];
    best: ReviewTrade[];
    worst: ReviewTrade[];
    false_signals: { trades: number; share: number | null; rule: string; tickers: string[] };
    gap_through: { trades: number; rule: string; rows: ReviewTrade[] };
    missed: { forward_sessions: number; taken: MissedLine; skipped: Record<string, MissedLine> } | null;
    deviations: { late_signals: number; replay_changes: string[]; rejected_signals: string[]; note: string };
  };
  root_causes: {
    dimensions: {
      dimension: string;
      groups: ReviewGroup[];
      loss_concentration: { value: string; share: number | null };
    }[];
    big_losses: { ticker: string; entry_date: string; r: number; exit_reason: string | null; context: Record<string, unknown> }[];
    no_context: number;
  };
  observations: string[];
  limitations: string[];
  proposals: Proposal[];
  proposals_tested_all: number;
  audit_events: number;
  review_version: string;
};

export type PaperReviewView = { account: PaperAccount; days: PaperDay[]; review: PaperReview };

export type AuditEvent = {
  kind: "signal" | "entry" | "partial_exit" | "exit" | "skip";
  event_date: string;
  ticker: string;
  ref: string;
  detail: Record<string, unknown>;
  recorded_at: string;
};

export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: string };

export async function getJson<T>(path: string): Promise<ApiResult<T>> {
  try {
    const res = await fetch(`${apiUrl()}${path}`, { headers: apiHeaders(), cache: "no-store" });
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${res.status}`;
      return { ok: false, error: detail };
    }
    return { ok: true, data: (await res.json()) as T };
  } catch {
    return { ok: false, error: "The backend is not reachable" };
  }
}

// --- Journal, dashboard, stock page and alerts (M5) --------------------------------

export type SignalBrief = {
  signal_id: string;
  ticker: string;
  signal_date: string;
  strategy_key: string;
  research_only: boolean;
  setup_name: string;
  conviction: number;
  entry_low: string;
  entry_high: string;
  valid_until: string;
  stop: string;
  t1: string;
  t2: string;
  shares: number;
  capital_at_risk: string;
  event_risk?: string;
};

export type JournalFill = {
  id: number;
  trade_date: string;
  side: "buy" | "sell";
  shares: number;
  price: string;
  charges: string;
  charges_estimated: boolean;
  source: "manual" | "tradebook" | "telegram";
};

export type TradebookImport = {
  added: number;
  already: number;
  to_signals: number;
  new_entries: number;
  skipped: Record<string, number>;
  problems: string[];
};

export type JournalPosition = {
  status: "no fills" | "open" | "closed";
  bought: number;
  sold: number;
  held: number;
  avg_entry: string | null;
  avg_exit: string | null;
  first_date: string | null;
  last_date: string | null;
  charges: string;
  realised_pnl: string;
  open_pnl: string | null;
  initial_risk: string | null;
  r_multiple: string | null;
};

export type JournalEntry = {
  id: number;
  ticker: string;
  strategy_key: string | null;
  decision: "taken" | "skipped" | "modified";
  reason: string;
  stop: string | null;
  own_stop: boolean;
  followed_plan: boolean | null;
  notes: string;
  plan_id?: number | null;
  created_at: string;
  updated_at: string;
  signal: SignalBrief | null;
  fills: JournalFill[];
  last_close: string | null;
  last_close_date: string | null;
  position: JournalPosition;
  // Set when a split or bonus since the buy restated the shares and prices.
  basis_note?: string | null;
};

export type JournalStats = {
  strategy_key: string | null;
  signals: number;
  pending: number;
  taken: number;
  skipped: number;
  modified: number;
  open: number;
  closed: number;
  wins: number;
  win_rate: string | null;
  avg_r: string | null;
  profit_factor: string | null;
  net_pnl: string;
  avg_holding_days: string | null;
  followed: number;
  deviated: number;
  followed_avg_r: string | null;
  deviated_avg_r: string | null;
  // The 95% range of avg_r, and a note when the sample is too small to judge.
  avg_r_low?: string | null;
  avg_r_high?: string | null;
  sample_note?: string | null;
};

export type JournalView = {
  entries: JournalEntry[];
  pending: SignalBrief[];
  stats: JournalStats[];
};

export type SignalJournal = {
  signal: SignalBrief;
  payload: SignalPayload;
  entry: JournalEntry | null;
};

export type AlertRecord = {
  id: number;
  key: string;
  kind: "signal" | "digest" | "test";
  trade_date: string | null;
  signal_id: string | null;
  status: "sent" | "failed";
  channel: string | null;
  error: string | null;
  attempts: number;
  sent_at: string | null;
  created_at: string;
  text: string;
};

export type Dashboard = {
  as_of: string | null;
  quality: QualitySummary | null;
  scan: {
    trade_date: string;
    status: string;
    universe_size: number;
    reasons: string[];
    top: { symbol: string; score: string; close: string }[];
  } | null;
  regime: { regime: "bull" | "bear" | "sideways"; rule: string; risk_off: boolean } | null;
  signals: SignalBrief[];
  accounts: {
    id: number;
    strategy_key: string;
    stage: "paper" | "research only";
    equity: string;
    return_pct: string;
    open_positions: number;
    heat_pct: string;
    drawdown_pct: string;
  }[];
  paper_positions: {
    account_id: number;
    strategy_key: string;
    research_only: boolean;
    ticker: string;
    entry_date: string;
    entry_price: string;
    current_stop: string | null;
    last_close: string | null;
    shares_held: number;
    r_multiple: string;
    net_pnl: string;
  }[];
  journal_positions: JournalEntry[];
  pending: SignalBrief[];
  alerts: { telegram: boolean; email: boolean; research_signals: boolean };
  last_summary: AlertRecord | null;
  // Next results board meeting (within 30 days of as_of) per signal ticker.
  results_ahead?: Record<string, string>;
};

export type Candle = {
  time: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: number;
  factor: string;
  ema50: number | null;
  ema200: number | null;
  // The Nifty 500's close that day, for the line against the index; null if not loaded.
  nifty500?: number | null;
};

export type StockSignal = {
  signal: SignalBrief;
  chart: { entry_low: string; entry_high: string; stop: string; t1: string; t2: string };
  payload: SignalPayload;
};

export type StockView = {
  symbol: string;
  name: string | null;
  series: string;
  sector: string | null;
  industry: string | null;
  candles: Candle[];
  scores: { trade_date: string; score: string; rank: number }[];
  latest_scan: {
    trade_date: string;
    score: string;
    rank: number;
    in_nifty500: boolean;
    components: ScanComponent[];
    indicators: Record<string, number | null>;
  } | null;
  signals: StockSignal[];
  paper_trades: {
    account_id: number;
    strategy_key: string;
    status: "open" | "closed";
    entry_date: string;
    entry_price: string;
    exit_date: string | null;
    exit_price: string | null;
    exit_reason: string | null;
    r_multiple: string;
  }[];
  journal: JournalEntry[];
};

// Writes go through Next.js server actions, so only the server calls these.
export async function sendJson<T>(
  method: "POST" | "PUT" | "DELETE",
  path: string,
  body?: unknown,
): Promise<ApiResult<T>> {
  try {
    const res = await fetch(`${apiUrl()}${path}`, {
      method,
      headers: apiHeaders(body === undefined ? undefined : { "Content-Type": "application/json" }),
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
    if (!res.ok) {
      const data = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      const detail =
        typeof data?.detail === "string"
          ? data.detail
          : Array.isArray(data?.detail)
            ? data.detail.map((d: { msg?: string }) => d.msg ?? "").join("; ")
            : `HTTP ${res.status}`;
      return { ok: false, error: detail };
    }
    return { ok: true, data: (await res.json()) as T };
  } catch {
    return { ok: false, error: "The backend is not reachable" };
  }
}

export type CompareRecord = {
  trades: number;
  win_rate: number | null;
  expectancy_r: number | null;
  profit_factor: number | null;
  avg_sessions: number | null;
  max_drawdown: number | null;
  drawdown_unit: "%" | "R";
  start: string | null;
  end: string | null;
};

export type CompareGate = { name: string; status: "passed" | "failed" | "not yet"; detail: string };

export type StrategyCompare = {
  account_id: number | null;
  strategy_key: string | null;
  strategy_version: string | null;
  params_label: string | null;
  live_eligible: boolean;
  account_status: string | null;
  backtest_run_id: number | null;
  backtest: CompareRecord | null;
  paper: CompareRecord | null;
  real: CompareRecord;
  paper_gate: CompareGate | null;
  real_gate: CompareGate | null;
  paper_range: [number, number] | null;
  real_range: [number, number] | null;
  stage: string;
  divergence: {
    pairs: number;
    slippage_r: number | null;
    late_days: number | null;
    exit_gap_r: number | null;
    skipped: number;
    skipped_r: number;
    skipped_winners: number;
    causes: string[];
  } | null;
  early_warning: string | null; // last 20 paper trades below the backtest's 5th percentile
};

// --- Market mood and portfolio (UI phase 1) --------------------------------------------

export type MoodMode = "attack" | "normal" | "defend";

export type MarketMood = {
  day: string;
  mode: MoodMode;
  reason: string;
  risk_multiplier: number;
  rule: string;
  breadth: {
    stocks: number;
    above_ema200: number;
    pct_above_ema200: number | null;
    nifty500_stocks: number;
    nifty500_above_ema200: number;
    nifty500_pct_above_ema200: number | null;
    new_highs: number;
    new_lows: number;
  };
  regime: {
    day: string;
    regime: "bull" | "bear" | "sideways";
    risk_off: boolean;
    nifty50: number | null;
    nifty50_ema200: number | null;
    nifty50_below: boolean;
    vix: number | null;
    vix_top_decile: number | null;
    vix_high: boolean;
  } | null;
  sectors: {
    sector: string;
    stocks: number;
    median_return_6m: number | null;
    pct_above_ema200: number | null;
  }[];
};

export type Holding = {
  entry_id: number;
  ticker: string;
  strategy_key: string | null;
  sector: string | null;
  shares: number;
  avg_entry: string;
  last_close: string | null;
  last_close_date: string | null;
  stop: string | null;
  initial_stop: string | null;
  value: string | null;
  pnl: string | null;
  r_multiple: string | null;
  open_risk: string | null;
  give_back: string | null;
  stop_distance_pct: string | null;
  first_date: string;
  days_held: number;
  sessions_held: number | null;
  action: "hold" | "sell half" | "sell all" | null;
  reason: string | null;
  problem: string | null;
  events: string[];
  notes: string[];
  // The broker's stop order (GTT sell) after the next open: shares at `stop`.
  broker_shares: number | null;
  // The stop before the last close, when that close raised it: change the GTT.
  stop_raised_from: string | null;
};

// The real account's guardrails, as the trade plan applies them (backend app/plan/calc.py).
export type AccountGuardrails = {
  as_of: string;
  equity: string;
  peak: string;
  drawdown_pct: string;
  drawdown_halve_pct: string;
  drawdown_pause_pct: string;
  brake: "normal" | "halved" | "paused";
  realised_today: string;
  realised_week: string;
  daily_loss_limit: string | null; // rupees; null when off
  weekly_loss_limit: string | null;
  entries_week: number;
  max_entries_week: number | null;
  limits_block: boolean;
  open_by_tier: Record<string, number>;
};

export type Portfolio = {
  day: string;
  data_as_of: string | null;
  expected: string;
  stale: boolean;
  holdings: Holding[];
  account: AccountGuardrails | null;
  totals: {
    positions: number;
    value: string;
    pnl: string;
    open_risk: string;
    heat_pct: string;
    give_back: string;
    without_stop: number;
    heat_warn_pct: string;
    heat_block_pct: string;
    sector_cap_pct: string;
    capital: string;
    sectors: { sector: string; positions: number; value: string; pct_of_capital: string; over_cap: boolean }[];
    warnings: string[];
    invested: string;
    pending_cost: string;
    idle_cash: string;
    cash_action: string | null; // park idle cash in a liquid fund, or free some up
    tax_notes: string[]; // long-term tax soon (sell now vs after); losses to book before 31 March
    // This financial year's long-term gains against the ₹1.25 lakh exemption.
    exemption: {
      year: number;
      label: string; // "2026-27"
      long_term: string;
      short_term: string;
      exemption: string;
      used: string;
      left: string;
      line: string;
    } | null;
  };
};

// --- Trade plan, watchlist and ranked stocks (UI phase 1b) ----------------------------

export type PlanCheck = {
  key: string;
  label: string;
  status: "pass" | "fail" | "warn";
  detail: string;
  hard: boolean;
};

export type PlanResult = {
  entry: string;
  stop: string;
  tier: "swing" | "positional" | "invest";
  shares: number;
  sized_by: string;
  risk_per_share: string;
  risk_amount: string;
  position_value: string;
  position_pct: string;
  target1: string;
  target2: string;
  reward_risk_t1: string | null;
  reward_risk_t2: string | null;
  round_trip_costs: string | null;
  slippage_pct: number;
  stop_distance_pct: string | null;
  stop_atr: string | null;
  heat_before_pct: string;
  heat_after_pct: string;
  heat_warn_pct: string;
  heat_block_pct: string;
  sector_before_pct: string;
  sector_after_pct: string;
  sector_cap_pct: string;
  risk_pct: number;
  risk_multiplier: number;
  checks: PlanCheck[];
  ok: boolean;
  blockers: string[];
};

export type SavedPlan = {
  id: number;
  ticker: string;
  signal_id: string | null;
  supersedes_id: number | null;
  tier: "swing" | "positional" | "invest";
  entry: string;
  stop: string;
  target1: string;
  target2: string;
  shares: number;
  risk_amount: string;
  position_value: string;
  reward_risk_t2: string;
  stop_distance_pct: string;
  mood: MoodMode | null;
  reason: string;
  data_as_of: string | null;
  details: Record<string, unknown>;
  checklist: string[];
  created_at: string;
};

export type PlanView = {
  stock: {
    symbol: string;
    name: string | null;
    sector: string | null;
    last_close: string | null;
    last_date: string | null;
    atr: number | null;
    avg_volume20: number | null;
    score: string | null;
    rank: number | null;
    in_scan: boolean;
  };
  signal: SignalBrief | null;
  defaults: { entry: string | null; stop: string | null; tier: "swing" | "positional" | "invest"; reason: string; stop_hint: string };
  mood: { day: string; mode: MoodMode; reason: string; risk_multiplier: number } | null;
  events: { results_date: string | null; results_line: string; blackout: boolean | null; ex_dates: string[] };
  capital: string;
  open_risk: string;
  plan: PlanResult | null;
  checklist: { key: string; label: string }[];
  saved: SavedPlan[];
};

export type WatchItem = {
  id: number;
  ticker: string;
  name: string | null;
  sector: string | null;
  alert_price: string | null;
  alert_direction: "above" | "below" | null;
  note: string;
  last_close: string | null;
  last_date: string | null;
  day_high: string | null;
  day_low: string | null;
  change_pct: string | null;
  pct_to_alert: string | null;
  below_52w_high_pct: string | null;
  score: string | null;
  rank: number | null;
  hit: boolean;
  alerted_on: string | null;
};

export type Watchlist = { day: string | null; items: WatchItem[]; hits: number };

export type RankedStock = {
  rank: number;
  symbol: string;
  name: string | null;
  sector: string | null;
  score: string;
  close: string;
  in_nifty500: boolean;
  return_6m: number | null;
  rs_6m: number | null;
  below_52w_high_pct: number | null;
  watched: boolean;
};

export type Ranked = {
  trade_date: string | null;
  sector: string | null;
  sort: "score" | "rs" | "return";
  total: number;
  offset: number;
  items: RankedStock[];
};

export type DealParty = {
  name: string;
  bought_quantity: number;
  sold_quantity: number;
  bought_value: string;
  sold_value: string;
  net_value: string;
  deals: number;
  days: number;
  kinds: ("bulk" | "block")[];
  last_day: string | null;
};

export type DealRow = {
  day: string;
  kind: "bulk" | "block";
  client: string;
  side: "buy" | "sell";
  quantity: number;
  price: string;
  value: string;
};

export type InsiderRow = {
  disclosed: string;
  person: string;
  category: string;
  side: "buy" | "sell";
  quantity: number;
  value: string | null;
  mode: string;
  on_market: boolean;
  traded_from: string | null;
  traded_to: string | null;
  before_pct: string | null;
  after_pct: string | null;
};

export type DataCoverage = { first: string | null; last: string | null; days: number; sessions: number | null };

// delivery-v1: GET /stocks/{symbol}/delivery (percent of each day's volume delivered).
export type StockDelivery = {
  latest_day: string | null;
  latest_pct: number | null;
  avg20_pct: number | null;
  avg120_pct: number | null;
  days: { day: string; pct: number }[];
};

export type StockDeals = {
  symbol: string;
  since: string;
  buyers: DealParty[];
  sellers: DealParty[];
  day_traders: DealParty[];
  deals: DealRow[];
  deal_count: number;
  insider: InsiderRow[];
  insider_count: number;
  insider_totals: {
    promoter_bought: string;
    promoter_sold: string;
    promoter_net: string;
    others_bought: string;
    others_sold: string;
    others_net: string;
    on_market: number;
    other_modes: number;
  };
  deals_coverage: DataCoverage;
  insider_coverage: DataCoverage;
};

// --- Settings ----------------------------------------------------------------------

export type SettingRow = {
  key: string;
  label: string;
  help: string;
  value: number | boolean;
  env_value: number | boolean;
  changed_at: string | null;
};

export type SettingsView = {
  settings: SettingRow[];
  setup: { telegram: boolean; email: boolean; news_provider: string; news_model: string; news_ready: boolean };
  news_spend: { since: string; spent_usd: string; cap_usd: string };
};

// --- Fundamentals (M6 part 2) ------------------------------------------------------

export type FundQuarter = {
  period_end: string;
  filed: string;
  consolidated: boolean;
  revenue: number | null;
  net_profit: number | null;
  eps: number | null;
};

export type StockFundamentals = {
  symbol: string;
  as_of: string;
  version: string;
  score: number | null;
  quality: number;
  valuation: number;
  rejected: string | null;
  facts: Record<string, number | null>;
  notes: string[];
  quarters: FundQuarter[];
  // fundamentals-v2 (docs/plans/fundamentals-v2.md): shown, not scored in fund-v1.
  financial?: boolean | null;
  health?: FundHealth;
};

export type FundCashFlowYear = { year_end: string; operating_cash_flow: number; profit: number | null };

export type FundHealth = {
  balance_sheet_as_of: string | null;
  roe: number | null;
  roce: number | null;
  debt_equity: number | null;
  ev_ebitda: number | null;
  equity: number | null;
  debt: number | null;
  cash: number | null;
  cash_flow: FundCashFlowYear[]; // newest first
  warnings: string[];
  notes: string[];
};

// --- The four sections (docs/plans/sections-v1.md) ----------------------------------

export type SectionKey = "swing" | "intraday" | "positional" | "invest";
export type SectionState = "live" | "research" | "untested" | "not_running";

export type SectionStrategy = {
  key: string;
  version: string;
  name: string;
  summary: string;
  tier: string;
  backtested: boolean;
  passed: boolean;
  gates_passed: number;
  gates_total: number;
  failed_gates: string[];
  oos_trades: number | null;
  oos_expectancy_r: number | null;
  run_id: number | null;
  account_id: number | null;
  account_status: string | null;
  retired_reason: string | null;
  paper_closed_trades: number;
  paper_return_pct: number | null;
  paper_open_positions: number;
  stage: string;
};

export type SignalCard = {
  signal_id: string;
  ticker: string;
  signal_date: string;
  strategy_key: string;
  research_only: boolean;
  setup_name: string;
  strategy_version: string;
  conviction: number;
  entry_low: string;
  entry_high: string;
  valid_until: string;
  stop: string;
  t1: string;
  t2: string;
  shares: number;
  cost: string;
  cost_pct: string;
  at_risk: string;
  at_risk_pct: string;
  what: string;
  when: string;
  how_much: string;
  cancel_if: string;
  why: string[];
  exit_plan: string;
  holding: string;
  event_risk: string;
  backtest: string;
  notes: string[];
};

export type SectionPosition = {
  account_id: number;
  strategy_key: string;
  research_only: boolean;
  ticker: string;
  entry_date: string;
  entry_price: string;
  current_stop: string | null;
  last_close: string | null;
  shares_held: number;
  r_multiple: string;
};

export type SectionSummary = {
  key: SectionKey;
  name: string;
  holding: string;
  about: string;
  tier: string | null;
  state: SectionState;
  headline: string;
  as_of: string | null;
  max_positions: number | null;
  live_signals: number;
  research_signals: number;
  open_positions: number;
  strategies: SectionStrategy[];
  needs: string[];
};

export type SectionDetail = SectionSummary & { signals: SignalCard[]; positions: SectionPosition[] };

// --- Setup page and news ------------------------------------------------------------

export type SetupStep = {
  key: string;
  title: string;
  state: "done" | "working" | "waiting" | "you";
  detail: string;
  todo: string[];
};

export type SetupStrategy = {
  key: string;
  version: string;
  name: string;
  tier: string;
  tested: string | null;
  live_eligible: boolean | null;
  paper: boolean;
};

export type AutopilotStep = { step: string; why: string; since?: string; at?: string; code?: number; log: string[] };

export type ImportsStatus = {
  pending: string[];
  running: { file: string; kind: string; since: string; log: string[] } | null;
  finished: { file: string; outcome: "done" | "failed"; at: string; log: string[] }[];
};

export type SetupView = {
  steps: SetupStep[];
  strategies: SetupStrategy[];
  autopilot: { now: AutopilotStep | null; last: AutopilotStep | null };
  imports: ImportsStatus;
};

export type NewsItem = {
  symbol: string;
  day: string;
  subject: string | null;
  text: string;
  event_type: string;
  sentiment: number | null;
  reason: string;
  material: boolean;
};

export type NewsView = {
  items: NewsItem[];
  labeller: string;
  labeller_ready: boolean;
  note: string | null;
  score: number | null;
};

// --- Explain a stock (decision 0016) ------------------------------------------------

export type BriefFact = {
  id: string;
  topic: string;
  label: string;
  value: string;
  kind: "data" | "calculated" | "model" | "rule";
  source: string;
  as_of: string | null;
  stance: "for" | "against" | "neutral";
  number: number | null; // the value as a number, when it is one
};

export type BriefCheck = { label: string; status: "pass" | "fail" | "unknown"; detail: string; facts: string[] };

export type StockBrief = {
  symbol: string;
  name: string | null;
  as_of: string | null;
  stale: boolean;
  facts: BriefFact[];
  why_in_scan: string[];
  supporting: string[];
  against: string[];
  cancels: string[];
  scenarios: Partial<Record<"bullish" | "neutral" | "bearish", string>>;
  checklist: BriefCheck[];
  unknowns: string[];
  setup: { state: string; still_valid: boolean; reasons: string[]; facts: string[] } | null;
  strategy: string | null; // the newest signal's strategy key
  research_only: boolean | null;
};

export type Performance = {
  symbol: string; // a stock, or "Nifty 500"
  sector: string | null;
  industry: string | null;
  returns: Record<"1M" | "3M" | "6M" | "1Y", number | null>; // %
  volatility: number | null; // % a year
  max_drawdown: number | null; // % worst fall from a high in the last year
  series: { time: string; value: number }[]; // rebased to 100 on the first day
};

export type CompareView = { briefs: StockBrief[]; performance: Performance[]; not_found: string[] };

export type Narration = {
  id: number;
  status: "ok" | "rejected" | "failed";
  model: string;
  prompt_version: string;
  question: string | null;
  points: { text: string; facts: string[] }[];
  problems: string[];
  cost_usd: string | null;
  created_at: string;
};

export type ExplainView = {
  brief: StockBrief;
  narration: Narration | null;
  writer: {
    ready: boolean;
    model: string | null;
    note: string | null;
    budget_cap_usd: string;
    budget_spent_usd: string;
  };
  prompt_version: string;
};

export type EquityCurve = {
  capital: string;
  points: { day: string; equity: string; drawdown_pct: string; index: string | null }[];
  peak: string | null;
  max_drawdown_pct: string;
  return_pct: string | null;
  index_return_pct: string | null;
  note: string;
};

// `/portfolio/risk` (backend app/portfolio/risk.py): history-based stress on the open
// positions. Not a forecast.
export type StockRisk = {
  ticker: string;
  value: number;
  weight_pct: number;
  beta: number | null;
  beta_sessions: number;
  volatility_pct: number | null;
  worst_gap_pct: number | null;
  worst_gap_day: string | null;
  planned_loss: number | null;
  gap_loss: number | null;
  beyond_stop: number | null;
};

export type PortfolioRisk = {
  as_of: string | null;
  equity: number;
  value: number;
  stocks: StockRisk[];
  book_beta: number | null;
  beta_sessions: number;
  shocks: { index_move_pct: number; loss: number; loss_pct: number }[];
  var_sessions: number;
  var95: number | null;
  var99: number | null;
  es97: number | null;
  worst_day: string | null;
  worst_day_loss: number | null;
  planned_loss: number;
  gap_loss: number;
  avg_correlation: number | null;
  corr_sessions: number;
  high_corr: number;
  high_pairs: { a: string; b: string; correlation: number }[];
  notes: string[];
};

// --- Company intelligence (docs/plans/company-intel-v1.md; backend app/api/intel.py) ---

export type IntelCoverage = { first: string | null; last: string | null; days: number };

export type StockMoney = {
  symbol: string;
  name: string | null;
  net_value: string;
  bought_value: string;
  sold_value: string;
  top_buyer: string | null;
  top_buyer_value: string;
  top_seller: string | null;
  top_seller_value: string;
  deals: number;
  block_deals: number;
  last_day: string;
};

export type BigDeal = {
  day: string;
  symbol: string;
  name: string | null;
  kind: string;
  client: string;
  side: string;
  quantity: number;
  price: string;
  value: string;
};

export type InsiderStock = {
  symbol: string;
  name: string | null;
  net_value: string;
  bought_value: string;
  sold_value: string;
  promoter_bought: string;
  promoter_sold: string;
  buyers: number;
  sellers: number;
  trades: number;
  other_modes: number;
  cluster: boolean;
  last_disclosed: string;
};

export type MarketMoney = {
  since: string;
  day: string;
  scope: string;
  scope_words: string;
  buying: StockMoney[];
  selling: StockMoney[];
  biggest: BigDeal[];
  insider_buying: InsiderStock[];
  promoter_selling: InsiderStock[];
  day_trader_deals: number;
  deals_coverage: IntelCoverage;
  insider_coverage: IntelCoverage;
};

export type PulseItem = {
  day: string;
  event_type: string;
  sentiment: number;
  reason: string;
  subject: string | null;
  text: string;
  verdict_pct: number | null;
};

export type CompanyPulse = {
  symbol: string;
  name: string | null;
  score: number;
  good: number;
  bad: number;
  latest: string;
  best: PulseItem | null;
  worst: PulseItem | null;
};

export type NewsPulse = {
  since: string;
  day: string;
  scope: string;
  scope_words: string;
  event_type: string | null;
  positive: CompanyPulse[];
  negative: CompanyPulse[];
  companies: number;
  labelled: number;
  labeller_ready: boolean;
  note: string | null;
};

export type DateAhead = {
  day: string;
  symbol: string;
  name: string | null;
  kind: string;
  what: string;
  tags: string[];
  mine: "held" | "watched" | null;
};

export type PlanItem = { day: string; subject: string | null; text: string; sentiment: number | null; reason: string };

export type StockPlans = {
  symbol: string;
  since: string;
  groups: { group: string; name: string; items: PlanItem[] }[];
  ahead: DateAhead[];
};

export type MarketCalendar = {
  start: string;
  end: string;
  scope: string;
  scope_words: string;
  dates: DateAhead[];
  counts: Record<string, number>;
  tag_names: Record<string, string>;
};

// --- Shareholding (docs/plans/shareholding-v1.md; backend app/api/shareholding.py) ---

export type ShareholdingQuarter = {
  quarter_end: string; // the "as on" date: a quarter end, or a capital change's date
  regular: boolean; // false: filed after a capital change (a rights or preferential issue)
  filed: string;
  revised: boolean;
  promoter_pct: number | null;
  pledged_of_promoter: number | null;
  pledged_of_total: number | null;
  encumbered_of_promoter: number | null;
  encumbered_of_total: number | null;
  pledge_basis: string | null;
  fii_pct: number | null;
  dii_pct: number | null;
  mf_pct: number | null;
  public_pct: number | null;
  retail_pct: number | null;
};

export type StockShareholding = {
  symbol: string;
  as_of: string;
  loaded: boolean;
  quarters: ShareholdingQuarter[];
  promoter_change: number | null;
  pledge_change: number | null;
  pledge_change_basis: string | null;
  institution_change: number | null;
  selling_quarters: number;
  flags: string[];
  reject: string | null;
};

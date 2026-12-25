# US3: US backtests saved in the app

Status: built on branch `claude/upbeat-ride-rvipjl`. US instance only (decision 0021).

## Scope (built)
- `app/backtest/us_job.py`:
  - **`load_us_market`:** builds the engine's `Market` from the US database:
    - US1's raw Yahoo bars, split-adjusted on read (`backtest.job._stock`);
    - dividends net of the 25% US tax withheld;
    - S&P 500 membership as `MarketInputs.membership`;
    - the S&P 500 total return as the benchmark, with the S&P 500 and VIX for the
      risk-off flag;
    - `US_UNIVERSE`'s rules.
  - **`run_us_backtests`:** each US strategy (`strategies_us.US_STRATEGIES`) goes
    through the same `walkforward.evaluate` as India's, with `US_ENGINE_COSTS` and
    cash at 1.5%. The run is stored with India's `save_evaluation` (never
    overwritten), and its summary gains:
    - `market: "us"`;
    - the label "survivorship-biased: research only (free data)";
    - `gate_t`: after-tax equity on the out-of-sample years (`gate_t.after_tax_equity`)
      against SPY bought and held, taxed the same way (`us_rotation`).
  - **Never live-eligible on free data:** `live_eligible` is forced off, because the
    data misses delisted stocks.
- The pipeline now also stores **SPY** (as a benchmark instrument, with its dividends)
  and the **13-week T-bill rate** (^IRX, "T-bill 13w"), so Gate T can be computed from
  the database.
- `backtest [--start] [--end]` in the US instance (default from 2010-01-01). With
  under about 3.3 years of history (one year of warm-up, two of training, a one-year
  holdout) it says so and stores nothing.

## Tests
`tests/test_us_pipeline_db.py`:
- the market is built from stored bars;
- too little history is reported;
- runs are saved with the US label and Gate T, and are never live-eligible.

## Out of scope
- Paper trading (US4).
- The backtest pages for the US (US5).
- The v2 portfolio strategies: they are not engine strategies (no stops), so they stay
  studies (`docs/backtests/us-portfolios-v2/`).

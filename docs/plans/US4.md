# US4: US signals and paper trading

Status: built on branch `claude/upbeat-ride-rvipjl`. US instance only (decision 0021).

## Scope (built)
- **`app/paper/us_job.py`, `run_us_paper`:** India's paper trading on the US market.
  - One paper account per US strategy version, opened from its latest US backtest run
    (US3).
  - Each day the account is replayed by the same engine (`app.paper.job.update_account`)
    on `load_us_market`, with `US_ENGINE_COSTS` and the NYSE calendar.
  - New orders become signals, stored once and never changed. Retired versions resume
    only after `may_resume`, as in India.
  - It runs only on a day the US scan (`tech-us-v1`) ran; otherwise it is blocked,
    saying why.
- **Shared code, India unchanged by default:**
  - `update_account` takes an optional `strategy`, `costs` and `signal_options`;
  - `SignalContext` gains `currency_symbol` (₹), `timezone` (IST), `market_close`
    (15:30) and `price_bands` (True);
  - the US passes "$", New York time, 16:00 and no price bands, so its signals never
    mention a circuit.
- **Research only on free data:** every US backtest run is not live-eligible, so its
  paper account is research only and its signals are research only. They are listed in
  summaries, never alerted as live signals.
- **CLI:** `daily` (US) runs paper trading after an ok scan, and `paper [--date]` runs it
  alone.
- **CI:** the US instance's refusal check now uses `preopen` (India-only).

## Tests
`tests/test_us_pipeline_db.py::test_us_paper_accounts_trade_in_dollars_and_research_only`:
- blocked without a scan;
- two accounts opened, neither live-eligible;
- signals issued, research only, in dollars, New York time, with no circuit wording.

## Out of scope
- US alerts and pages (US5).
- The pre-open check on real US positions (US7).

# US strategies v2: the factor portfolios, fully invested

Status: pre-registered on 2026-12-25, before any run of these rules. Run once, rules
unchanged: `docs/backtests/us-portfolios-v2/report.md`. Before tax, momentum-us-v2 made
13.8% a year against SPY's 13.1%, and low-vol-us-v2 9.9%. Both fail Gate T: after
Indian tax, $320,881 and $248,163 against SPY's $348,646. Asked for by
Abhishek ("do both": test fully invested versions and build the US pipeline). US
instance only (decision 0021).

## Why a v2
`momentum-us-v1` and `low-vol-us-v1` (`docs/backtests/us-stocks-v1/report.md`) traded
through the engine's risk framework: 1% risk a trade, a 6% cap on open risk, stops,
breakeven at +1R. That kept 57-72% of the money invested and sold almost everything
within 24 months. They tested the engine's trade management as much as the effects.
v2 tests the effects themselves, as the research describes them: a portfolio of the
ranked stocks, fully invested, rebalanced monthly, with a hold buffer so that winners
are kept and fewer sales are short-term (taxed at 30% for Abhishek, against 12.5% after
24 months).

These ideas came from reading v1's results. That is why each is a new version, fixed
before any run, and why each counts as a trial: the US count rises from 5 to 7.

## Rules, fixed now (one grid point each, no parameter to tune)
Both run on the same free data and universe as v1 (`us-strategies-v1.md`, amendment 1):
S&P 500 members by day from 2011, price at least $5, 20-day median dollar volume at
least $20M, and 200 sessions of history. Prices come from Yahoo up to 2025-11-28; the
holdout is unread. Results are labelled survivorship-biased research only.

### `momentum-us-v2`: the 20 momentum leaders, held while they stay in the top half
- Rank: v1's momentum rank (the 12-1 return over 252-session volatility, as a
  percentile of the day's universe).
- At the close of the first session of each month:
  - a holding is kept while it is still in the universe and its rank is at least 0.50;
  - empty places are filled with the best-ranked stocks not held, up to 20.
- Each new place is 5% of the account. A holding is traded back to 5% only when it is
  more than 5 percentage points away (below 0% or above 10%), so winners mostly run.
- No market-regime filter and no stops: always invested.

### `low-vol-us-v2`: the 50 calmest, held while they stay calm
- Rank: v1's volatility rank among the universe's 500 most traded stocks (0 = calmest).
- At the close of the first session of each month:
  - a holding is kept while it is still in the universe and its rank is at most 0.30;
  - empty places are filled with the calmest stocks not held, up to 50.
- Each new place is 2% of the account, traded back only when more than 2 percentage
  points away.
- No regime filter and no stops.

### For both
- Orders fill at the next session's open, in whole shares, sells first. Slippage is
  0.05% a side. Commissions are Interactive Brokers' fixed plan ($0.005 a share, $1
  minimum, 1% cap), and sells pay the SEC and FINRA fees by date (`UsCostModel`).
- A stock whose prices stop (delisted, acquired) is sold at its last price.
- Dividends are credited after the 25% US tax withheld.
- Cash earns the 13-week T-bill rate (^IRX).
- Indian tax is paid at each financial year's end under today's rules: short-term at
  30%, long-term (more than 24 months) at 12.5% with no exemption, dividends topped up
  from 25% to 30%. What is left is taxed on selling everything at the end (`us_rotation`).
- The account starts with $100,000.

## How they are judged
- **Windows:**
  - main: v1's out-of-sample window, from the first rebalance on or after 29 November
    2013 to 27 November 2024;
  - also reported: the final year, 29 November 2024 to 28 November 2025, which v1's
    walk-forward kept as its holdout and which has been seen once in v1's results.
- **Gate T** on the main window: ending wealth after Indian tax against SPY bought at
  the same open and held, taxed the same way (`us_rotation` for both, so the
  accounting is identical).
- **Also reported:**
  - before-tax yearly return (CAGR), maximum fall, Sharpe and worst year;
  - turnover, and the share of sales that were long-term;
  - the same figures for SPY.
- The section 6 gates are measured in R (expectancy, profit factor), which needs a stop
  per trade; these portfolios have none, so the gates do not apply. A v2 that passes
  Gate T cannot be live-eligible on this data anyway (survivorship). Real money would
  need it re-run on survivorship-free data first.
- Run once. No rule above changes after a result; a change is a v3.

## What I expect, written before running
- momentum-us-v2: before tax, close to SPY (within about 2 points a year either way),
  with a larger fall in 2020 and 2022; after tax, below SPY, though much closer than v1.
- low-vol-us-v2: below SPY before tax in this strong decade, with smaller falls; below
  SPY after tax.
- If neither passes Gate T, the US section's answer stays "hold a broad S&P 500 fund".

## Building it
- `app/backtest/us_portfolio.py`: the two rules, ranks from a `Market` (pure),
  and `market_prices`, a `Market` as `us_rotation.Prices` (gross dividends, last price
  carried forward after a stock's data ends). Tests on small made-up markets.
- `docs/backtests/us-portfolios-v2/scripts/run_study.py` (reads the data v1's fetch.py
  cached) and `report.md`.

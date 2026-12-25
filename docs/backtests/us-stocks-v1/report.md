# momentum-us-v1 and low-vol-us-v1 on free data (survivorship-biased: research only)

Run 2026-12-25 through the same engine (`engine-v3`) and walk-forward as India's
strategies. The rules were pre-registered in `docs/plans/us-strategies-v1.md`, and the
free-data choices were committed in its amendment 1 before any stock price was
downloaded. **No result here can pass the gates or make a strategy live-eligible**: the
data misses companies that no longer trade. Nothing here is evidence for India.

## Data
- **Universe:** S&P 500 members by day, rebuilt from Wikipedia's current list and change
  table from 1 January 2011. It holds 500 to 505 members on every date, as the real index
  does. Three oddities remain: FOX, AGN and UA were each two different companies under
  one ticker. Members also need a price of at least $5, $20M median dollar volume and
  200 sessions of history. The median day had 429 stocks in the universe.
- **Prices:** Yahoo Finance daily bars, split-adjusted, with dividends net of the 25% US
  tax withheld, 4 January 2010 to 28 November 2025. Nothing later was requested: the
  plan's holdout is unread. Data fingerprint `60b6b6cb…63f629db` (in full in
  `results.json`).
- **Survivorship:** 598 of the 815 tickers that were members since 2011 have usable data.
  **84% of member-days are covered.** The other 16% are mostly companies that were
  acquired, failed or reused their ticker. Missing them usually flatters results.
- **Data errors:** 690 daily moves over 30% in 2.28 million. Most are real (GameStop in
  2021, special dividends, mergers); a few are bad ticks (Compuware, 2010, before the
  first tradable day). Unlike India, there is no quality report for US data yet; that
  comes with US1's pipeline.
- **Engine settings:** invest tier as registered, $100,000, 1% risk per trade, cash at
  1.5% a year. Costs are `US_ENGINE_COSTS`: IBKR's fixed plan approximated, with the
  SEC and FINRA fees and slippage by dollar volume.
- **Walk-forward:** warm-up 2010; out of sample 29 November 2013 to 27 November 2024 (11
  years); the engine's own final year, 29 November 2024 to 28 November 2025.
- **Re-run:** `cd backend && PYTHONPATH=. uv run python
  ../docs/backtests/us-stocks-v1/scripts/fetch.py`, then `.../run_study.py`.

## Results, out of sample (2013-11 to 2024-11)
| | momentum-us-v1 | low-vol-us-v1 | S&P 500 total return |
|---|---|---|---|
| Yearly return | **0.2%** | **4.2%** | **13.6%** |
| Max fall | 20.9% | 21.1% | 33.8% |
| Sharpe | -0.08 | 0.33 | 0.74 |
| Trades | 382 | 328 | |
| Win rate | 33% | 47% | |
| Expectancy | 0.02R | 0.30R | |
| Profit factor | 0.91 | 1.51 | |
| Share of the money invested | 57% | 72% | 100% |
| Final year (Dec 2024-Nov 2025) | -10.9%, -0.22R over 54 trades | +4.8%, +0.49R over 28 trades | +15.7% |
| Section 6 gates passed | **2 of 7** | **5 of 7** (fails drawdown 21.1% > 20%, and the benchmark) | |

**Gate T** (after costs and Indian tax, $100,000 over the 11 years):

| | Before Indian tax | Indian tax | **After tax** | After tax, a year |
|---|---|---|---|---|
| momentum-us-v1 | $102,680 | $2,480 | **$100,199** | 0.0% |
| low-vol-us-v1 | $156,898 | $11,900 | **$144,998** | 3.4% |
| SPY bought and held | $381,858 | $35,875 | **$345,983** | 11.9% |

Both fail Gate T by a wide margin. Almost every sale was short-term: momentum sold 427
times within 24 months and never after; low-vol sold 387 times and twice after.

## By year (out of sample)
| | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| momentum-us-v1 | +2% | -10% | 0% | +13% | -13% | +6% | +1% | +4% | -7% | -1% | +11% |
| low-vol-us-v1 | +1% | -5% | +12% | +13% | -4% | +12% | -5% | +17% | -15% | +3% | +20% |
| S&P 500 TR | +14% | +1% | +12% | +22% | -4% | +32% | +18% | +29% | -18% | +26% | +27% |

## What it says
1. **momentum-us-v1 has no edge in this engine.** It earned 0.02R a trade and a profit
   factor of 0.91. Its exits were mostly stops (208) and breakeven stops (127); only 32
   trades ended by the momentum rule itself. The engine's swing-style protection (a 4 x
   ATR stop, moving to breakeven at +1R) keeps cutting volatile leaders on ordinary
   pullbacks. It was registered that way and is judged that way. My written expectation
   ("the best long-run return of the five before tax") was wrong.
2. **low-vol-us-v1 has a real edge per trade** (0.30R, profit factor 1.51, positive in
   bull, bear and sideways markets, and +0.49R in the final year), but it makes far less
   money than the index. It fell less in 2022 (-15% against -18%) as expected, then lagged
   badly in 2020's crash-and-rebound (-5% against +18%).
3. **Why both trail the index so far:** the engine is built to protect capital. With 1%
   risk a trade and a 6% cap on total open risk, it held money in stocks only 57-72% of
   the time, and it sells at stops. In 2013-2024, one of the strongest decades US
   large-company stocks have had, that protection cost most of the return. Every sale
   inside 24 months is then taxed at 30%.
4. **The data flatters these results** (84% coverage). Even so, neither comes close.

## What I'd do with real money today (US section)
- **The core: one broad, cheap S&P 500 fund, held for more than 24 months.** No rule
  tested so far beats it after Indian tax.
- **Worth checking with a tax adviser before acting:** an Ireland-domiciled,
  accumulating S&P 500 fund instead of SPY. Three reasons, each to be confirmed:
  - its US dividends are taxed at 15% inside the fund, not 25%;
  - it pays no dividends out, so there is no yearly dividend income to tax in India;
  - it is not a US asset for US estate tax, which reaches a non-US person's US holdings
    above $60,000.
  This is structure, not a strategy, and it could be worth more than any rule tested
  here.

## Next ideas (new versions, each with its own plan before any run)
These are ideas from reading the results. Each would be a new version, with rules
committed before it runs, and would count as a new trial. None are tested:
- **A fully invested monthly factor portfolio** (momentum or low-vol top names, equal
  weight, no swing-style stops, each holding kept at least 24 months where the rule
  allows). It tests the factor itself rather than the engine's trade management.
- **Gate T against the Ireland-domiciled accumulating fund** once its tax treatment is
  confirmed: a harder and more honest benchmark for Abhishek.
- earnings-drift-us-v1 and quality-momentum-us-v1, once Abhishek gives a contact for
  SEC EDGAR's User-Agent.

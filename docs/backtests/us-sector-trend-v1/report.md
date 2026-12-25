# sector-trend-us-v1: the first US study (research only)

Run 2026-12-25 on the rules pre-registered in `docs/plans/us-strategies-v1.md`, which
were committed before any US data was downloaded. This is a portfolio simulation
(`app/backtest/us_rotation.py`), not the engine: it is the first look at the idea, and
it cannot make a strategy live-eligible. The engine run (US3) is the one judged by the
gates. Nothing here is evidence for India.

- **Data:** Yahoo Finance daily prices and dividends for SPY, the 11 SPDR sector funds
  and the 13-week T-bill rate (^IRX). Data runs from 1 December 1998 to 28 November 2025.
  Nothing later was requested: December 2025 onward is the holdout. Data fingerprint
  (SHA-256 of the raw answers): `a88bbae3…df62be3d` (in full in `results.json`).
- **Period:** the first rebalance is 3 January 2000 (252 sessions of history for the nine
  original funds) and the run ends 28 November 2025: 25.9 years.
- **Costs and tax:** Interactive Brokers' fixed plan, the SEC and FINRA fees by date,
  0.05% slippage per side, 25% US tax withheld on dividends. Indian tax under today's
  rules is paid at each financial year's end; whatever is left is taxed on selling
  everything at the end (details in the plan).
- **Re-run:** `cd backend && PYTHONPATH=. uv run python
  ../docs/backtests/us-sector-trend-v1/scripts/run_study.py`.

## Results, $10,000 start
| | Yearly return (pre-tax) | Max fall | Sharpe | Worst year | Invested | Turnover a year | Sales short-term | Ending, pre-tax | Ending, after Indian tax | Yearly, after tax |
|---|---|---|---|---|---|---|---|---|---|---|
| **sector-trend-us-v1** | 6.7% | -30% | 0.38 | 2001 -13% | 86% | 240% | 100% | $53,233 | **$36,327** | **5.1%** |
| SPY, bought and held | 7.6% | -55% | 0.38 | 2008 -37% | 99% | 8% | 7% | $66,570 | **$58,685** | **7.1%** |
| Nine sector funds, equal, held (reference) | 8.1% | -53% | 0.41 | 2008 -37% | 100% | 7% | 8% | $75,442 | $66,665 | 7.6% |

With $100,000 the picture is the same (after tax: strategy $367,856, 5.2% a year; SPY
$592,430, 7.1%). The $1 minimum commission barely matters at either size; tax is what
matters.

Over the 25.9 years on $10,000, the strategy paid $9,121 of Indian tax, $2,326 of US
tax withheld and $1,949 of costs. SPY paid $6,587, $2,088 and $71.

## By period (pre-tax, $10,000)
| | 2000-2002 dot-com fall | 2003-2007 | 2008-2009 crisis | 2010-2019 bull market | 2020-Nov 2025 | 2022 bear year |
|---|---|---|---|---|---|---|
| sector-trend-us-v1 | -27% | +91% | **+9%** | +108% | +70% | **+1%** |
| SPY | -37% | +77% | -21% | **+233%** | **+126%** | -18% |
| Nine sector funds, equal | -21% | +101% | -21% | +197% | +102% | -9% |

## What it says
1. **The trend filter did what it was meant to do:** the worst fall was 30% against SPY's
   55%, the strategy made money through 2008-2009, and it ended 2022 flat while SPY
   lost 18%.
2. **It cost return everywhere else.** Since 2010 it made about half of what SPY made
   (+108% against +233% in 2010-2019). A whole-period return of 6.7% against 7.6% leans
   on the start date: January 2000 was just before two crashes that the filter
   sidestepped.
3. **Indian tax decides it.** Every sale was within 24 months, so every gain was taxed at
   the slab (30% assumed). SPY, held, paid 12.5% once at the end. After tax, $10,000
   became $36,327 with the strategy and $58,685 with SPY.
4. **Verdict: fails Gate T** (the proposed after-tax check against holding SPY) by a wide
   margin. On this evidence it is not for real money. It stays research only until the
   engine run in US3, which is still made as registered, with its holdout read once.
5. **The expectations written before the run held:** smaller drawdowns, a return close
   to or below SPY's before tax, and below SPY after tax.

## What this does not say
- The equal-weight sector line is a reference, not a strategy. It was not
  pre-registered as one, and it beat SPY mostly because it started at the top of a
  technology-heavy market. It is not a recommendation; testing it would be a new idea
  with its own plan, counted as another trial.
- No rule was changed after seeing these numbers. A version built to dodge the
  short-term tax (holding at least 24 months, say) would be `sector-trend-us-v2`. It
  would need its own plan before any run, and it would count against the multiple-testing
  total.
- Limits: dollar gains are taxed here, but Indian law taxes rupee gains (cost at the buy
  date's rate), which adds tax when the rupee falls. Each year is taxed under today's
  rules. Surcharge and cess are left out. The 30% slab is an assumption. A lower slab
  narrows the gap, but the strategy still trails SPY before tax.

## For Abhishek
The plainest finding of the first US study: for an Indian resident, **an S&P 500 fund
bought and held is a hard benchmark to beat after tax**. Any US strategy that sells
within 24 months has to earn several percent a year more than the fund before tax just
to break even after tax. The stock strategies (momentum, low-vol, quality-momentum)
will be held to the same test once survivorship-free data is chosen (US1).

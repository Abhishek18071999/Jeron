# momentum-us-v2 and low-vol-us-v2: fully invested factor portfolios (survivorship-biased: research only)

Run 2026-12-25 on the rules pre-registered in `docs/plans/us-strategies-v2.md`, which
were committed before this run. The data, universe and survivorship caveat are v1's
(`docs/backtests/us-stocks-v1/report.md`): S&P 500 members by day from 2011, Yahoo
prices up to 2025-11-28, 84% of member-days covered. Data fingerprint
`60b6b6cb…63f629db`, the same as v1's. Each portfolio was simulated with
`us_rotation` (whole shares, next-open fills, Interactive Brokers' costs and the SEC and
FINRA fees by date, 25% US tax on dividends, Indian tax paid each financial year),
starting with $100,000. Nothing here is evidence for India.

Re-run: `cd backend && PYTHONPATH=. uv run python
../docs/backtests/us-portfolios-v2/scripts/run_study.py`.

## Main window: 2 December 2013 to 27 November 2024 (v1's out-of-sample years)
| | momentum-us-v2 | low-vol-us-v2 | SPY, bought and held |
|---|---|---|---|
| Yearly return, before Indian tax | **13.8%** | 9.9% | **13.1%** |
| Max fall | 35.2% | 35.3% (March 2020) | 33.8% |
| Sharpe | 0.67 | 0.63 | 0.71 |
| Worst calendar year | 2018 -17.0% | 2022 +0.1% | 2022 -18.5% |
| Invested | 99% | 96% | 100% |
| Turnover a year | 89% | 30% | (none, apart from tax sales) |
| Share of gains taxed as long-term | 28% | 74% | 99% |
| Ending, before Indian tax | $414,511 | $282,670 | $384,664 |
| Indian tax | $66,703 (21% of the gain) | $26,424 (14%) | $34,086 (12%) |
| **Ending, after Indian tax** | **$320,881** (11.2% a year) | **$248,163** (8.6%) | **$348,646** (12.0%) |
| **Gate T** | **fails** (by $27,765) | **fails** (by $100,483) | |

| Year | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024* |
|---|---|---|---|---|---|---|---|---|---|---|---|
| momentum-us-v2 | +26% | +4% | +11% | +37% | -17% | +19% | +13% | +15% | -9% | +15% | +55% |
| low-vol-us-v2 | +17% | +1% | +12% | +16% | +1% | +25% | +2% | +20% | 0% | 0% | +18% |
| SPY | +13% | +1% | +11% | +21% | -5% | +31% | +18% | +28% | -18% | +26% | +27% |

\* to 27 November.

## Final year: 2 December 2024 to 28 November 2025
This year was v1's walk-forward holdout and was seen once in v1's results; it is
reported, not used to judge.

| | momentum-us-v2 | low-vol-us-v2 | SPY |
|---|---|---|---|
| Return before Indian tax | +9.0% | +4.4% | +14.2% |
| After Indian tax | $106,519 | $103,365 | $110,096 |

## What it says
1. **Staying invested was the fix.** Momentum went from 0.2% a year inside the engine
   (v1) to 13.8% as a plain portfolio. The stocks it chose were fine; v1's stops,
   breakeven moves and 6% heat cap were what cost the return.
2. **momentum-us-v2 beat SPY before tax (13.8% against 13.1%) but not after.** It sells
   often (89% a year), so 72% of its gains were taxed at the 30% slab: 21% of its gain
   went in Indian tax, against 12% for SPY. **It would need about 1.5-2 points a year more
   than SPY before tax just to break even after Indian tax.** The data also flatters it
   (16% of member-days missing), so its true edge before tax is likely smaller than the
   0.8 points measured.
3. **low-vol-us-v2 did what calm stocks do:** no losing calendar year from 2014 to 2024,
   flat in 2022 while SPY lost 18.5%, and mostly long-term gains. But 9.9% a year in a
   decade when the index made 13% leaves it far behind, and it fell as hard as the
   index in the March 2020 crash.
4. **The expectations written before the run were mostly right:**
   - momentum within about 2 points of SPY before tax and below it after tax: right;
   - momentum falling more in 2022: wrong (-9% against -18.5%);
   - low-vol below SPY with smaller yearly falls: right, though not in March 2020.
5. **Neither passes Gate T.** Across all 7 US trials so far, nothing beats a held S&P 500
   fund after Indian tax.

## What this means
- For real money in the US section, the answer is unchanged: **a broad S&P 500 fund,
  held for more than 24 months.** The tax structure point in the v1 report (an
  Ireland-domiciled accumulating fund, to check with a tax adviser) still matters more
  than any strategy tested.
- **The one strategy worth watching is momentum-us-v2.** It roughly matched the market
  before tax, with different bad years. Two things would make it a real candidate:
  survivorship-free data confirming a before-tax edge, and a lower-turnover version (a
  v3, pre-registered) that keeps more gains past 24 months.
- low-vol-us-v2 is a defensive choice for someone who values smooth years over return;
  that is a preference, not an edge.

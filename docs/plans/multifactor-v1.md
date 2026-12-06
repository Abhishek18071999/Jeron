# Multi-factor v1: quality, value, momentum, nearness to the high and calm, in one rank (invest)

Status: pre-registered on 2026-12-06, before any run on data. Asked for by Abhishek ("add
fundamentals and other best technical indicators, which make it more effective to know
the stocks which can give more profits"). Companion to
`fundamentals-in-strategies-v1.md` (same day, same audit). Run once with
`python -m app.cli backtest --strategy multifactor`, or read-only with
`docs/backtests/fundamentals-in-strategies-v1/scripts/compare.py`.

## Why this idea

Jeron has tested each documented effect alone: momentum (12-1, frog-in-the-pan,
residual), nearness to the 52-week high, low volatility, value (earnings yield) and
quality with a trend (fund-v1). Each alone has bad years, and they are bad in
different years: value and momentum are negatively correlated as factors (Asness,
Moskowitz and Pedersen 2013), quality holds up in sell-offs (Asness, Frazzini and
Pedersen, "Quality minus junk", 2019), low volatility in bear markets. The best-supported
way to use several is to rank stocks on all of them at once, not to run them side by
side, so a stock must be good on most counts to be bought. NSE runs indices built this
way (Nifty 200 Quality 30, Nifty Alpha Low-Volatility 30, Nifty500 Multicap
Momentum Quality 50).

The balance sheet and cash flow (fundamentals-v2's ROE, ROCE, debt/equity and operating
cash flow) are shown on the stock page but have never been used by a strategy. This plan
scores them, point in time, as the quality part.

## The quality rank (new: `Market.quality_rank`)

On each day a filing is published, from the quarters NSE had published by then
(`known_quarters`), used from the next session until the next filing, and NaN once the
newest quarter ended more than `STALE_DAYS` ago (as fund-v1). Four measures from
`fundamentals/health.py` and `score.py`:

- **Profitability:** ROCE (ROE for banks and NBFCs), latest balance sheet within 400
  days.
- **Safety:** minus debt/equity (not for banks and NBFCs).
- **Cash conversion:** the latest financial year's operating cash flow over its profit,
  clipped to -1..2, when that profit is positive (not for banks and NBFCs).
- **Growth:** trailing-four-quarter profit over the four quarters a year before, minus 1,
  when the earlier profit is positive, clipped to -1..2.

Each is ranked (percentile, 0-1) among that day's universe stocks that have it. The
quality score is the mean of the ranks a stock has, needing profitability and at least
one other; the quality rank is that score's percentile among the universe (1 = best).

## The multi-factor rank (`Market.mf_rank`)

The mean of the ranks a stock has among: momentum (`mom_rank`), quality
(`quality_rank`), value (`1 - value_rank`), nearness to the 52-week high
(`high52_rank`) and calm (`1 - vol_rank`), equally weighted; momentum and quality are
required. Its percentile among that day's universe stocks with a score, 1 = best.

## Rules, fixed now

- **Tier:** invest (long-term section): at most 15 positions, book half at +3R, trail
  4 x ATR(14), exit if not +1R within 250 sessions. Engine `engine-v3`, unchanged.
- **Rebalance day:** the first session of each calendar month.
- **Entry** at the close of a rebalance day when `mf_rank` is at least 0.9 (top tenth)
  and the close is above the 200-day EMA (a long-term trend filter; Faber 2007).
- **Exit** at the next open after a rebalance day on which `mf_rank` is below 0.7. An
  unknown rank is not an exit. The tier's other exits apply.

Grid: one point (`min_rank` 0.9, `stop_atr` 4.0). Equal weights, the 0.9 and 0.7
cut-offs and the clips are fixed, not tuned.

## How it is judged
- Spec section 6, all seven checks, same folds and holdout; the evidence rating.
- Against `momentum-v1`, `value-trend-v1`, `quality-trend-v1` and `fip-momentum-v1` on the
  same market. Prediction: a Sharpe above each of them in the test years, a smaller
  drawdown than momentum-v1, daily-return correlation with momentum-v1 below its 0.72
  with fip-momentum.
- The 78th variant; deflated Sharpe against all variants reported. The holdout year has
  been read for other versions, not this one.
- Run once; no rule changes after a result. If it does not beat its components out of
  sample it is research only or removed from the pull request, said plainly.

## Building it
- `market.py`: `quality_ranks` and `multifactor_ranks` (pure), stored on `Market`, in the
  fingerprint.
- `strategies.py`: `MULTIFACTOR`, registered 2026-12-06. `signals/build.py`,
  `web/src/lib/strategy-guide.ts`.
- Tests: no filing before publication, banks skip the measures they don't have, the
  required parts, ranks run best = 1, entries only on rebalance days above the 200-day
  EMA.

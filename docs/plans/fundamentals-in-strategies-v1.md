# Fundamentals in the price strategies v1: `momentum-quality-v1` and `earnings-drift-v1`

Status: pre-registered on 2026-12-06, before any run on data. Asked for by Abhishek
("I think we are not using the fundamentals and technical results of the stocks in the
strategies, can you check them and make the best you can make"). Run once with
`python -m app.cli backtest --strategy momentum-quality` and
`python -m app.cli backtest --strategy earnings-drift`, or read-only with
`docs/backtests/fundamentals-in-strategies-v1/scripts/compare.py`.

## The audit: what each strategy reads today

| Strategy | Technical inputs | Fundamental inputs (quarterly results) |
|---|---|---|
| score-swing, top-score (+events) | tech-v1 score (trend, RSI, ADX, volume, RS) | none |
| breakout-52w (+events) | 52-week high, volume ratio, 200-day EMA | none |
| pullback-trend (+events) | EMAs 20/50/200, ADX, RSI | none |
| trend-breakout, rs-pullback | 52-week high or 20-day EMA, EMA trend, 6-month RS, regime | none |
| sector-rotation | 50-session high, EMA trend, sector rank, regime | none |
| results-drift | price and volume reaction to the results date | **none: only the date and the price move, never the numbers** |
| reversal | 5-session return rank, results calendar | none |
| momentum, fip-momentum, residual-momentum, high52, low-vol | price ranks | none |
| quality-trend | 50/200-day EMA trend | fund-v1 (growth, margins, interest cover, P/E vs own history) |
| value-trend | 12-1 return | earnings yield |

So Abhishek is mostly right: 16 of the 19 versions use no results at all. Only
`quality-trend-v1` and `value-trend-v1` read the filings, and both already pair them with
a price trend. The technical indicators are used throughout; what is missing is the
other direction, results inside the price strategies. The two strongest price families
are the place to try it: momentum (the best supported, 7 of 7 on NSE and Yahoo data) and
results drift (whose whole idea is a results surprise, yet it never looks at the
results).

## Point in time

Both use only filings NSE had disseminated before the session that uses them
(`known_quarters`, the stored dissemination time), exactly as `fund_scores` and
`earnings_yields` do: a filing published on day `d`, at any hour, is used from the first
session after `d`. No filing, a stale one (newest quarter over `STALE_DAYS` old) or
unreadable numbers mean "unknown", which never buys.

## Candidate 1: `momentum-quality-v1` (invest)

Idea: price momentum backed by improving results lasts; momentum without them is more
often noise or a re-rating that reverses. Novy-Marx ("Fundamentally, momentum is
fundamental momentum", 2015) and Chan, Jegadeesh and Lakonishok (1996) find earnings
momentum carries much of price momentum's return; quality filters on momentum
(Asness, Frazzini and Pedersen's quality, 2019) cut its drawdowns.

Rules, fixed now:
- `momentum-v1` unchanged (rebalance on the first session of each month, momentum rank
  at least 0.9, exit after a rebalance day below 0.75, invest tier, 4 x ATR stop),
- **plus** at entry: the stock's point-in-time fund-v1 score is known and at least 60
  (the lower of quality-trend-v1's two grid levels, the score's "good" band).
- Exits are momentum-v1's; a weaker score later is not an exit (one change at a time).

Grid: one point (`min_rank` 0.9, `stop_atr` 4.0, `min_fund` 60).

Prediction: fewer trades than momentum-v1 (stocks with no score are skipped, so 2019-20
thins), a higher expectancy and profit factor, a smaller drawdown, daily returns
correlated above 0.7 with momentum-v1 (it is a subset).

## Candidate 2: `earnings-drift-v1` (positional)

Idea: post-earnings drift is strongest when the price reaction and the reported numbers
agree (Chan, Jegadeesh and Lakonishok 1996; Brandt, Kishore, Santa-Clara and
Venkatachalam 2008, earnings-announcement return with SUE). `results-drift-v1` buys on
the reaction alone, so it also buys jumps on rumours, one-offs read the wrong way, or
results that were weak but "less bad".

The results check, `Market.results_growth` (pure, `results_growth` in `market.py`): on
the sessions within `RESULTS_FRESH_DAYS` (10) calendar days after a filing is published,
1.0 when its newest quarter, against the same quarter a year earlier (period end 350 to
380 days before), had **net profit above it and above 0, and revenue above it**; 0.0
when that year-earlier quarter is known and the test fails; NaN otherwise (no
year-earlier quarter, missing numbers, a units mismatch, or outside the fresh window).

Rules, fixed now:
- `results-drift-v1` unchanged (enter at the close of the session after the results
  meeting session when the stock beat Nifty 500 by at least 5% since the close before the
  meeting session, on 2x volume; positional tier; 3 x ATR stop),
- **plus** `results_growth` is 1.0 that session.

Grid: one point (`min_jump` 0.05, `stop_atr` 3.0).

Prediction: about half of results-drift-v1's trades, a higher expectancy and profit
factor. If the filing is published late (after the reaction session), the trade is
skipped, not taken with a guess.

## How they are judged
- Spec section 6, all seven checks, on the same walk-forward folds and holdout as every
  other strategy; out-of-sample, after-cost numbers; the evidence rating (decision 0018).
- Each is compared with its parent on the same market: `momentum-quality-v1` with
  `momentum-v1`, `earnings-drift-v1` with `results-drift-v1`. "Helps" means a better
  out-of-sample expectancy **and** Sharpe than the parent with the holdout not worse,
  and section 6 passed.
- These are the 76th and 77th variants on the same ten years; the deflated Sharpe
  against all variants is reported. The holdout year has been read for other versions,
  not for these.
- Run once. No rule above changes after seeing a result. A candidate that does not help
  is kept as research only or removed from the pull request, said plainly; no v2 tuned
  on what was seen.

## Building it
- `market.py`: `results_growth(days, symbols, fundamentals)`, stored as
  `Market.results_growth`, in the data fingerprint.
- `strategies.py`: `MOMENTUM_QUALITY` and `EARNINGS_DRIFT`, registered 2026-12-06.
- `signals/build.py`: the signals' reasons; `web/src/lib/strategy-guide.ts`: how to use
  them.
- Tests: no filing is used before it is published, the year-earlier match, the fresh
  window, a turnaround from a loss counts, entries are the parent's minus the ones the
  results reject.

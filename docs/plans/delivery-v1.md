# Delivery v1: NSE's delivery position as data, and `accumulation-v1`

Status: pre-registered on 2026-12-06, before any code was run on data. Asked for by
Abhishek ("is there any strategy or anything which is required to be added which makes
it the best application, like more data..."). Run once with
`python -m app.cli backtest --strategy accumulation`, or read-only with
`docs/backtests/fundamentals-in-strategies-v1/scripts/compare.py`.

## Why this data
Every NSE trade either settles into a demat account (delivery) or is squared off the
same day. NSE publishes, per stock and day, the shares traded and of those the shares
delivered. A rise in delivered volume means more buyers are taking the shares home and
holding them, which Indian traders read as accumulation; a jump in traded volume with a
low delivered share is mostly intraday churn. It is free, official and dated: the
`MTO_DDMMYYYY.DAT` files on NSE's archive (the same server as the bhavcopy), with
`sec_bhavdata_full_DDMMYYYY.csv` as the fallback. Jeron already uses total volume
(the volume ratio, breakouts on 1.5x volume) but cannot tell delivery from churn.

What the evidence is, said plainly: delivery data is specific to India, and its use is
mostly practitioner lore, with a smaller academic literature on delivery volume as a
measure of informed or long-horizon trading on NSE. It is a weaker prior than momentum
or value. That is why the test below is narrow and compared with the same rule without
delivery.

## The data
- `delivery` table: instrument, trade date, shares traded, shares deliverable; raw
  counts, added, never changed. Filled by `lists` (history, the same command that fills
  index closes and security lists) and by `daily`; source `nse_delivery` in
  `source_files`. Only mainboard series (EQ, BE, BZ); a row with deliverable above traded
  is dropped as broken.
- The autopilot backfills it once on an install that has prices but no delivery
  history.
- `Market.delivery_pct`: the delivered share of the day's volume (0-1).
- `Market.delivery_ratio`: delivered volume (the share times the split-adjusted
  volume) averaged over the last 20 sessions, over its average over the last 120; each
  average needs at least 75% of its sessions known. Data up to each day only.
- The stock page shows the latest delivered share and the 20 and 120-session averages.

## `accumulation-v1` (positional), rules fixed now
- **Entry** at the close when the close is above the highest high of the previous 50
  sessions (a fresh 10-week high), the close is above the 50-day EMA and the 50-day above
  the 200-day, the market regime is not bear, and `delivery_ratio` is at least 1.5
  (delivered volume over the last month half again its six-month average).
- Positional tier, engine `engine-v3`, stop 3 x ATR(14), the tier's exits; no exit of
  its own.
- Grid: one point (`min_ratio` 1.5, `stop_atr` 3.0).

## How it is judged
- Spec section 6, all seven checks, same folds and holdout; the evidence rating.
- **The comparison that decides whether delivery adds anything:** the same rule without
  the delivery condition, run in the comparison script only (not a strategy, not stored,
  counted as a trial). Delivery "helps" only if `accumulation-v1` has a better
  out-of-sample expectancy and Sharpe than that baseline, with the holdout not worse.
- The 79th and 80th variants; deflated Sharpe against all variants reported.
- Delivery history must be loaded first; with none, the strategy says so and is
  skipped, like every strategy that lacks an input.
- Run once. A failure is research only, said plainly; no v2 tuned on what was seen.

## Building it
- `app/data/delivery.py` (parsers, pure), `store.save_delivery`, `pipeline` (a third
  daily list), the migration, `NseArchive.delivery`.
- `market.py`: `delivery_shares`, `delivery_ratios`; `job.load_inputs` loads them.
- `strategies.py`: `ACCUMULATION`, registered 2026-12-06; `signals/build.py`,
  `web/src/lib/strategy-guide.ts`.
- Tests: both file formats, the wrong-date guard, broken rows, the ratio uses no future
  data and survives a split, entries need every condition.

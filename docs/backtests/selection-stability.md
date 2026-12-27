# Selection stability in the November India archive

Run from backend with the locked Python environment.

```sh
uv run --frozen python -m app.backtest.selection_audit ../docs/backtests/runs-2026-11-01 5f61059ef5e24625
```

Seven strategies shared the fingerprint and 1,491 aligned daily returns before the
2025-10-31 holdout. Runs 8 and 9 used other fingerprints. Split returns into contiguous
blocks. For every choice of half the blocks, select the strategy with the largest sum
of log equity returns and compare its compounded performance on the other half with
the peer median. Skip selection ties. No holdout equity value contributes.

| Blocks | Unique selections | Below median | At median | Above median |
|---:|---:|---:|---:|---:|
| 4 | 6 | 2 | 1 | 3 |
| 6 | 20 | 10 | 5 | 5 |
| 8 | 70 | 31 | 14 | 25 |
| 10 | 252 | 95 | 47 | 110 |
| 12 | 924 | 448 | 169 | 307 |

The eight-block winner finished above the median in 25 of 70 complementary samples.
These splits overlap and reuse old results. They compare seven stored curves, with
their historical positions carried across boundaries. The analysis cannot correct
for every strategy tried, establish statistical significance or estimate a live
probability of profit. Keep this diagnostic separate from strategy promotion.

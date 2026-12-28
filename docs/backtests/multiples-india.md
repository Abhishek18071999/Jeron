# India historical price multiples

Run from backend with an India database using uv run --frozen python -m app.backtest.multiples.
This read-only report uses the local history through 2026-12-28 and the existing adjusted
price and universe engine. See multiples-india.csv for counts by date and fund-v1 group.

Each January after 252 sessions of warmup, take all eligible stocks on the first session.
Start at the next adjusted open. Measure the adjusted close on session 756 including entry.
Only completed windows are included. Missing or nonpositive prices and failed entry or exit
quality checks remain in the unavailable column. Thresholds are cumulative.

| January | Eligible | Unavailable | Down | ≥2× | ≥5× | ≥10× |
|---|---:|---:|---:|---:|---:|---:|
| 2018 | 450 | 21 | 296 | 36 | 0 | 0 |
| 2019 | 295 | 15 | 78 | 87 | 7 | 1 |
| 2020 | 274 | 9 | 60 | 73 | 8 | 3 |
| 2021 | 488 | 17 | 60 | 213 | 34 | 7 |
| 2022 | 528 | 18 | 131 | 150 | 25 | 7 |
| 2023 | 598 | 21 | 159 | 166 | 8 | 1 |
| Total | 2633 | 101 | 784 | 725 | 82 | 19 |

Only 400 observations had a fund-v1 score of at least 60. Of those, 104 doubled.
Of 999 observations below 60, 361 doubled. Another 1,234 lacked a usable score.
Coverage changed substantially over time, including no scores for the first two
cohorts. Comparing these totals cannot establish a reliable score effect.

The same stock can appear repeatedly and horizons overlap. These are end-point
price multiples, excluding dividends and trading costs. No attempt is made to
fill missing delisting proceeds, estimate executable size, or measure portfolio
returns. Raw data corrections and coverage changes can change a rerun.

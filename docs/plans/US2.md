# US2: The US universe and daily scan

Status: built on branch `claude/upbeat-ride-rvipjl`. US instance only (decision 0021).

## Scope (built)
- `app/scan/us_job.py`, `run_us_scan(session, day)`:
  - **Candidates:** the day's S&P 500 members (`index_memberships`, US1).
  - **Universe:** a bar on the day, raw close at least $5, 20-session median dollar
    volume at least $20M, and 200 sessions of history. Each excluded stock is counted
    under its reason.
  - **Prices:** split-adjusted on read from the stored Yahoo splits
    (`app/data/adjust.py`; decision 0003).
  - **Score:** India's technical score (`app/scan/score.py`), versioned
    **`tech-us-v1`**, with relative strength against the S&P 500 total return index
    ("S&P 500 TR" in `index_bars`). A new benchmark is a new version, so India's
    `tech-v1` keeps its meaning.
  - **Storage:** `scan_runs` and `scan_results`, as India's. `in_nifty500` is True for
    every row: there it means "in the US universe's index", the S&P 500.
  - **Blocked runs:** when the day's quality report is missing or FAILed, a blocked run
    is stored saying why. A WARN day scans, as in India.
- `daily` (US) runs the scan after the quality report. `scan [--date]` runs it alone.
  Both are in `US_COMMANDS`.

## Tests
- `tests/test_us_pipeline_db.py::test_the_us_scan_scores_the_members_and_blocks_a_bad_day`:
  scored members, version and benchmark, ranks, and a blocked day.
- `tests/test_markets.py`: the command list.

## Out of scope
- The scan page in the web app (US5).
- Strategies on the scan's score: the US registry's strategies use the momentum and
  volatility ranks, not the score.

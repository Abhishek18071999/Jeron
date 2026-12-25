# US6: SEC EDGAR filings and figures, and the two strategies that need them

Status: built on branch `claude/upbeat-ride-rvipjl`, **off until Abhishek sets
`JERON_US_SEC_USER_AGENT`**. The SEC asks every client for a name and a contact, and
Jeron never sends his details without his say. Decision 0021: US instance only.

## Scope (built)
- **`app/data/us/edgar.py`** (pure):
  - `company_tickers.json` maps tickers to CIKs (BRK.B becomes BRK-B).
  - **Submissions:** 8-K, 10-Q and 10-K filings with their 8-K item numbers and
    acceptance time.
  - **companyfacts:** USD XBRL facts for revenue, gross profit, operating income, net
    income, assets and equity, from 10-Q and 10-K. First-reported only: for each
    figure and period, the earliest filing. Each is known from its `filed` date
    (point in time).
  - **Reaction day:** the filing's session when accepted before 16:00 ET, else the next
    session.
  - **Gross profitability:** the last four quarters' gross profit over the newest total
    assets, as known on the day.
  - **Time zone:** EDGAR's `acceptanceDateTime` is read as the New York wall clock
    despite its "Z", because EDGAR accepts filings 06:00-22:00 ET.
    `implausible_acceptances` lists any that fall outside those hours, and the job
    warns if there are any: a sign that reading is wrong. **To verify on the first real
    run.**
- **Tables:** `us_filings` (one row per accession) and `us_facts` (one row per symbol,
  figure and period, first report kept). Migration `7a6f8c5b70e7`.
- **`app/data/us/edgar_job.py`:** fetches with the declared User-Agent at about 6
  requests a second (the SEC allows 10). Rows are added, never changed.
- **CLI `edgar [--filings-only]`:** every S&P 500 member since 2011. It refuses, saying
  what to set, without the User-Agent. Once it is set:
  - `daily` (US) adds the day's members' filings;
  - the US scheduler runs `edgar` on Saturdays at 10:00 ET.
- **Strategies** (`app/backtest/strategies_us.py`, rules as pre-registered in
  `docs/plans/us-strategies-v1.md`):
  - **`earnings-drift-us-v1`:** results 8-K (item 2.02) reaction days feed
    `MarketInputs.results`, so `Market.results_reaction` is the two-session return
    against the benchmark, the same formula as India's. Entry is at the close of the
    second session after the reaction day, when the reaction is in the top tenth of the
    past 252 sessions' reactions and the stock is not in the top tenth by dollar volume
    (percentile rank, ties shared). Positional tier, `stop_atr` 3.0.
    - Two implementation details, not rule changes:
      - the "top tenth" needs at least 20 earlier reactions in the window to be
        defined;
      - the benchmark is the S&P 500 total return index (the market's benchmark), whose
        two-session move differs from the price index's only by dividends.
  - **`quality-momentum-us-v1`:** momentum-us-v1's entries where `Market.gp_rank`
    (gross profitability as a universe percentile on rebalance days, a new optional
    field that India leaves None) is at least 0.5. Its exit is momentum-us-v1's.
  - Without EDGAR data both raise `ValueError`, and the US backtest and paper jobs skip
    them, saying why.

## Tests
- `tests/test_us_edgar.py`:
  - ticker mapping;
  - submissions forms, items and New York acceptance times;
  - reaction days, including after the close and over a weekend;
  - the implausible-time flag;
  - first-reported, point-in-time facts;
  - gross profitability.
- `tests/test_us_data.py`: both strategies' entries on made-up markets.
- `tests/test_us_pipeline_db.py`:
  - `edgar` is off without a contact;
  - loading is idempotent and keeps first reports.
- `tests/test_us_pipeline.py`: the Saturday job waits for a contact.

## What Abhishek does to turn it on
Add to `.env`: `JERON_US_SEC_USER_AGENT="Jeron research <your email>"`. Then restart the
US instance (`docker compose --profile us up -d`), run
`docker compose exec backend-us python -m app.cli edgar`, and then `backtest`.

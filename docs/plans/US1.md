# US1: Data you can trust, on free data

Status: built on branch `claude/upbeat-ride-rvipjl`; first real run below. Abhishek chose free data only for
now, so this is US1 without a paid vendor. Paid survivorship-free data can replace the
price source later behind the same tables. Decision 0021: everything here runs only in
the US instance (`JERON_MARKET=us`), on the US database.

## Scope (built)
- **Exchanges:** `Exchange` gains NYSE, NASDAQ, NYSE American, NYSE Arca, Cboe BZX and
  "US" (exchange not known: a ticker no longer listed). Migration `us_exchanges` adds
  them to the Postgres enum. A US stock keeps one instrument when it moves between
  exchanges: it is looked up by symbol across the US exchanges.
- **Listings** (`app/data/us/listings.py`, pure): Nasdaq Trader's official symbol
  directory (`nasdaqlisted.txt`, `otherlisted.txt`), giving each symbol's exchange and
  name, and flagging ETFs and test issues.
- **S&P 500 membership:** rebuilt from Wikipedia (`app/data/us/sp500.py`, from 2011).
  Stored in `index_memberships` as "S&P 500", append-only: a new interval adds a row,
  and an open interval gets its end date when the member leaves. A member on 1 January
  2011 is stored from that date (earlier membership is not known). The rebuild's checks
  are logged.
- **Prices and corporate actions:** Yahoo's chart for each ticker that was a member from
  2011 (`app/data/yahoo.py`'s `parse_chart`, which undoes Yahoo's split adjustment).
  - Prices are stored **raw** in `daily_bars` (source `yahoo`), as decision 0003 asks.
  - Splits and dividends go to `corporate_actions` (source `yahoo`).
  - A removed member's ticker is stored only if Yahoo's data covers the membership; a
    ticker reused by a later company is skipped and logged.
- **Indices:** the S&P 500 (^GSPC), the S&P 500 total return (^SP500TR) and VIX in
  `index_bars`.
- **Quality report** (`app/data/us/quality.py`, pure; stored in `data_quality_reports`):
  - members with a bar on the day: FAIL below 95%, WARN below 99%;
  - the S&P 500 and VIX closes present: FAIL if missing;
  - a move over 20% with no split that day: WARN, listed;
  - zero volume: WARN, listed;
  - a close unchanged for 5 sessions: WARN, listed;
  - second source: none on free data, said in the report. No status change, but the
    spec's 0.5% cross-check cannot run until a second source is approved.
- **CLI** (US instance only; India's commands of the same names are untouched):
  - `lists`: listings and membership;
  - `backfill [--start] [--end]`: prices, actions and indices for every member since
    2011;
  - `quality [--start] [--end]`;
  - `daily [--date]`: lists if more than 6 days old, the last 10 days' bars for that
    day's members and the indices, then the day's quality report. It exits 1 on FAIL.
  - The day defaults to the newest NYSE session whose 18:00 ET has passed.
- **Scheduler** (US instance): `daily` at `JERON_US_SCHEDULE_DAILY` (18:30 ET) on NYSE
  trading days. A retry at 22:00 ET runs if the day has no report or it failed. On
  start, a `backfill` from 2010 runs when no bar is stored, and `daily` runs when the
  last session has no report.

## Out of scope
- US2: the scan and its score.
- US3: the engine on the US database.
- US4: paper trading and signals.
- US5: the web pages and alerts.
- US6: SEC EDGAR, which waits for a contact for its User-Agent.
- A second price source: none is free and reachable here (Stooq and Nasdaq's API
  refused). It is to be chosen.

## Tests
- Pure:
  - listings parsing;
  - every quality rule and the status it gives;
  - the day a run is for;
  - the coverage check for removed members.
- Database (`tests/test_us_pipeline_db.py`, with a fake fetcher, never the network):
  - lists, backfill and daily store instruments, memberships, raw bars, actions and
    index closes;
  - a second run adds nothing;
  - a reused ticker is skipped;
  - the quality report is stored;
  - US commands never touch NSE.
- India's tests unchanged.

## First real run (2026-12-25, a local US database, real network)
Dates were kept before the held-out year: `backfill --start 2025-10-01 --end
2025-11-28`, then `quality` and `daily --date 2025-11-28`.

- `lists`: 503 members today and 815 tickers since 2011, stored as 831 intervals. The
  same three known oddities were logged: FOX, AGN and UA each named two companies.
  Exchanges: 424 NYSE, 193 Nasdaq, 7 Cboe BZX, 4 NYSE Arca, 2 NYSE American, and 185
  no longer listed.
- `backfill`: 26,018 raw bars. 193 tickers have no data at Yahoo (gone or renamed);
  2 were skipped as reused or too short.
- `quality`: WARN on every day from 20 to 28 November 2025, with 97.6-98.0% of the 503
  members covered. Thanksgiving (27 November) has no report, and the 28th (a 13:00
  early close) is there.
- Missing members: AES, AVB, CTRA, DAY, EA, HOLX, K, KVUE, Q, TECH and WBD, all
  companies taken over or delisted since, whose history Yahoo no longer serves. That is
  the free data's survivorship gap, on the record each day.
- Spot checks: the S&P 500 close of 6,849.09 on 28 November 2025 and Apple's $278.85
  match the published closes; Berkshire is stored as BRK.B.
- `daily --date 2025-11-28`: WARN (493/503), exit 0.

## Acceptance checks
- `docker compose --profile us up`. Then
  `docker compose exec backend-us python -m app.cli backfill --start 2010-01-01` fills
  the US database, and `... daily` stores the day's report.
- The scheduler runs `daily` after the US close without help.

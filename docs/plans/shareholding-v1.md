# shareholding-v1: promoter holding, pledges and institutional trend, point in time

Status: **built** on branch `claude/upbeat-ride-rvipjl` (plan approved by Abhishek on
26 Dec 2026, thresholds as proposed). This is Priority 1 of the gap-closing brief. India
(NSE) only; the US instance is untouched (decision 0021). Decision **0022** records the
rules.

## What building it found (on real filings)

- **The base.** Holding percentages are worked out on SEBI's base "(A+B+C2)", which
  leaves out shares underlying depository receipts. Suzlon (GDRs) showed it: on all its
  shares its promoters held 19.79%; on SEBI's base 19.82%, NSE's figure. The first run
  flagged 8 of its 54 filings until the base was fixed.
- **Capital-change filings.** Companies file within 10 days of a capital change (a
  rights or preferential issue), dated that day, between quarters. They are the newest
  figures but not quarters (`history.is_quarter_end`): "promoters fell in 3 of 4
  quarters" counts quarter ends only, and the card labels them.
- **Pledge-only figures** are in newer filings (seen from 2025). Older ones, as late as
  June 2024, file only "pledged or otherwise encumbered".
- **Revisions** replace the original in NSE's list with the revision's broadcast time
  (GMR's June 2024 quarter: filed July 2024, list row January 2025). So the backfill
  knows a revised quarter from its revision, never early. The daily fetch keeps both
  rows from now on.
- **Real histories** read cleanly:
  - Adani Enterprises, Tata Power and Suzlon: 146 filings, none with a problem;
  - Suzlon's pledged or encumbered share of the promoters' holding: 76% in 2019, 88.5%
    in 2020 to 2022, 100% in September 2022, 0% from September 2023 after its debt
    restructuring.

## Built

- `app/data/shareholding.py`: the list, the XBRL and the checks (pure).
- `app/shareholding/history.py`: point in time, the trend and the flags (pure).
- `app/shareholding/job.py`: fetch, store, the gzip cache under `data/shp/`, the universe
  and the readers. A resumable backfill marks each company done in
  `data/shp/history-done.txt`.
- Table `shareholding_filings`, migration `905e7374afa9`.
- `shareholding-fetch [--symbol S | --backfill [--limit N]]`. Its exit code is 3 when a
  backfill has companies left.
- The autopilot's last step: chunks of 40 companies until done, then once a day.
- `Market.pledge_pct`, `promoter_change` and `institution_change`, via
  `MarketInputs.shareholding`.
- `fund-v2`: `fundamentals.score.fund_score_v2` and `pledge_reject`, used by the stock
  page's `stock_fundamentals`.
- `GET /stocks/{symbol}/shareholding` and the stock page's Shareholding card: eight
  filings on wide screens, the latest four on phones.
- Tests:
  - `tests/test_shareholding.py` (15, pure, including the point-in-time proofs);
  - `tests/test_shareholding_db.py` (5);
  - `tests/test_fundamentals_db.py`: fund-v2 on the stock page and a heavy-pledge reject;
  - `tests/test_autopilot_db.py`: the steps.

## Why

Jeron cannot see promoter behaviour today. The code says so:
- `app/fundamentals/score.py`: "pledges need the shareholding filings, which are not
  loaded";
- `app/fundamentals/health.py`: "Promoter holding and pledges need the
  shareholding-pattern filings".

The spec's hard reject ("pledge > 25% or rising sharply", section 3) has never run. A
stock can rank 90+ on `tech-v1` with most of the promoter holding pledged. In Indian
equities the largest permanent losses come from:
- pledges being invoked;
- promoters selling quarter after quarter;
- institutions leaving the register.
All three are in the quarterly shareholding filing and nowhere else.

## The source (checked from this container, 26 Dec 2026)

Decision 0011 said these filings were reachable only on www.nseindia.com, which turns
scripts away. That no longer holds. NSE's shareholding list answers the project's own
`Fetcher` at its usual pace, as the integrated filing list does for `fundamentals-fetch`.
No new vendor is added; both hosts are NSE's.

- **The list:** `https://www.nseindia.com/api/corporate-share-holdings-master`
  - `index=equities&symbol=X` gives the company's whole history. Tata Power: 45 quarters,
    December 2015 to September 2026.
  - `index=equities&from_date=DD-MM-YYYY&to_date=DD-MM-YYYY` gives every filing broadcast
    in that window. 1 to 24 December 2026: 67 filings.
  - `index=equities` alone gives each company's latest filing (2,383 companies).
  - Each row has:
    - `symbol`, `isin`;
    - `date` (the quarter end);
    - `broadcastDate` (when NSE published it: the point-in-time key);
    - `pr_and_prgrp` (promoter %) and `public_val`;
    - `recordId`, the revision fields, and `xbrl` (the filing's link).
- **The filing:** SEBI's shareholding-pattern XBRL (`in-bse-shp` taxonomy) on
  `nsearchives.nseindia.in`.
  - XBRL starts with the June 2018 quarter (35 of Tata Power's 45 rows). Older rows have
    only the list's promoter and public percentages, so pledges are unknown before then.
  - The figures, by context:
    - `ShareholdingOfPromoterAndPromoterGroup_ContextI`: `NumberOfShares`,
      `ShareholdingAsAPercentageOfTotalNumberOfShares`,
      `NumberOfSharesEncumberedUnderPledged`, `NumberOfSharesEncumbered` and their
      percentages of the promoters' own holding;
    - `ShareholdingPattern_ContextI`: total shares, with the same pledge figures as a
      percentage of all shares;
    - institutions: `InstitutionsForeign_ContextI` (FII: FPI categories I and II, other
      foreign institutions), `InstitutionsDomestic_ContextI` (DII), `MutualFundsOrUTI_ContextI`;
    - public: `PublicShareholding_ContextI`, and
      `ResidentIndividualShareholdersHoldingNominalShareCapitalUpToRsTwoLakh` (retail).
- **Real example**, GMR Airports, September 2026 quarter:

  | Figure | Value |
  |---|---|
  | Promoter holding | 67.48% (719.4 crore shares) |
  | Pledged | 118.5 crore shares |
  | Pledged, as a share of the promoters' holding | 16.47% |
  | Pledged, as a share of all equity | 11.12% |
  | Foreign institutions | 22.94% |
  | Domestic institutions | 4.80%, of which mutual funds 2.32% |
  | Public | 32.52% |

  The two pledge percentages differ by a third and are routinely confused. Both are stored
  and both are shown, always labelled.
- **Size:** each XBRL is about 0.2 to 1.5 MB, mostly named-holder detail, and compresses
  about 35 times. The raw file is kept gzip-compressed on disk (`data/shp/`), so it can be
  re-parsed unchanged, as the project keeps every download.

## What to build

1. **The parser, `app/data/shareholding.py`** (pure, no database imports, like
   `app/data/fundamentals.py`):
   - `read_list(bytes) -> list[ShpRef]`: list rows to references. It refuses JSON that
     isn't the list. It reads `broadcastDate` as IST. It keeps the revision fields.
   - `parse_xbrl(bytes) -> ShpFigures`:
     - promoter shares and %;
     - pledged and encumbered shares, each as % of promoter holding and % of all shares;
     - FII %, DII %, mutual fund %, public %, retail %;
     - total shares.
   - `check(ref, figures) -> list[str]`, run on every filing:
     - the XBRL's promoter % must match the list's `pr_and_prgrp` within 0.01 points;
     - promoter and public (and employee trusts) must sum to 100%;
     - pledged can't exceed promoter shares.
     A filing that fails is stored with its problems and kept out of scores, never
     guessed at.
2. **The tables** (one migration; rows are added, never changed):
   - `shareholding_filings` holds one row per NSE `recordId`:
     - `symbol`, `isin`;
     - `quarter_end`;
     - `broadcast_at` (timestamptz), the moment it became known, kept apart from the
       quarter end;
     - `revised` (bool), the revision fields, `source` (`nse_list` or `nse_xbrl`);
     - promoter shares and %;
     - pledged and encumbered shares, each as % of promoter holding and % of all shares;
     - FII %, DII %, mutual fund %, public %, retail %, total shares;
     - `problems` (list), `xbrl_url`.
     Pledge and the institutional figures are NULL where no XBRL exists (before June
     2018).
   - A revision is a new row with its own `broadcast_at`. The original stays: what the
     market knew then is never rewritten.
3. **The point-in-time reader, `app/shareholding/history.py`** (pure):
   - `known_quarters(filings, before)`: per quarter, the newest filing broadcast before
     `before`. It mirrors `fundamentals.known_quarters`.
   - `trend(quarters)`: the latest figures and, over the last four known quarters, the
     change in promoter %, in pledge (of promoter holding) and in FII + DII %.
4. **The job, `app/shareholding/job.py`, and the CLI `shareholding-fetch`:**
   - `--symbol S`: one company's history.
   - `--backfill`: every stock in the universe below, resumable. Record ids already stored
     are skipped, so an interrupted run carries on.
   - With no option: filings broadcast since the newest stored one, a week back for late
     revisions.
   - Requests use `JERON_NSE_REQUEST_INTERVAL` and the project's `Fetcher`. A refusal from
     NSE fails loudly: Setup and the log say so, and nothing is guessed.
   - **Universe:**
     - liquid stocks (`store.liquid_symbols`, as `fundamentals-fetch` uses);
     - Nifty 500 members;
     - held and watched stocks.
     About 700 to 900 companies with roughly 34 XBRL quarters each: some 25,000 to 30,000
     requests. At NSE's pace that is **7 to 12 hours, once**, and about 1 GB compressed on
     disk. After that, a few hundred filings a quarter.
5. **The autopilot:**
   - a daily step, like `fundamentals-fetch`, runs `shareholding-fetch` for new filings;
   - a one-time backfill is queued while no shareholding is stored, and shown on Setup
     with its progress.
6. **The backtester** (`app/backtest/market.py`, `MarketInputs.shareholding`, default
   None). New `Market` fields, all None unless loaded, so no existing strategy and no
   golden test changes:
   - `pledge_pct`: pledged as % of promoter holding;
   - `promoter_change`: promoter % change over four quarters, in percentage points;
   - `institution_change`: FII + DII % change over four quarters, in percentage points.
   A filing broadcast on day F counts from the first session after F, the rule
   `fund_score` already follows (`market.py`: `bisect_right(days, filed)`).
7. **The hard reject, as a new score version, `fund-v2`.** Changing what a score means
   is a new version (CLAUDE.md). So:
   - `fund-v1` stays exactly as it is. The strategies registered on it
     (`quality-trend-v1` and `momentum-quality-v1`, the only readers of
     `Market.fund_score`) keep it, and their stored runs keep their meaning.
   - `fund-v2` = `fund-v1` plus the shareholding hard rejects:
     - **pledged above 25% of the promoters' holding**;
     - **or pledged up by 10 percentage points or more over the last four known
       quarters** ("rising sharply" made exact).
   - When no shareholding is known for a stock, `fund-v2` says so and rejects nothing.
   - The stock page and Compare show `fund-v2`.
   - A strategy uses `fund-v2` only in a new strategy version, pre-registered as usual.
   - Decision **0022** records the rule and why each threshold.
8. **The stock page: a Shareholding card** (`GET /stocks/{symbol}/shareholding`). Eight
   quarters as a small table and trend lines, the direction being the point:
   - promoter %;
   - pledged as % of promoter holding *and* as % of all shares;
   - FII %, DII % (mutual funds within it), public %, retail %;
   - each quarter's filing date.
   Flags:
   - a pledge above 25% of promoter holding;
   - a pledge rising;
   - promoters selling in three of the last four quarters;
   - institutions down 3 percentage points or more in four quarters.
   Each flag is labelled as information, as on the deals card (decision 0011).

## Tests

- `tests/test_shareholding.py` (pure), on fixtures cut from real files (`tests/fixtures/shp/`):
  - the list JSON for one company;
  - two GMR Airports XBRL quarters, trimmed to the contexts used;
  - Tata Power with no pledge.
  It checks:
  - the parsed figures equal the filed ones, both pledge percentages included;
  - `check` catches a mismatch with the list, a sum off 100% and a pledge above the
    holding;
  - a pre-2018 row has promoter % and no pledge;
  - `trend` over four quarters;
  - `fund-v2`'s rejects at 25% and at +10 points, and no reject without data.
- **Point in time, proven by test:**
  - A `Market` built over days around a filing's broadcast day has the previous quarter's
    pledge on that day and the new one from the next session.
  - A revision broadcast later changes the figure only from its own next session.
  - `known_quarters` before a broadcast never returns that filing.
- `tests/test_shareholding_db.py`:
  - the fetch stores each record once, and a re-run adds nothing;
  - a revision adds a row;
  - the route returns the series;
  - the autopilot queues the backfill once.
- Unchanged: India's golden trades (`tests/test_backtest_engine.py`) and every
  `fund-v1` test.

## What Abhishek decides before code

1. **The thresholds of the hard reject:** 25% of promoter holding (the spec's number)
   and +10 percentage points in four quarters (my reading of "rising sharply"). Or
   others?
2. **The backfill:** the liquid universe plus Nifty 500 plus your stocks, about 7 to 12
   hours once in the background. Or Nifty 500 only (about 4 to 5 hours)?
3. **`fund-v2` on the stock page in place of `fund-v1`** (existing strategies keep
   `fund-v1`).

## Not in this item

- **Faster pledge news.** SEBI's Regulation 31 disclosures (a pledge created or invoked,
  within days) are timelier than the quarterly pattern; they are for Priority 5's
  red-flag monitor.
- **Pledge changes in the daily summary** for held and watched stocks: Priority 5.
- **Any strategy using the new fields:** each needs its own pre-registered plan first.

# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Jeron is a personal research and decision-support tool for Indian equities (NSE), for
one user on their own computer. Read `docs/spec.md` first. It is the brief, including
how to work (section 0): plan each milestone in `docs/plans/M<n>.md`, one branch and PR
per milestone, tests are part of done, never commit secrets. `docs/decisions/` says why
things are the way they are (numbered, cited below as "decision 00NN");
`docs/architecture/` is a longer walkthrough of the system and the database.

## Two markets, never mixed

India (NSE) is the market Jeron was built for. The US (NYSE, Nasdaq) is a second,
separate instance of the same code (decision 0021, `docs/plans/US0.md`, brief in
`docs/prompts/usa-market-prompt.md`): `JERON_MARKET=in` (default) or `us` picks the
`MarketProfile` (`app/markets/`), and each market has its own database, services
(Compose `us` profile: `db-us`, `backend-us`, `scheduler-us`, `backup-us`), data,
imports, backups, token, alerts and risk settings. `app/markets/guard.py` and the
`market_marker` table make the API, scheduler, CLI and migrations refuse the other
market's database. Never add numbers across markets, never cite one market's evidence
for the other, and keep India's tests and golden numbers unchanged when touching shared
code. The US instance runs only `US_COMMANDS`: `market`, `api-token`, `auth-setup`,
`stop-all`, `resume`, US1's data commands `lists`, `backfill`, `quality`, `daily`,
US2's `scan`, US3's `backtest` and US4's `paper`. `app/cli.py` (`_us_command`)
dispatches them to the US jobs, never to NSE's (`docs/plans/US1.md` to `US4.md`).
- `app/paper/us_job.py` paper-trades each US strategy through India's
  `update_account` (optional `strategy`, `costs`, `signal_options`), in dollars and New
  York time with no price bands (`SignalContext` fields, India's by default). Research
  only on free data.
- US5 (`docs/plans/US5.md`):
  - `app/us_overview.py` and `GET /us/overview`, `/us/scan` (`app/api/us.py`, 404
    outside the US instance);
  - the US daily summary (`app/alerts/us_format.py`), sent by `alerts` (US) at 21:30 ET;
  - web: the India | USA `MarketSwitch` and `US_NAV` in `src/components/nav.tsx`; the
    pages `/us`, `/us/stocks` and `/us/research` read the US API through
    `src/lib/us.ts` (`JERON_API_URL_US`, `JERON_US_API_TOKEN`);
  - `src/lib/us-format.ts` holds `usd` and `usSession`, the clock in New York and IST;
  - India's search and palette are shown only on India's pages (`IndiaOnly`).
- US6 (`docs/plans/US6.md`): SEC EDGAR in `app/data/us/edgar.py` (pure; acceptance
  times read as New York time, checked by `implausible_acceptances`) and
  `edgar_job.py`. Tables `us_filings` and `us_facts`; first report kept, point in time.
  It is off until `JERON_US_SEC_USER_AGENT` is set. It feeds
  `earnings-drift-us-v1` (8-K item 2.02 reaction days through `MarketInputs.results`)
  and `quality-momentum-us-v1` (`Market.gp_rank`, None for India). Strategies without
  their inputs are skipped by the US jobs.
- US7 (`docs/plans/US7.md`): `app/journal/ibkr.py` reads Interactive Brokers Flex
  Query trades, imported through `importer.import_trades` (shared with Zerodha's
  `import_tradebook`) by `tradebook FILE` in the US instance. `app/portfolio/us_tax.py`
  is the Indian-resident tax view (24-month lots, LRS, TCS, Schedule FA, US estate
  tax). `us_service.py` and `GET /us/portfolio` give positions restated through Yahoo
  splits, with the stop flag; web `/us/portfolio`.
- US8 (`docs/plans/US8.md`): `watchdog` (US) at 23:30 ET (one `us-late:` alert when
  the session has no report); the US daily pings the US heartbeat; `/us/overview`
  carries the `backups-us` health; the US catch-up runs the first `backtest`;
  `docs/runbook.md` has a US section.
- `app/scan/us_job.py` is the US scan: S&P 500 members, $5 and $20M median dollar
  volume, 200 sessions; India's score versioned `tech-us-v1`, relative strength
  against the S&P 500 TR; blocked on a FAILed or missing report. `daily` runs it after
  the quality report.
- `app/backtest/us_job.py` builds the US `Market` from the US database and saves each US
  strategy's walk-forward with `save_evaluation`, plus `summary.gate_t` against SPY
  (stored by the pipeline as a benchmark instrument, with the T-bill rate ^IRX). Runs
  are never live-eligible on free data. The pipeline uses free data:
- Nasdaq Trader's symbol directory for exchanges (`app/data/us/listings.py`);
- S&P 500 membership from Wikipedia, stored append-only in `index_memberships`;
- Yahoo bars stored raw (source `yahoo`) with splits and dividends;
- ^GSPC, ^SP500TR and VIX in `index_bars`.
The pure `app/data/us/quality.py` gives the daily report: FAIL below 95% member
coverage or without the S&P 500/VIX close; no second source on free data. US
instruments use the US `Exchange` values (`US_EXCHANGES`; "US" = no longer listed),
looked up by symbol across them. `app/us_scheduler.py` runs `daily` at 18:30 ET and a
22:00 retry on NYSE days, and backfills an empty database on start
(`JERON_US_CATCH_UP`); `app.scheduler.main` hands over to it when `JERON_MARKET=us`.
`GET /instance` says which market an API serves. US strategies are pre-registered
in `docs/plans/us-strategies-v1.md` (five families, one grid point each, and the
proposed Gate T: after costs and Indian tax, a strategy must beat holding SPY).
`app/backtest/costs_us.py` holds the US costs (IBKR fixed plan assumed; SEC fee and
FINRA TAF as dated tables) and the Indian tax on US shares (24 months for long term,
slab short-term, 12.5% long-term with no exemption, the 25% US dividend withholding
credited); pure. `app/backtest/us_rotation.py` is a research-only fund-rotation
simulator for studies before the US engine exists, never saved as runs. The first study
is `docs/backtests/us-sector-trend-v1/`: data only up to 2025-11-28, holdout untouched;
it failed Gate T. Free data only for now (Abhishek's choice): `app/data/us/sp500.py`
rebuilds S&P 500 membership by day from Wikipedia's current list and change table (from
2011; `ticker_renames.csv` follows renamed members), `app/data/us/yahoo_bars.py` turns
Yahoo's split-adjusted chart into `StockData` (dividends net of the 25% withheld);
`MarketInputs.membership` (None for India) keeps the universe to index members.
`app/backtest/strategies_us.py` is the US registry (`US_STRATEGIES`: momentum-us-v1,
low-vol-us-v1), separate from India's `STRATEGIES`; `costs_us.US_ENGINE_COSTS` is the
US costs in the engine's `CostModel` fields; `app/backtest/gate_t.py` is the after-tax
equity of an engine run (Gate T). Their study, `docs/backtests/us-stocks-v1/`, is
survivorship-biased research only. `app/backtest/us_free_data.py` loads that free-data market from
the cached files (shared by the studies). `app/backtest/us_portfolio.py` holds the v2
fully invested portfolios (`docs/plans/us-strategies-v2.md`: momentum-us-v2,
low-vol-us-v2; `RankedPortfolio`, `market_prices`) run on `us_rotation`; study
`docs/backtests/us-portfolios-v2/`: both fail Gate T (7 US trials, none beat a held SPY
after Indian tax).

## How it fits together

Five Docker Compose services: `db` (Postgres 16), `backend` (the FastAPI API),
`scheduler` (`python -m app.scheduler`, same image), `web` (Next.js) and `backup`. There
is no job queue: every job is an `app/cli.py` command, and the scheduler and the
autopilot run those commands.

The `daily` command is the spine, and each step feeds the next:

1. `data/pipeline.py` `daily_update`: prices, corporate actions, the second-source
   cross-check, then the day's quality report.
2. `scan/job.py` `run_scan`: universe and technical score; stores a blocked run when
   the quality report FAILs.
3. `news/job.py` `run_daily_news`: labels the day's announcements.
4. `paper/job.py` `run_paper` (only when 1 and 2 were ok): replays every paper account
   through the backtest engine; new orders become signals.
5. `alerts/job.py` `run_alerts`: signal alerts and the daily summary, sent even on a
   blocked day, saying why.

The same engine (`backtest/engine.py`) runs backtests and paper trading, so a rule
changed there changes both; `exits/rules.py` restates its exit rules for one real
position and is tested against it. The real account is separate from paper: fills are
typed or imported into the journal, and the plan, portfolio and exits packages read the
journal.

Most packages split the same way: a pure module (`calc.py`, `score.py`, `rules.py`,
`format.py`...) with no database imports, tested without a database, and a
`service.py` or `job.py` that loads rows, calls it and stores the result. New logic goes
in the pure module. Stored results are append-only and versioned (score, strategy,
engine and prompt versions; signals, plans, alerts and proposals stored once): change
behaviour by adding a version, not by editing what a stored row meant.

## Layout

- `backend/` Python 3.12, FastAPI, SQLAlchemy 2, Alembic, managed with `uv`.
  - `app/models.py` schema. Prices are stored raw per source; adjusted series are
    derived. Point-in-time tables (index membership, delisting dates) are never
    overwritten.
  - `app/data/provider.py` the `DataProvider` protocol every data source implements.
  - `app/data/` market data: `nse.py` (bhavcopy + PR bundle), `nse_lists.py` (index
    closes, security list, Nifty 500 list, symbol changes), `yahoo.py` (second
    source), `adjust.py` (corporate-action factors;
    rights issues by the theoretical ex-rights price, demergers by the ex-date open,
    decision 0017), `crosscheck.py`, `quality.py`
    (check #9 holds a stock that fell over 15% with no split or bonus: its signals are
    sent HELD and its exits go to CHECK BY HAND),
    `search.py` (stock search: names, initials, old symbols, short names in
    `stock_aliases.csv`), `events.py` (board meetings from the PR bundle's `bm` file,
    results blackout, event risk), `news.py` (company announcements from the `an` file),
    `deals.py` (bulk and block deals, insider trades; stock page information, not a signal,
    see `docs/decisions/0011`),
    `delivery.py` (NSE's delivery position, MTO files or `sec_bhavdata_full`; stored in
    `delivery` by `lists`/`daily`, backfilled once by the autopilot; `Market.delivery_ratio`,
    the stock page's Delivery card; `docs/plans/delivery-v1.md`),
    `store.py` (database access), `pipeline.py` (jobs). Pure modules have no database
    imports; domain enums live in `app/enums.py` for that reason.
  - `app/indicators.py` indicators (pure functions, checked against TA-Lib in
    `tests/test_indicators_reference.py`; TA-Lib is a dev dependency only).
  - `app/scan/` the daily scan: `universe.py` (rules), `score.py` (technical score,
    versioned as `SCORE_VERSION`), `job.py` (database job). Changing points or rules
    means a new score version.
  - `app/backtest/` the backtester: `market.py` (aligned arrays, the scan's universe
    and score for every day), `features.py`, `engine.py` (daily-bar simulation),
    `costs.py` (Indian charges, slippage, tax estimate), `strategies.py` (versioned; the `-events` versions add M6's results blackout and news
    filter; `trend-breakout` and `rs-pullback` are the v2 research, see
    `docs/backtests/strategies-v2-report.md`; `results-drift` and `sector-rotation` are
    the v3 research, both research only, see `docs/backtests/strategies-v3-report.md`;
    their inputs, the results reaction and the measured sector, are built in `market.py`;
    `COMBINED_BOOK` trades rs-pullback-v1 and results-drift-v1 in one account through
    the engine's `Book`s, run only by `backtest --strategy combined-book`, see
    `docs/plans/combined-book-v1.md`; `momentum-v1` (invest tier, monthly 12-1 momentum
    leaders on `Market.mom_rank`, pre-registered in `docs/plans/momentum-v1.md`); `fip-momentum-v1` (invest,
    momentum-v1's top fifth kept only where the rise was continuous, frog-in-the-pan,
    `Market.fip_rank`, one grid point, `docs/plans/fip-momentum-v1.md`);
    `low-vol-v1` (invest, the calmest tenth by 252-session volatility, monthly, `Market.vol_rank`,
    one grid point, `docs/plans/low-vol-v1.md`; the defensive family);
    `high52-v1` (invest, monthly leaders by nearness to the 52-week high with a positive
    12-1 return, `Market.high52_rank`, one grid point, `docs/plans/high52-v1.md`; failed
    on Yahoo and NSE data, research only, `docs/backtests/all-strategies-2026-11-06-report.md`);
    `residual-momentum-v1` (invest, monthly top tenth by market-model residual momentum,
    Blitz, Huij and Martens 2011, `Market.resmom_rank`, one grid point,
    `docs/plans/residual-momentum-v1.md`; 7 of 7 on NSE data but weak evidence and no better than
    `momentum-v1`, `docs/backtests/residual-momentum-v1-report.md`);
    `value-trend-v1` (invest, monthly: the cheapest fifth by point-in-time earnings yield
    with a positive 12-1 return, `Market.earnings_yield` and `Market.value_rank`, one grid
    point, `docs/plans/value-trend-v1.md`; 7 of 7 with strong evidence on NSE data,
    `docs/backtests/value-trend-v1-report.md`; needs results kept current);
    `top-score-v1` (the Stocks section's 90+ tech-v1 stocks on the swing plan, one grid
    point, `docs/plans/paper-review-v1.md`),
    `momentum-quality-v1` and `earnings-drift-v1` (momentum-v1 with fund-v1 >= 60;
    results-drift-v1 with the quarter's profit and revenue up on a year ago,
    `Market.results_growth`; `docs/plans/fundamentals-in-strategies-v1.md`),
    `multifactor-v1` (invest: one rank of quality, value, momentum, 52-week high and calm;
    quality is `Market.quality_rank` from ROCE/ROE, debt, cash flow and growth, point in
    time; `docs/plans/multifactor-v1.md`), `accumulation-v1` (positional: a 10-week high
    with delivered volume 1.5x its 6-month average; `docs/plans/delivery-v1.md`); all four
    registered 2026-12-06, compared with their parents by
    `docs/backtests/fundamentals-in-strategies-v1/scripts/compare.py` (read-only),
    `reversal-v1` (swing, short-term reversal of no-news losers on `Market.rev_rank`, one
    grid point, pre-registered in `docs/plans/reversal-v1.md`; the first family that
    buys weakness; post-review-v2's idea-first rule: a new family starts from a
    documented anomaly, its plan committed before the code),
    `walkforward.py` (folds, holdout, gates), `missed.py` (orders skipped for opening
    above the zone, bought anyway: reporting only), `research.py` (the 2026-10 review's
    options, `PortfolioRules` fields off by default, run only by `research`, never saved
    as runs; `docs/plans/review-v1.md`), `news_research.py` (does the news filter or results blackout help? each
    strategy's four arms, trades by news score, before and after the model's cut-off; run only
    by `news-research`, never saved as runs; `docs/plans/news-brain-v1.md`), `stats.py` (also the Nifty 500 cash-sweep
    line reported beside the gates, M8 part 2, and `risk_profile`: Sortino, streaks, time
    under water, exposure, turnover; reporting only), `confidence.py` (the evidence-strength
    layer beside the gates, decision 0018: bootstrap intervals, block-bootstrap drawdown,
    trade-order Monte Carlo, concentration, the rating; pure; the walk-forward's
    `robustness` re-runs slippage x2, charges x1.5 and one-session-late entries and reads
    every grid point alone; stored as `summary.confidence`, with `pnl_breakdown` and
    `provenance`: code hash, settings hash, data fingerprint, `app/provenance.py`),
    `job.py` (database). A strategy may set
    `single_regime` (Gate 5 judged in its own regimes) only if registered from 2026-10-18.
    Changing a strategy's rules means a new strategy version; runs are never
    overwritten. The engine is also the risk manager (spec section 5); the sector cap,
    correlation check and position-limit override are opt-in `PortfolioRules`, used by
    paper trading only.
  - `app/news/` the news brain: `labels.py` (subject rules, the LLM's JSON schema and
    prompt, news score, test-set accuracy; pure), `claude.py` (Anthropic API labeller,
    batches; tests use a fake client, never the API), `deepseek.py` (DeepSeek's chat API in
    JSON mode) `ollama.py` (Ollama Cloud) and `gemini.py`
    (Gemini's OpenAI-compatible API), the alternative labellers, and `job.py` (database). Labels are
    stored once per model and `PROMPT_VERSION`; changing the prompt means a new version.
  - `app/fundamentals/` the fundamental brain (decision 0013): `score.py` (TTM, growth,
    P/E against own history, `FUND_SCORE_VERSION`; pure) and `job.py` (load filings from
    NSE's Financial Results CSVs and XBRL, point-in-time `quarters_known`, the stock page;
    `reparse_cached` fills the balance sheet and year-to-date facts of filings stored before
    they were kept) and `health.py` (fundamentals-v2: ROE, ROCE, debt/equity, operating cash
    flow vs profit by financial year, EV/EBITDA from the half-yearly and annual filings'
    balance sheet and cash flow; shown on the stock page, not scored in fund-v1; pure;
    `docs/plans/fundamentals-v2.md`). `app/data/fundamentals.py` parses the CSV and the XBRL
    (pure; contexts `OneD` quarter, `OneI` balance sheet, `FourD` year to date).
  - `app/signals/` the spec section 4 signal: `schema.py` (Pydantic, every field
    required) and `build.py` (engine order -> signal).
  - `app/paper/job.py` paper trading: one account per strategy version, replayed by the
    engine each day; new orders become signals, stored once and never changed. Signals of
    strategies that failed section 6 are research only. See `docs/decisions/0006`. Each
    update also stores every trade's signal-day `context`, the missed-signal and
    performance summaries, and new `paper_events` (the append-only audit trail).
    The paper review (`docs/plans/paper-review-v1.md`, decision 0019): `proposals.py`
    (signal context, groups and their market masks, the proposal rule, the validation
    rule; pure), `review.py` (journal, performance, plan evaluation, root causes,
    observations; pure) and `optimize.py` (database: the review, `strategy_proposals`
    stored once, the forward split, the backtest check on the history before the
    account opened). Proposals are never applied; a passing one becomes a new strategy
    version by hand. Served at `/paper/accounts/{id}/review`, `/paper/accounts/{id}/audit`
    and `/paper/proposals`.
  - `app/alerts/` alerts: `format.py` (signal message, daily summary; pure),
    `channels.py` (Telegram Bot API, SMTP email backup), `job.py` (what is due; every
    alert stored once in `alerts`, so re-runs never send twice), `watchdog.py` (the
    dead-man's switch: a 19:45 alert if the summary didn't go out, `JERON_HEARTBEAT_URL`), `buttons.py` (the
    signal alert's Telegram buttons; pure) and `bot.py` (reads the presses every minute:
    skip with a reason, "I bought it" and the fill typed back; each update stored once in
    `bot_updates`; `docs/plans/ui-v2.md`). Research-only signals
    are only in the summary unless `JERON_ALERT_RESEARCH_SIGNALS` is on.
  - `app/journal/` the journal: `calc.py` (positions from fills, stats with a 95% range
    of the average R and a note under 30 closed trades; pure),
    `basis.py` (fills and stops restated through splits and bonuses, cost unchanged; pure;
    every reader of fills goes through `service.restated`/`entry_fills`, so a post-split
    sale, the broker stop and the equity curve use today's share count;
    `docs/plans/platform-review-v3.md`) and
    `service.py` (database; the journal's own stop is dated by `stop_set_on`). Every signal without an entry is pending. `tradebook.py`
    reads Zerodha's tradebook CSV (pure); `importer.py` turns it into fills, stored with
    the broker's trade id so a re-import adds nothing.
  - `app/exits/` exits for my real positions: `rules.py` (the engine's section 5 exit
    rules on one position; pure, checked against the engine) and `job.py` (the pre-open
    check: action per open position, results and ex-dates ahead, stale-data guard;
    `broker_stop`, the GTT stop to keep at the broker, flagged when the last close raised it;
    `entry_checks`, the live signals valid today re-planned on the real account as "BUYS
    AT THE OPEN"; the tax timing notes).
  - `app/analytics/` `compare.py` (backtest vs paper vs real: gates, expected ranges,
    stages, causes of divergence, the 20-trade early warning; pure), `service.py` (database) and `weekly.py` (weekly
    summary and revalidation, which retires failing strategies' paper accounts);
    `health.py` (the degradation monitor: paper as a percentile of the backtest for that
    many trades, ordinary variance vs deteriorating, frequency/loss/sector flags, the
    50-trade rule's false-retirement rate; pure), `status.py` (Research / Paper / Small
    capital / Approved / Retired and what each promotion needs; pure) and `strategies.py`
    (database: `/strategies`, `/strategies/registry`, `set_status`, `may_resume`; table
    `strategy_status_changes`, append-only; decision 0018, `docs/plans/confidence-v1.md`).
    A retired version paper-trades again only after `may_resume`.
  - `app/sections/` the four sections (swing, intraday, positional, long-term;
    `docs/plans/sections-v1.md`, decision 0014): `calc.py` (what each holds, its state,
    a signal as what/when/how much/why; pure) and `service.py`. Served at `/sections`.
    Long-term is the invest tier (`Tier.INVEST`, wider target and trail in `TIERS`) with
    `quality-trend-v1`, the first strategy on `Market.fund_score` (point-in-time fund-v1)
    and the first with its own exit rule (6 of 7 on NSE data: its holdout lost money,
    research only, `docs/backtests/quality-trend-v1-holdout-report.md`). Intraday is "not running": no intraday data.
  - `app/explain/` explain a stock (decision 0016, `docs/plans/explain-v1.md`):
    `facts.py` (every line a fact with source, date and kind; the brief: why in the scan,
    for, against, what cancels, level scenarios, checklist, unknowns, the setup check;
    pure, no LLM), `narrate.py` (the optional LLM wording: prompt `explain-v1`, the
    checks that every number is in the cited facts and nothing reads as advice or a
    forecast; pure), `writers.py` (the news provider's transport; tests use a fake) and
    `service.py` (database; narrations stored in `explanations`, spend in `llm_usage` as
    `explain:<model>` against the news cap). Served at `/stocks/{symbol}/explain`,
    `/stocks/{symbol}/explain/narrate` and `/stocks/compare`.
  - `app/shareholding/` quarterly shareholding patterns, point in time (decision 0022,
    `docs/plans/shareholding-v1.md`):
    - `app/data/shareholding.py` (pure) reads NSE's `corporate-share-holdings-master` list
      and SEBI's shareholding XBRL from June 2018. Percentages come from share counts on
      SEBI's base (A+B+C2, without depository receipts), and `check` against the list
      decides whether a filing may be scored.
    - `history.py` (pure): `known_quarters` (the newest filing broadcast before a
      moment), `trend` (a year's change, flags), `is_quarter_end` (capital-change filings
      aren't quarters). Pledges are a % of the promoters' holding: pledge only in newer
      filings, "pledged or encumbered" in older ones, always labelled.
    - `job.py`: fetch, gzip cache under `data/shp/`, the resumable backfill
      (`history-done.txt`), the universe (liquid + Nifty 500 + my stocks), the readers.
    - Table `shareholding_filings` (one row per record id and broadcast time; a revision
      is a new row). `shareholding-fetch [--symbol S | --backfill [--limit N]]`, run by
      the autopilot last, in chunks.
    - `fund-v2` (`fundamentals/score.py` `fund_score_v2`, `pledge_reject`): fund-v1's
      points plus rejects above 25% pledged or +10 points in a year. The stock page and
      Compare show it; `quality-trend-v1` and `momentum-quality-v1` keep fund-v1.
    - `Market.pledge_pct`, `promoter_change`, `institution_change` (None unless loaded;
      no strategy reads them yet).
    - `GET /stocks/{symbol}/shareholding`; the stock page's Shareholding card.
  - `app/intel/` company intelligence across the market (`docs/plans/company-intel-v1.md`;
    information, never a signal, decision 0011). Pure modules:
    - `money.py`: bulk and block net buying by stock, with same-day traders left out by
      `deals.parties`; insider buying on the market (a cluster is 2+ insiders); promoter
      selling.
    - `pulse.py`: the news pulse, from the news labels and `news_score`; `verdict` is the
      move against the Nifty 500 around an announcement.
    - `plans.py`: plan groups from NSE subjects (`PLAN_SUBJECTS` must stay within
      `SUBJECT_RULES`); board meetings and ex-dates ahead.
    - `watch.py`: the daily summary's "Your stocks" lines, for held and watched stocks.
    `service.py` is the database side. Served at `/deals/market`, `/news/pulse`,
    `/stocks/{symbol}/plans` and `/calendar` (`app/api/intel.py`). Web: `/stocks/money`,
    `/stocks/news`, `/stocks/calendar` (`src/components/intel.tsx`, `src/lib/intel.ts`) and
    the stock page's "Plans and dates ahead" card.
  - `app/market/` the market mood (decision 0009): `mood.py` (breadth above the 200-day
    EMA, 52-week highs/lows, the engine's regime filter, attack/normal/defend, sector
    strength; pure) and `service.py` (database). Served at `/market/mood`.
  - `app/portfolio/` my real portfolio: `calc.py` (open risk, heat, give-back, sector
    exposure vs settings, idle cash to park in a liquid fund or, with
    `JERON_IDLE_CASH_IN_INDEX`, an index fund; tax timing notes with the rupee tax of selling
    now vs after the 12-month mark; the financial year's ₹1.25 lakh long-term exemption used,
    from journal sales matched first in, first out; long-term is more than 12 months by the
      calendar, `costs.long_term_from`; `account_state`: equity, peak and
    drawdown, realised today and this week, entries this week; pure), `equity.py` (the
    account's daily equity from the journal against the Nifty 500; its peak is the
    guardrails' peak; pure), `risk.py` (the "Bad days" card: beta and Nifty 500 shocks,
    historical one-day VaR and expected shortfall over 500 sessions, each stock's worst
    gap against its stop, correlation; pure, history not a forecast) and `service.py`
    (journal positions + the pre-open exit plan). Served at `/portfolio` (with `account`,
    the Guardrails card), `/portfolio/equity` and `/portfolio/risk`.
  - `app/plan/` trade plans (decision 0010): `calc.py` (the engine's `position_size` and
    `reward_risk`, sized on the journal account's equity and capped at its free cash like
    the engine, `docs/plans/platform-review-v4.md`; spec section 4 checks, heat and sector after the buy, the 5-item
    checklist, the small-trade warning when fixed charges pass 0.1R
    (`costs.small_trade_warning`, also on signal alerts and Trade cards); the real
    account's guardrails (the kill switch, `app/halt.py`, blocks every plan; `guardrails`: spec section 5's drawdown brake and max positions
    per tier, always hard; daily/weekly realised loss limits and a weekly entries cap from
    settings, hard unless `JERON_RISK_LIMITS_BLOCK` is off; decision 0015; paper first from
    `JERON_DRAWDOWN_JOURNAL_PCT` (10%) below the peak: a plan needs a 20-word drawdown note
    and live signal alerts say PAPER ONLY, `docs/plans/post-review-v2.md`); pure) and
    `service.py` (database). `GET /plan/{symbol}`, `POST /plans`;
    plans are never changed (a new one supersedes), journal entries carry `plan_id`.
  - `app/watchlist/` `calc.py` (alert hits, alert keys; pure) and `service.py`; served at
    `/watchlist`. The alerts job sends one alert per item and price (`watch:` keys).
  - `app/settings_store.py` settings changed on the Settings page (`setting_changes`,
    latest per key wins over `.env`); risk code reads `effective_settings(session)`, not
    `get_settings()`. `app/auth.py` makes the web login's scrypt hash and TOTP secret
    (`auth-setup`). The news labeller records spend in `llm_usage` and stops at the
    monthly cap (decision 0012).
  - `app/scheduler.py` APScheduler: `preopen` 08:30 IST, `daily` 16:00 IST on trading
    days, `daily-retry` 19:00 IST, `watchdog` 19:45 IST (only when the session has no scan yet), `weekly` after
    the last session of the week; `catch_up` on start runs what was
    missed while the computer was off; every daily run names its session (`daily --date`,
    default the newest session whose market has closed), so a run that fires late after
    the computer wakes is for the evening it missed, never for a day not yet traded; the autopilot every minute. Runs as the
    `scheduler` service. After `weekly`: `paper-review` and `proposal-validate --limit 2`.
  - `app/autopilot.py` sets an install up without commands (`docs/plans/autopilot-v1.md`):
    history, the first daily run, announcements from stored PR bundles, the news
    backlog, the newest quarterly results once a day (`fundamentals-fetch` over the last
    200 days: fund-v1 expires 200 days after a quarter ends, so without it quality-trend
    and value-trend stop buying), a backtest of every untested strategy version, then `paper`,
    then the shareholding filings (backfill in chunks, then daily; shareholding-v1) (the market
    lane, shared with the scheduler's jobs through `market_lock`); and imports files
    dropped in `imports/` or uploaded (`PUT /imports/{name}`), recognised by their
    columns, filed under `imports/done` or `imports/failed` with a log. Queues
    `backend/seed/nse-results-2016-2026.zip` once when no results are loaded. Each step
    is a CLI command in its own process. `GET /setup` (`app/api/setup.py`) says what is
    done, running, or needs the owner.
  - `app/api/` routes; `security.py` (the Host check against DNS rebinding and the
    `JERON_API_TOKEN` bearer token on every route but `/health`; without one in `.env`,
    Compose's backend makes it in `JERON_API_TOKEN_FILE` on the `api-token` volume; the web
    app sends it, `web/src/lib/api.ts` `apiHeaders` through the server-side
    `lib/api-token.ts`; `tests/test_api_security.py` walks every route);
    `market.py` serves `/market/mood`, `portfolio.py` `/portfolio`;
    `analytics.py` serves `/analytics/compare` and `/analytics/weekly`;
    `stocks.py` `/stocks/ranked` (the latest scan, by industry), `plan.py`, `watchlist.py`;
    `deals.py` `/stocks/{symbol}/deals`; `news.py` `/stocks/{symbol}/news` and `/news/latest`
    (subject-rule labels on read when no LLM label); `fundamentals.py` `/stocks/{symbol}/fundamentals`;
    `dashboard.py` serves `/dashboard`, `/stocks/search` (symbol or
    company name, for the search box), `/stocks/{symbol}`, `/alerts`.
  - `app/cli.py` jobs: `backfill`, `lists`, `crosscheck`, `quality`, `scan`,
    `asm-import`, `daily`, `holidays`, `backtest`, `paper`, `alerts`, `telegram`,
    `events` (board-meeting and announcement history from the PR bundles),
    `events-import` (a board-meeting CSV saved from nseindia.com), `deals` (the day's bulk and
    block deals; `daily` runs it too), `deals-import FILE` (bulk/block deals or insider
    trades saved from nseindia.com), `watchdog`, `stop-all --reason` / `resume` (the kill
    switch, `app/halt.py`, `docs/runbook.md`), `research` (the review's options), `news-research` (the news brain test), `api-token` (the web app's token for the API),
    `fundamentals-import FILE...` (quarterly results from
    Financial Results CSVs saved from nseindia.com), `fundamentals-fetch [--start DATE]`
    (quarters from March 2025: NSE's Financial Results list ends at December 2024, later
    ones are in its Integrated Filing list; `docs/plans/fundamentals-fetch-v1.md`),
    `shareholding-fetch` (shareholding patterns; `app/shareholding/`),
    `fundamentals-reparse [--download]`
    (balance sheets and cash flow of stored filings from the saved XBRL), `news-label`,
    `news-testset`, `news-eval` (news labels, see `app/news/`), `preopen`, `weekly`,
    `strategy-status [VERSION STATUS --reason]` (list, or set a status; decision 0018),
    `paper-review` (strategy proposals from paper trades, forward checks),
    `proposal-validate [ID]` (their backtest check),
    `tradebook FILE`, `auth-setup` (the web login's secrets).
  - `app/calendar/` NSE trading calendar; holidays live in `nse_holidays.csv`. The US's
  is `nyse.py` with `nyse_holidays.csv` (holidays and 13:00 ET early closes,
  `TradingCalendar.is_early_close`). From
    November, a missing next year is warned on `/setup` and in the pre-open check, and
    `tests/test_calendar.py` fails from 1 January of a year not in the file.
  - `alembic/versions/` migrations. Generate with autogenerate, then review.
- `docs/runbook.md` incidents, the kill switch, the heartbeat, the quarterly restore
  drill, a week without Jeron.
- `backup/backup.sh` the nightly `pg_dump` run by the `backup` service; a dump is kept only if
  `pg_restore` reads it, and once a week (`backup.sh verify`) the newest is restored into a
  scratch database, the result in `restore-check.txt`. `backend/app/backups.py` reads that
  folder (`JERON_BACKUPS_MOUNT`) for Setup and the pre-open check (`docs/plans/hardening-v1.md`).
- `web/` Next.js 16 (App Router, TypeScript, Tailwind 4). Navigation: Today (`/`),
  Trade (`/trade`, one tab per section: `/trade/swing`, `/trade/intraday`,
  `/trade/positional`, `/trade/invest`; `src/components/sections.tsx`), Stocks (sector
  heatmap and ranked list; `/watchlist` and `/plan/[symbol]` sit under it), Portfolio, Journal, Research (`/research` hub for scanner, backtests, paper,
  compare, data, spot check, setup; `/paper/performance` is the paper review, one account
  at a time, the 90+ score account first, helpers in `src/lib/paper-review.ts`), Learn (`/learn`, lessons in `src/lib/learn/`, one
  file per track, assembled in `src/lib/lessons.ts`; their Jeron numbers mirror the backend;
  `/learn/glossary`); `/stocks/compare` puts up to three stocks' briefs side by side (picked with the same
  search box, `src/app/stocks/compare/picker.tsx`; rows, leads and differences in
  `src/lib/compare.ts`; `docs/plans/compare-v2.md`); `src/lib/strategy-guide.ts` says how
  to use each strategy's signal (mirrors `strategies.py`, shown on Compare and the stock
  page, `src/components/strategy-guide.tsx`), and
  every stock page has the "Explain this stock" card (`src/app/stocks/[symbol]/brief.tsx`);
  phones get a bottom tab bar (`src/components/nav.tsx`).
  `/setup` shows the autopilot and takes uploads (`src/app/setup/actions.ts`).
  Ctrl+K opens the command palette (`src/components/command-palette.tsx`); the trade
  plan form recalculates through the read-only `/api/plan` route handler.
  Login (password + TOTP, decision 0012): `src/proxy.ts` guards every route (and sets
  the Content Security Policy with a per-request script nonce, `src/lib/csp.ts`; every
  page renders per request, the root layout awaits `connection()`),
  `src/lib/auth.ts`, `src/app/login/`; `/settings` changes risk and alert settings.
  Today opens with the decision strip (regime, heat, candidates, data status), then the
  morning briefing (`src/lib/briefing.ts`, ticks in `src/components/briefing.tsx`), and has
  the Strategy health card (`src/components/strategy-status.tsx`: status, evidence and
  health labels; `/research/strategies` lists every version and the registry); `src/components/trade-picture.tsx` is the R ruler;
  `src/components/explain.tsx` the tap-to-explain sheet and the copyable command (hidden
  on phones). `Table stack` turns rows into cards on phones (`docs/plans/ui-v2.md`).
  Colours are tokens in `src/app/globals.css` (`text-muted`, `border-line`, `text-good`,
  `text-bad`, `bg-accent`...); shared parts in `src/components/ui.tsx` (Card, Stat, Badge,
  Button, Table, EmptyState with the command that fills it). Server components call the
  backend at `JERON_API_URL`; journal writes go through server actions
  (`src/app/journal/actions.ts`), so the browser never calls the API. The stock chart
  uses TradingView Lightweight Charts (client component: ranges, volume, the line against
  the Nifty 500, signal and fill markers; helpers in `src/lib/chart.ts`). Installable PWA
  (`src/app/manifest.ts`).

## Commands

Backend (from `backend/`):
- `uv sync` install
- `uv run pytest -q` tests; one file or test: `uv run pytest -q tests/test_score.py`,
  `uv run pytest -q tests/test_score.py::test_name`, or `-k words`
- Database tests (`tests/test_*_db.py` and others marked `requires_db`) are skipped
  unless `JERON_TEST_DATABASE_URL` is set, e.g.
  `postgresql+psycopg://jeron:jeron@localhost:5432/jeron_test`. CI sets it, so run them
  before pushing changes to database code. `docker compose up -d db` gives a Postgres
  on `localhost:5432`; create the empty `jeron_test` database in it once. The tests
  migrate it and empty every table between tests, so never point it at real data.
- `uv run ruff check . && uv run ruff format --check . && uv run mypy app` (mypy is
  strict; `uv run ruff format .` fixes formatting)
- `uv run python -m app.cli <command>` runs a job (needs `JERON_DATABASE_URL`); in
  Docker, `docker compose exec backend python -m app.cli <command>`
- `uv run alembic revision --autogenerate -m "..."`, `uv run alembic upgrade head`
- `uv run uvicorn app.main:app --reload` (needs `JERON_DATABASE_URL`)

Web (from `web/`):
- `npm ci`, `npm run dev`, `npm run lint`, `npm run typecheck`, `npm test` (Node's test
  runner on `src/lib/*.test.ts`), `npm run build`
- One test file: `node --experimental-strip-types --test src/lib/briefing.test.ts`

Everything: `docker compose up --build` from the repo root (India). With the US
instance too: `docker compose --profile us up --build` (US API on localhost:8001);
`docker compose exec backend-us python -m app.cli market` says what it is.

## Conventions

- Money and prices are `Decimal` / `Numeric`, never float, in stored data.
- Times are IST for market logic; store timestamps with time zone.
- Raw prices are never changed. Adjusted prices are computed on read from NSE
  corporate actions (`source = "nse"`); see `docs/decisions/0003`.
- Indicators run on split/bonus-adjusted prices; the scan refuses to run (and stores a
  blocked run saying why) when the day's quality report FAILs or inputs are missing.
- NSE's archive answers bursts with 403 "Access Denied"; keep requests at about one
  per second and retry (the `Fetcher` does this).
- Backtests report out-of-sample, after-cost numbers only; `tests/test_backtest_engine.py`
  holds golden trades. Keep them passing when touching the engine. `engine-v3` (M8)
  skips a buy that opens above the entry zone and stocks in a 2% or 5% price band;
  paper accounts opened earlier keep `engine-v2`'s rules (`zone_touch_fill`).
- Settings come from env vars prefixed `JERON_` (`app/config.py`), including the risk
  settings (capital, risk %, position limits, sector cap) and the alert secrets (Telegram
  token, SMTP password), which live only in `.env`. Every spec section 5 rule has
  a test listed in `tests/test_risk_rules.py`.
- Every API route needs the API token when `JERON_API_TOKEN` is set (`app/api/security.py`);
  `/health` is the only open path. Server-side web code calls the backend through
  `apiHeaders()`, never a bare `fetch`.
- The trade plan is where the real account's risk rules live: a new limit goes in
  `app/plan/calc.py` `guardrails` with a row in `tests/test_risk_rules.py`.
- CI (`.github/workflows/ci.yml`) runs backend checks, web checks, a dependency audit
  (`pip-audit`, `npm audit`), and a Docker Compose
  smoke test. Keep it green.

### India review tools

See docs/decisions/0024-research-review.md for the controls, data limits and browser
storage. Reproduce the split-sample diagnostic with docs/backtests/selection-stability.md.
Run npm test, npm run typecheck, npm run lint and npm run build in web. In backend
run the archive and selection audit tests alongside the normal test suite.

### Offline India backtest audit

From backend run python -m app.backtest.archive_audit ../docs/backtests/runs-2026-11-01
to compare annualized growth by phase. Strategy equity includes cash interest.
The index sweep replaces interest with index exposure, ignoring switching costs and
taxes. CAGR uses elapsed calendar days divided by 365.25, unlike session-based rates. Optionally pass --tri path.csv with date,close
headers, ISO dates and positive daily Nifty 500 total-return levels. Verify the index
identity and source yourself. Missing sessions fail the comparison. The archived
quality-trend run predates the corrected filings and is unsuitable for ranking.
India scan-wide research is documented in docs/decisions/0025-market-discovery.md. Test with tests/test_discovery.py and tests/test_discovery_db.py.
See docs/decisions/0026-local-research.md for local review files and docs/backtests/multiples-india.md for the offline cohort study.

India stock research agents and verification limits are in docs/decisions/0027-research-agents.md.

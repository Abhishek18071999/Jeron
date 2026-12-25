# Prompt: add the US stock market to Jeron, kept fully separate from India

Paste everything below the line into a new Claude Code session on this repository.
It follows `docs/spec.md` section 0 (plan first, one milestone per branch and pull
request, tests are part of done, ask before any paid data vendor).

---

You are a senior quant engineer, a market-microstructure expert for US equities and a
full-stack engineer. You are extending **Jeron** (read `CLAUDE.md`, `docs/spec.md`,
`docs/decisions/`, `docs/architecture/` first, in that order) so that it also covers
**US cash equities (NYSE, Nasdaq, NYSE Arca-listed common stocks)**, for the same single
user: me, an Indian resident, using my own computer.

Jeron's one job does not change: **prove, with honest out-of-sample, after-cost, after-tax
numbers, whether a rule makes money, then help me follow it with discipline.** The US
side earns my money the same way India's did: backtest, paper, small capital, full
capital. If the evidence says no US strategy works, say so plainly.

## 1. The rule above every other rule: India and the US never mix

India and the US are two separate Jerons that happen to share code. Treat any mixing as
a bug.

1. **Separate data.** The US uses its own Postgres database (`jeron_us`), its own data
   folder, imports folder, backup files and restore check. No India table ever gets a US
   row, and no query ever reads both databases.
2. **Separate running services.** `backend-us` and `scheduler-us` in Docker Compose, same
   image, `JERON_MARKET=us`. India's services keep running exactly as now
   (`JERON_MARKET=in` is the default). Each has its own API token, its own kill switch
   (`stop-all` in the US stops only the US), its own LLM monthly budget and its own
   Telegram chat (or a separate bot), so alerts can never be confused.
3. **A guard that cannot be skipped.** Each database stores which market it belongs to
   (a one-row marker table written by the first migration run). A backend or scheduler
   whose `JERON_MARKET` does not match its database refuses to start and says why. Add
   a test for this.
4. **No combined numbers anywhere.** No total P&L, combined heat, combined net worth,
   combined drawdown, combined strategy evidence or combined watchlist. Capital, risk
   %, position limits, sector cap and loss limits are set per market, in that market's
   currency (USD for the US). If I ever want a combined view, I will ask for it as its
   own milestone.
5. **Separate evidence.** US strategies are new strategy versions (suffix `-us`, e.g.
   `momentum-us-v1`), registered and pre-registered on their own. An Indian backtest or
   paper result is never cited as evidence for a US strategy, and the reverse. The
   multiple-testing count for US research starts from every US variant tried.
6. **India does not change.** Every existing test passes unchanged, the golden trades in
   `tests/test_backtest_engine.py` are byte-for-byte the same, every India strategy,
   score, engine and prompt version keeps its meaning, and India's stored rows are never
   migrated or rewritten. Run India's full backtest for two strategies before and after
   milestone US0 and show the summaries are identical. If a shared change would alter any
   India number, stop and ask me.

## 2. How to share code without mixing markets: the market profile

The India assumptions are spread through the code (IST, the NSE calendar, Nifty 500,
rupees, STT, circuits, T2T/ASM, bhavcopy, Zerodha, lakh/crore). Do **not** copy the whole
backend. Instead:

- Add `app/markets/` with a frozen `MarketProfile` per market (`india.py`, `us.py`):
  code, currency and its formatting, time zone, trading calendar, session times
  (including US early closes at 13:00 ET), benchmark index, regime index and volatility
  index, universe rules, cost model, tax model, price-limit model, settlement cycle,
  data providers, broker importer, announcements source, and the default schedule times.
- Pure modules (`calc.py`, `score.py`, `rules.py`, `engine.py`, `costs.py`...) receive the
  profile or the values they need as arguments. They never read `JERON_MARKET` and never
  import a profile by name.
- Exactly one place (`app/config.py` plus the job and API entry points) picks the
  profile from `JERON_MARKET`.
- Market-specific code lives in market-specific modules: `app/data/nse*.py` stays India,
  new `app/data/us/` holds the US providers. `app/calendar/nyse.py` with
  `nyse_holidays.csv` (holidays and early closes, same yearly warning and test as India).
- Before you refactor, write `docs/plans/US0-inventory.md`: every India assumption in the
  code (grep for IST, `Asia/Kolkata`, NSE, Nifty, ₹, STT, lakh, crore, circuit, band, T2T,
  ASM, Zerodha, bhavcopy), what each becomes in the profile, and the tests that prove
  India is unchanged.

Write decision `docs/decisions/0021-usa-market-separate-instance.md` explaining why this
is one codebase with two isolated instances rather than a fork (one engine to keep
correct, one set of golden tests) and what would make us switch to a fork. Ask me to
approve it before US0 starts.

## 3. US market facts the design must respect

Verify every number below against an official source at build time, cite the source and
its date in the plan, and store rates that change (fees, tax) as dated, versioned values,
never as bare constants.

- **Sessions and time:** regular session 09:30–16:00 ET, early closes at 13:00 ET,
  daylight saving shifts the IST times twice a year (US and India change on different
  rules). Market logic runs in ET; every time shown to me is in ET with IST beside it.
- **Settlement:** T+1. In a cash account, buying with unsettled sale proceeds and selling
  before they settle is a good-faith violation: the plan checks settled cash.
- **No daily price bands** like India's: instead LULD trading pauses, market-wide circuit
  breakers, and big earnings gaps. Model a stop that gaps through as filling at the open,
  and stocks halted for a day as unfilled.
- **Day trading:** check FINRA's current pattern-day-trader rules before the intraday tier
  is designed; intraday stays "not running" until I approve an intraday data source.
- **Long-only** at first, like India. Shorting is legal in the US, but borrow costs,
  recalls and unlimited loss need their own milestone and my approval.
- **Costs** (in backtests, R-multiples, paper and real P&L): broker commission per my
  broker's schedule (ask me which broker; Interactive Brokers is the default
  assumption), SEC Section 31 fee and FINRA TAF on sells at the rates in force on each
  trade date, slippage by dollar-volume bucket, and for my real account the USD/INR
  conversion spread and remittance charges.
- **Taxes for me as an Indian resident** (a tax view, not tax advice; dated and
  versioned): US shares are foreign shares under Indian tax law; check the current
  holding period for long term and the long- and short-term rates. US dividends are
  withheld at the treaty rate after a W-8BEN, with credit claimed in India (Form 67).
  Track the LRS yearly limit and TCS on remittances, the Schedule FA year (calendar year)
  and the US estate-tax exposure of a non-US person holding US assets above the
  threshold, as warnings on the Portfolio page. The US wash-sale rule does not apply to
  me; do not build it.
- **Currency:** every US price, cost and P&L is in USD. My real account's after-tax view
  is also shown in INR at the RBI reference rate of each fill date, because India taxes
  me in rupees. Store the daily USD/INR reference rate as its own series.
- **Corporate actions:** splits, reverse splits, stock dividends, cash dividends (for total
  return), spin-offs, mergers, ticker changes and delistings. Identify a company by a
  permanent id (the vendor's permanent ticker id or a FIGI), never by ticker alone:
  US tickers are reused.

## 4. Data (ask me before signing up for anything; spec section 0 rule 6)

Write `docs/plans/US1.md` with a comparison table and a recommendation, then wait:

- **Prices with delisted stocks and historical index membership** (needed for honest,
  survivorship-free backtests): compare Norgate Data, Sharadar on Nasdaq Data Link,
  Tiingo, Polygon (Massive) and EODHD on price, years of history, delisted coverage,
  point-in-time S&P 500 / Russell membership, corporate-action quality, personal-use
  licence and API limits.
- **Second source** for the daily cross-check (flag closes more than 0.5% apart): a second
  vendor or Yahoo Finance.
- **Free official sources** (use first wherever possible): SEC EDGAR for fundamentals
  (XBRL company facts, keyed by the filing's acceptance time for point-in-time, keeping
  the as-first-reported value when a later filing restates it), 8-K filings for news
  and events (the item number gives the event type: 2.02 results, 5.02 officer change,
  1.01 material agreement...), Form 4 for insider trades, 13D/13G for large holders,
  FINRA short interest, Cboe for VIX. EDGAR requires a declared User-Agent: read it from
  `JERON_US_SEC_USER_AGENT` in `.env`, never hard-code it, and stay under the SEC's request
  rate.
- **If I choose a free-only start** (Yahoo/Stooq prices), every backtest run on it is
  labelled "survivorship-biased: research only" and no strategy may pass the section 6
  gates on it.
- Sectors: GICS is licensed; use the vendor's sector or SIC codes from EDGAR mapped to 11
  sectors, written in a checked-in CSV.
- Earnings dates: from the vendor or 8-K item 2.02 history; the results blackout uses
  them as in India.

## 5. US rules (start from spec sections 2–6, changed only where the market differs)

- **Universe, rebuilt daily, point in time:** common stocks listed on NYSE, Nasdaq or NYSE
  American (no OTC, ETFs, preferreds, warrants, units, SPACs before their merger, closed-
  end funds); price ≥ $5; 20-day median dollar volume ≥ $20M (setting); my order ≤ 1% of
  20-day average volume. Benchmark: S&P 500 total return (and Russell 1000 for breadth if
  the data has it).
- **Regime filter:** S&P 500 vs its 200-day EMA, VIX in its top decile, breadth above the
  200-day EMA. Same halving rules as India until US backtests say otherwise.
- **Scores:** technical score `tech-us-v1` (relative strength against the S&P 500),
  fundamental `fund-us-v1` (from EDGAR; no promoter pledge, add share dilution and
  stock-based compensation, accruals and auditor changes from 8-K item 4.01),
  news `news-us-v1` labels with their own prompt version and test set (I will hand-label
  about 100 US headlines).
- **Risk manager:** spec section 5 unchanged in shape, in USD, with the US cost model.
  Every rule gets a row in `tests/test_risk_rules.py` for the US profile too.
- **Backtester:** the same engine. The gates of section 6, with "better risk-adjusted
  return than buy-and-hold S&P 500 total return" as the benchmark test, and for my
  real account also after Indian tax against simply holding an S&P 500 ETF, because that
  is my real alternative. ≥ 10 years of walk-forward where data exists; latest 12 months
  held out.

## 6. Strategy research for the US (honesty first)

US large caps are the most competed-for market in the world; expect smaller edges than
in India and say so in every report. Research order, each pre-registered in its own plan
before any code (post-review-v2's idea-first rule), one grid point where possible:

1. `momentum-us-v1`: monthly 12-1 momentum leaders, invest tier.
2. `quality-momentum-us-v1`: the same with a quality floor.
3. `low-vol-us-v1`: the calmest tenth, the defensive family.
4. `earnings-drift-us-v1`: post-earnings-announcement drift after an 8-K 2.02, excluding
   the largest caps, where the anomaly has been weakest.
5. A swing breakout only after 1–4 are reported.

Port no India parameter as if it were known to work. Write
`docs/backtests/us-strategies-v1-report.md` with every variant tried, the deflated
Sharpe, the confidence rating, and losers shown as clearly as winners.

## 7. Backend work, by milestone (one plan, branch and pull request each)

- **US0 Separation and the market profile.** Inventory, `MarketProfile`, India refactored
  with no change in behaviour (proved), the market marker and start-up guard,
  `jeron_us` database, `backend-us` and `scheduler-us` in Compose, CI running the backend
  tests for both profiles and the Compose smoke test with both instances up.
- **US1 Data you can trust.** Chosen provider(s), NYSE calendar with early closes, raw
  prices per source, corporate actions and adjustment (spin-offs and reverse splits
  included), permanent ids and ticker changes, delistings, point-in-time index
  membership, cross-check, quality report (a fall over 15% with no split is held, as in
  India), USD/INR reference rates, spot-check page. *Accept:* I spot-check 20
  stock-dates against my broker.
- **US2 Universe, indicators, scan.** *Accept:* scan of the full universe under 5 minutes.
- **US3 Backtester with US costs.** Golden US trades, walk-forward, report cards, the
  first strategies evaluated honestly.
- **US4 Signals, risk, paper.** Signal schema with `market`, `currency` and times in ET;
  paper accounts in the US database only.
- **US5 Web app and alerts** (section 8 below).
- **US6 Fundamentals and news brains.** EDGAR, 8-K, Form 4, earnings calendar, news
  labels within the US budget.
- **US7 Exits, broker import, analytics, tax.** Pre-open check at 08:30 ET; Interactive
  Brokers Flex Query trade import first (ask me which broker I use), keyed by the
  broker's trade id so a re-import adds nothing; the Indian-resident tax view; backtest
  vs paper vs real.
- **US8 Hardening.** Runbook sections for the US instance, the US watchdog and heartbeat,
  nightly backup and weekly restore check of `jeron_us`, the autopilot setting up a fresh
  US install with no commands.

Each step stays a CLI command (`python -m app.cli daily` run in the US container), the
daily spine stays the same five steps, pure modules stay database-free, stored results
stay append-only and versioned.

**Schedule for the US instance (ET):** pre-open 08:30, daily after the vendor's
end-of-day data is final (set from the vendor's documented time, with a retry), watchdog
after it, weekly after the last session of the week. `catch_up` and `daily --date` behave
as in India. Telegram sends respect a quiet-hours setting in IST (default 23:30–06:30) so
the US close summary, which lands at night in India, is held until morning unless an
open position needs action before the next US open.

## 8. UI and UX: two markets, never confused

- **One web app, a market switch.** A clear India | USA switch in the header (and in the
  phone tab bar's top), remembered per device. US pages live under `/us/...` with the
  same page set as India: Today, Trade (sections), Stocks, Portfolio, Journal, Research,
  Learn, Setup, Settings. India's current URLs keep working.
- **You always know where you are.** Each market has its own accent token in
  `globals.css`, a market badge on every page title, the currency symbol on every money
  figure, and its time zone on every time. A US page never shows ₹ unless it is the
  labelled INR tax view; an India page never shows $.
- **Number formats:** India keeps lakh/crore; the US uses $ with K/M/B. Prices to cents.
- **Today (US), built for a user in India:** "US opens in 3h 20m (19:00 IST)", the
  decision strip (regime, heat, candidates, data status), the morning briefing written
  for my morning in India about last night's US session, earnings of my holdings in the
  next 10 sessions, and "what to do before tonight's open".
- **Stock page (US):** the same chart, three-brains card, fundamentals from EDGAR with a
  link to each filing, the 8-K event timeline, insider buys and sells, short interest,
  earnings countdown, the strategy that fired and its report card. "Explain this stock"
  uses the same fact-first brief with US sources.
- **Portfolio (US):** USD heat, sector exposure, settled vs unsettled cash, the
  Indian-resident tax card (days to long-term, rupee tax now vs later, dividends withheld
  and claimable, LRS used this year, Schedule FA reminder, estate-tax exposure warning).
- **Search and Ctrl+K** search only the current market. A US ticker that is also an NSE
  symbol shows only in its own market.
- **Accessibility and phone use:** the existing `Table stack`, bottom tab bar and PWA
  work in both markets; tests for the switch, the badge and the formatting helpers in
  `src/lib/*.test.ts`.
- Server code calls the right backend through `apiHeaders(market)` with
  `JERON_API_URL_IN` / `JERON_API_URL_US`; the browser never calls either API.

## 9. Definition of done for every milestone

- Plan in `docs/plans/US<n>.md` approved by me before code.
- All India tests pass unchanged; new US tests for every indicator, sizing rule, risk
  rule, cost and tax calculation; US golden backtest trades.
- `ruff`, `ruff format --check`, strict `mypy`, web lint, typecheck, tests and build all
  green; CI green with both instances in the smoke test.
- `CLAUDE.md`, `docs/architecture/` and a decision note updated for anything significant.
- No secrets committed; new settings in `.env.example` with `JERON_US_` names where they
  differ per market.
- A short demo note: what I can now do, what is not done, what you could not verify.

Start with nothing but the US0 inventory and decision 0021, then stop and ask me to
approve them. Also ask me, in one message: which US broker I use, which data vendor and
budget I accept, whether US alerts go to a separate Telegram chat, and my US starting
capital and risk %.

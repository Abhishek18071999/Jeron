# US0: Separation and the market profile

Status: built on branch `claude/upbeat-ride-rvipjl`, awaiting review. The brief is
`docs/prompts/usa-market-prompt.md`; the decision is `docs/decisions/0021`.

## Scope (built)
- `JERON_MARKET` setting (`in` default, `us`), `Settings.profile`.
- `app/markets/`: `MarketProfile` (pure data), `india.py`, `us.py`, `profile_for`.
- `app/markets/guard.py` and the `market_marker` table (migration `efb58f22d0e4`): the
  API's start-up, the scheduler, the CLI and `alembic upgrade` refuse another market's
  database; an unmarked database holding stocks is India's.
- The US instance runs only `market`, `api-token`, `auth-setup`, `stop-all`, `resume`;
  its scheduler is idle. Any other command says it is not built for the US yet.
- `python -m app.cli market`: the instance's market, exchanges, session, time zone and
  holiday-calendar status.
- `GET /instance`: market, currency, time zone, session, benchmark (for the web app's
  market labels in US5).
- `app/calendar/nyse.py` and `nyse_holidays.csv` (2025-2027 holidays and 13:00 ET early
  closes; 2026-2027 checked against NYSE's published calendar except 2026's Juneteenth
  and Independence Day, which follow NYSE's rules and are marked unverified; 2025 is
  from memory and is checked against prices in US1). `TradingCalendar` gains early
  closes and per-exchange messages; NSE's messages are unchanged.
- Docker Compose `us` profile: `db-us` (port 5433), `backend-us` (port 8001),
  `scheduler-us`, `backup-us` into `backups-us/`, `imports-us/`, US settings in
  `.env.example` (`JERON_US_*`).
- CI: the Compose smoke test starts the US instance beside India's and checks the
  guard and the command gate.

## Out of scope (later milestones)
Data (US1), universe and scan (US2), US costs and backtests (US3), signals and paper
(US4), the web app's market switch and US pages (US5), fundamentals and news (US6),
exits, broker import and the Indian-resident tax view (US7), hardening (US8). Moving
India's modules onto the profile happens milestone by milestone, each time a US feature
needs a value, with India's tests unchanged.

## Inventory: India assumptions in the backend
Counted with grep over `backend/app` on 2026-12-24 (files, not lines). Each becomes a
profile value or a market-specific module when the US milestone that needs it starts.

| Assumption | Files | Becomes | Milestone |
|---|---|---|---|
| IST / `Asia/Kolkata` | 22 (signals/build `IST`, scheduler, alerts, exits, paper, cli...) | `profile.timezone`; `IST` stays India's constant | US1, US4 |
| `TradingCalendar.default()` (NSE) | 11 (pipeline, scheduler, exits, paper, alerts, setup...) | `profile.calendar()` | US1 |
| NSE names, files, archive | 56 | `app/data/us/` providers behind `DataProvider`; NSE modules stay India's | US1 |
| Nifty 50 / Nifty 500 | 30 (scan score RS, market mood, backtest stats, portfolio risk...) | `profile.benchmark_index`, `regime_index` | US2, US3 |
| ₹, lakh, crore | 21 (costs, plan, alerts format, sections...) | `profile.currency_symbol` and number formats | US4, US5 |
| STT, stamp duty, SEBI fee | 10 (backtest/costs...) | a US cost model (commission, SEC fee, FINRA TAF) chosen by profile | US3 |
| Circuits, price bands | 12 (engine, market, exits, quality...) | `profile.has_price_bands`; trading pauses and gaps for the US | US3 |
| T2T, ASM, GSM surveillance | 13 (universe, scan, pipeline...) | India only; the US universe excludes OTC, ETFs, SPACs... | US2 |
| Zerodha tradebook | 10 (journal importer, costs...) | the US broker's trade file (IBKR Flex Query first, to confirm) | US7 |
| Bhavcopy | 9 | the chosen US price vendor | US1 |

## Tests
- `tests/test_markets.py`: profiles, the setting, the US command gate, the CLI refusing
  `daily` on the US, `/instance`, the NYSE calendar (holidays, early closes, observed
  days, unknown year, coverage warning, this year present).
- `tests/test_markets_db.py`: first use marks the database; the other market is refused
  (API start-up, CLI, migrations); an unmarked database with stocks is India's.
- Every existing test passes unchanged (817 before this milestone).

## Acceptance checks
- `docker compose up` starts India exactly as before.
- `docker compose --profile us up` also starts the US; `curl localhost:8001/instance`
  says `"market":"us"`; `docker compose exec backend-us python -m app.cli market` says
  "Market: USA"; `... backend-us python -m app.cli daily` refuses.
- A US instance pointed at India's database refuses to start.
- CI green.

## Questions for Abhishek before US1
1. Which US broker do you use (Interactive Brokers assumed)?
2. Which price data vendor and monthly budget (comparison table comes with US1's plan:
   Norgate, Sharadar, Tiingo, Polygon, EODHD; or a free, research-only start)?
3. A separate Telegram chat or bot for US alerts?
4. US starting capital (US$) and risk % per trade?

# 0021: The US market is a separate instance of the same codebase

Date: 2026-12-24. Status: accepted (asked for by Abhishek: "do not merge India and the
USA").

**Decision.** Jeron covers US equities (NYSE, Nasdaq, NYSE American) as a second,
fully separate instance of the same code. `JERON_MARKET` (`in`, the default, or `us`)
picks an instance's market. Each market has its own Postgres database, backend,
scheduler, data folder, imports folder, backups, API token, kill switch, alert chat,
LLM budget and risk settings, in its own currency. Docker Compose runs the US as
`db-us`, `backend-us`, `scheduler-us` and `backup-us` under the `us` profile
(`docker compose --profile us up`); a plain `docker compose up` runs India alone, as
before.

What differs between markets is data in a `MarketProfile` (`app/markets/`): calendar,
time zone, currency, exchanges, session times, benchmark, regime and volatility index,
settlement, price bands, and which CLI commands the instance may run. Pure modules take
the profile or its values as arguments; only entry points read `JERON_MARKET`.

**The guard.** Each database records its market in `market_marker`, written the first
time an instance uses it. The API (on start), the scheduler, the CLI and the migrations
refuse a database marked for the other market. An unmarked database that already holds
stocks is India's (every database from before this decision is), so a US instance
refuses it rather than marking it. Tests: `tests/test_markets_db.py`; CI starts both
instances and checks a US instance pointed at India's database refuses it.

**Never combined.** No number adds the two markets: no total P&L, heat, net worth,
drawdown, strategy evidence or watchlist. US strategies are new versions (`-us`) with
their own evidence; India's results are never cited for them, nor the reverse.

**Why one codebase, not a fork.** The engine, the risk rules, the journal and the web
app are most of Jeron, and they are the parts that must be right: one engine with one
set of golden tests is kept correct once. A fork would let the two drift and double
every fix. Separation comes from data (separate databases and services), not separate
code.

**What would make us fork.** If keeping India's behaviour unchanged starts to need
market branches inside pure modules (not just profile values), or a US change keeps
touching India's golden numbers, the US moves to its own repository.

**India does not change.** India's settings, URLs, stored rows, versions and numbers
stay as they are; every existing test passes unchanged. Until the US's own jobs are
built, the US instance runs only `market`, `api-token`, `auth-setup`, `stop-all` and
`resume`, and its scheduler is idle, so it can never run NSE jobs on the US database.

"""The US: common stocks listed on NYSE, Nasdaq and NYSE American.

Its data, scan, backtests and paper trading are built milestone by milestone
(docs/plans/US0.md onwards). The US instance runs only the commands below; the data
commands (US1) run the US pipeline (`app/data/us/pipeline.py`), never India's NSE jobs.
"""

from datetime import time

from app.calendar.nyse import nyse_calendar
from app.markets.profile import Market, MarketProfile

# The login and API secrets, the kill switch, `market` (what this instance is), and
# US1's data commands, US2's scan, US3's backtests and US4's paper trading, dispatched
# to the US jobs by `app.cli`.
US_COMMANDS = frozenset(
    {"auth-setup", "api-token", "stop-all", "resume", "market"}
    | {"lists", "backfill", "quality", "daily", "scan", "backtest", "paper", "alerts"}
    | {"edgar", "tradebook", "watchdog"}
)

US = MarketProfile(
    market=Market.US,
    name="USA",
    currency="USD",
    currency_symbol="$",
    timezone="America/New_York",
    exchanges=("NYSE", "NASDAQ", "NYSE American"),
    session_open=time(9, 30),
    session_close=time(16, 0),
    early_close=time(13, 0),
    benchmark_index="S&P 500",
    regime_index="S&P 500",
    volatility_index="VIX",
    settlement_days=1,
    has_price_bands=False,
    calendar=nyse_calendar,
    all_commands=False,
    commands=US_COMMANDS,
)

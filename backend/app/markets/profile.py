"""What differs between markets, as plain data (pure: no database, no settings)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
from enum import StrEnum

from app.calendar.nse import TradingCalendar


class Market(StrEnum):
    IN = "in"
    US = "us"


@dataclass(frozen=True)
class MarketProfile:
    market: Market
    name: str
    # ISO 4217 code and the symbol shown before amounts.
    currency: str
    currency_symbol: str
    # Market logic (sessions, the scheduler, "today") runs in this time zone.
    timezone: str
    exchanges: tuple[str, ...]
    session_open: time
    session_close: time
    # The close on an early-close day; None where the market has none.
    early_close: time | None
    # The index strategies are measured against, and the one the regime filter reads.
    benchmark_index: str
    regime_index: str
    volatility_index: str
    # Trading days from trade to settlement.
    settlement_days: int
    # True where each stock has a daily price band (India's circuits); the US has
    # trading pauses (LULD) instead.
    has_price_bands: bool
    calendar: Callable[[], TradingCalendar]
    # The CLI commands this market's instance can run. India: every command. A market
    # whose jobs are not built yet lists only the safe ones, so its scheduler and CLI
    # can never run another market's jobs against its database.
    all_commands: bool
    commands: frozenset[str]

    def allows(self, command: str) -> bool:
        return self.all_commands or command in self.commands


def profile_for(market: Market | str) -> MarketProfile:
    from app.markets.india import INDIA
    from app.markets.us import US

    return {Market.IN: INDIA, Market.US: US}[Market(market)]

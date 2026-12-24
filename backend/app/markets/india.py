"""India: NSE cash equities, the market Jeron was built for (docs/spec.md)."""

from datetime import time

from app.calendar.nse import TradingCalendar
from app.markets.profile import Market, MarketProfile

INDIA = MarketProfile(
    market=Market.IN,
    name="India",
    currency="INR",
    currency_symbol="₹",
    timezone="Asia/Kolkata",
    exchanges=("NSE", "BSE"),
    session_open=time(9, 15),
    session_close=time(15, 30),
    early_close=None,
    benchmark_index="NIFTY 500",
    regime_index="NIFTY 50",
    volatility_index="INDIA VIX",
    settlement_days=1,
    has_price_bands=True,
    calendar=TradingCalendar.default,
    all_commands=True,
    commands=frozenset(),
)

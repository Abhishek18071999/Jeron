"""The markets Jeron covers, each as a separate instance (decision 0021).

India (NSE) and the US (NYSE, Nasdaq) never share a database, a running service, an
account or a number. One codebase serves both: `JERON_MARKET` picks the instance's
market, and the market's `MarketProfile` holds what differs between them (calendar,
time zone, currency, benchmark, settlement...). Pure modules take the profile, or the
values they need, as arguments; only entry points read `JERON_MARKET`
(`app.config.Settings.market`).
"""

from app.markets.profile import Market, MarketProfile, profile_for

__all__ = ["Market", "MarketProfile", "profile_for"]

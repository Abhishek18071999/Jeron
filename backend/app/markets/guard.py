"""Keeps each market's instance on its own database (decision 0021).

The database records its market in `market_marker`. On start, the API, the scheduler,
the CLI and the migrations check it:

- marked for this instance's market: go on;
- marked for the other market: refuse, saying which;
- not marked yet: mark it for this market, unless this is not India and the database
  already holds instruments (every database with data from before the US existed is
  India's), which is refused.

Nothing here reads settings; callers pass the market.
"""

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.markets.profile import Market, profile_for
from app.models import MarketMarker


class MarketMismatchError(RuntimeError):
    pass


def _refusal(database: Market, instance: Market) -> str:
    return (
        f"This database belongs to the {profile_for(database).name} market, but this "
        f"instance runs with JERON_MARKET={instance.value} ({profile_for(instance).name}). "
        "India and the US each have their own database (decision 0021): point "
        "JERON_DATABASE_URL at this market's database, or set JERON_MARKET to match."
    )


def marked_market(session: Session) -> Market | None:
    markets = session.scalars(select(MarketMarker.market)).all()
    if len(markets) > 1:
        raise MarketMismatchError(f"The database is marked for several markets: {markets}")
    return Market(markets[0]) if markets else None


def check_database(session: Session, market: Market) -> Market:
    """Checks (and on first use writes) the database's market; raises
    MarketMismatchError when it is another market's database."""
    marked = marked_market(session)
    if marked is not None:
        if marked != market:
            raise MarketMismatchError(_refusal(marked, market))
        return marked
    if market != Market.IN:
        has_data = session.execute(text("SELECT 1 FROM instruments LIMIT 1")).first()
        if has_data is not None:
            raise MarketMismatchError(
                "This database has no market mark but already holds stocks, so it is "
                f"India's; an instance with JERON_MARKET={market.value} will not use it. "
                + _refusal(Market.IN, market)
            )
    session.add(MarketMarker(market=market.value))
    session.commit()
    return market


def check_connection(connection: Connection, market: Market) -> None:
    """For the migrations: refuses another market's database; writes nothing (the
    marker table may not exist yet)."""
    if not inspect(connection).has_table(MarketMarker.__tablename__):
        return
    rows: list[str] = list(
        connection.execute(text("SELECT market FROM market_marker")).scalars().all()
    )
    for marked in rows:
        if Market(marked) != market:
            raise MarketMismatchError(_refusal(Market(marked), market))

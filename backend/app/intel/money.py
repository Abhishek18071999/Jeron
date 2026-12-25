"""Who is buying and selling across the market (company-intel-v1). Pure.

Bulk and block deals: per stock, the net buying of the firms that kept the shares.
Firms that bought and sold the same stock on the same day (market makers, high-frequency
traders) are left out by `deals.parties`, the stock page's own rule (decision 0011).

Insider trades: on-market buying and selling per stock, promoters apart. "Cluster
buying" is two or more different insiders buying on the market in the window, the
pattern studies of insider trading find most informative. ESOPs, gifts and off-market
transfers are counted, never summed: the person did not choose the price.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.data.deals import BLOCK, BUY, Deal, InsiderTrade, parties

CLUSTER_PEOPLE = 2


@dataclass(frozen=True)
class StockMoney:
    symbol: str
    bought_value: Decimal  # by the firms that kept the shares
    sold_value: Decimal
    top_buyer: str | None
    top_buyer_value: Decimal
    top_seller: str | None
    top_seller_value: Decimal  # positive rupees
    deals: int  # deals by the firms that kept the shares
    block_deals: int
    day_trader_deals: int  # left out
    last_day: date

    @property
    def net_value(self) -> Decimal:
        return self.bought_value - self.sold_value


def by_symbol(deals: Iterable[Deal]) -> dict[str, list[Deal]]:
    out: dict[str, list[Deal]] = defaultdict(list)
    for d in deals:
        out[d.symbol].append(d)
    return out


def holders(deals: Sequence[Deal]) -> set[str]:
    """Clients of these deals (one stock's) that are not same-day traders."""
    return {p.name for p in parties(deals) if not p.day_trader}


def stock_money(deals: Iterable[Deal]) -> list[StockMoney]:
    """One row per stock with deals by firms that kept the shares, by symbol."""
    out = []
    for symbol, found in sorted(by_symbol(deals).items()):
        keep = holders(found)
        kept = [d for d in found if d.client in keep]
        if not kept:
            continue
        people = parties(kept)
        buyers = [p for p in people if p.net_value > 0]
        sellers = [p for p in people if p.net_value < 0]
        top_buyer = max(buyers, key=lambda p: p.net_value, default=None)
        top_seller = min(sellers, key=lambda p: p.net_value, default=None)
        out.append(
            StockMoney(
                symbol=symbol,
                bought_value=sum((d.value for d in kept if d.side == BUY), Decimal(0)),
                sold_value=sum((d.value for d in kept if d.side != BUY), Decimal(0)),
                top_buyer=top_buyer.name if top_buyer else None,
                top_buyer_value=top_buyer.net_value if top_buyer else Decimal(0),
                top_seller=top_seller.name if top_seller else None,
                top_seller_value=-top_seller.net_value if top_seller else Decimal(0),
                deals=len(kept),
                block_deals=sum(1 for d in kept if d.kind == BLOCK),
                day_trader_deals=len(found) - len(kept),
                last_day=max(d.day for d in kept),
            )
        )
    return out


def biggest_deals(deals: Iterable[Deal], top: int = 20) -> list[Deal]:
    """The largest single deals by firms that kept the shares, biggest first."""
    kept = []
    for found in by_symbol(deals).values():
        keep = holders(found)
        kept += [d for d in found if d.client in keep]
    return sorted(kept, key=lambda d: (-d.value, d.day, d.symbol))[:top]


@dataclass(frozen=True)
class InsiderStock:
    symbol: str
    bought_value: Decimal  # on the market, every insider
    sold_value: Decimal
    promoter_bought: Decimal
    promoter_sold: Decimal
    buyers: int  # different people buying on the market
    sellers: int
    trades: int  # on the market
    other_modes: int  # ESOPs, gifts, off-market: counted, not summed
    last_disclosed: date

    @property
    def net_value(self) -> Decimal:
        return self.bought_value - self.sold_value

    @property
    def cluster(self) -> bool:
        """Two or more different insiders bought on the market, and buying outweighed
        selling."""
        return self.buyers >= CLUSTER_PEOPLE and self.net_value > 0


def insider_stocks(trades: Iterable[InsiderTrade]) -> list[InsiderStock]:
    grouped: dict[str, list[InsiderTrade]] = defaultdict(list)
    for t in trades:
        grouped[t.symbol].append(t)
    out = []
    for symbol, found in sorted(grouped.items()):
        market = [t for t in found if t.on_market]

        def total(rows: Iterable[InsiderTrade]) -> Decimal:
            return sum((t.value or Decimal(0) for t in rows), Decimal(0))

        buys = [t for t in market if t.side == BUY]
        sells = [t for t in market if t.side != BUY]
        out.append(
            InsiderStock(
                symbol=symbol,
                bought_value=total(buys),
                sold_value=total(sells),
                promoter_bought=total(t for t in buys if t.is_promoter),
                promoter_sold=total(t for t in sells if t.is_promoter),
                buyers=len({t.person.strip().lower() for t in buys}),
                sellers=len({t.person.strip().lower() for t in sells}),
                trades=len(market),
                other_modes=len(found) - len(market),
                last_disclosed=max(t.disclosed for t in found),
            )
        )
    return out


@dataclass(frozen=True)
class MarketMoney:
    buying: list[StockMoney]  # net buying, biggest first
    selling: list[StockMoney]  # net selling, biggest first
    biggest: list[Deal]
    insider_buying: list[InsiderStock]  # clusters first, then by net value
    promoter_selling: list[InsiderStock]  # by promoters' sales on the market
    day_trader_deals: int  # deals left out as same-day trading


def market_money(
    deals: Iterable[Deal], trades: Iterable[InsiderTrade], top: int = 15
) -> MarketMoney:
    found = list(deals)
    stocks = stock_money(found)
    insiders = insider_stocks(trades)
    return MarketMoney(
        buying=sorted((s for s in stocks if s.net_value > 0), key=lambda s: -s.net_value)[:top],
        selling=sorted((s for s in stocks if s.net_value < 0), key=lambda s: s.net_value)[:top],
        biggest=biggest_deals(found, top),
        insider_buying=sorted(
            (s for s in insiders if s.net_value > 0),
            key=lambda s: (not s.cluster, -s.net_value),
        )[:top],
        promoter_selling=sorted(
            (s for s in insiders if s.promoter_sold > 0), key=lambda s: -s.promoter_sold
        )[:top],
        day_trader_deals=len(found) - sum(s.deals for s in stocks),
    )

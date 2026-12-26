"""Company intelligence across the market (docs/plans/company-intel-v1.md): who is buying
(`/deals/market`), company-wise good and bad news (`/news/pulse`), a company's plans and
dates ahead (`/stocks/{symbol}/plans`) and the market's calendar (`/calendar`).
Information only; nothing here feeds a signal (decision 0011)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data.deals import Deal
from app.db import get_session
from app.intel import service
from app.intel.money import InsiderStock, StockMoney
from app.intel.plans import GROUP_NAMES, TAG_NAMES, DateAhead, PlanGroup
from app.intel.pulse import CompanyPulse, PulseItem
from app.news.job import missing_key
from app.news.labels import EventType
from app.signals.build import IST

router = APIRouter(tags=["intel"])
SessionDep = Annotated[Session, Depends(get_session)]
Scope = Literal["nifty500", "all", "mine"]
SCOPE_WORDS = {
    "nifty500": "Nifty 500 stocks",
    "all": "every NSE stock",
    "mine": "the stocks you hold and watch",
}


def _today(day: date | None) -> date:
    return day or datetime.now(IST).date()


def _rupees(value: Decimal) -> Decimal:
    return value.quantize(Decimal("1"))


class CoverageOut(BaseModel):
    first: date | None
    last: date | None
    days: int


class StockMoneyOut(BaseModel):
    symbol: str
    name: str | None
    net_value: Decimal
    bought_value: Decimal
    sold_value: Decimal
    top_buyer: str | None
    top_buyer_value: Decimal
    top_seller: str | None
    top_seller_value: Decimal
    deals: int
    block_deals: int
    last_day: date


class BigDealOut(BaseModel):
    day: date
    symbol: str
    name: str | None
    kind: str
    client: str
    side: str
    quantity: int
    price: Decimal
    value: Decimal


class InsiderStockOut(BaseModel):
    symbol: str
    name: str | None
    net_value: Decimal
    bought_value: Decimal
    sold_value: Decimal
    promoter_bought: Decimal
    promoter_sold: Decimal
    buyers: int
    sellers: int
    trades: int
    other_modes: int
    cluster: bool
    last_disclosed: date


class MarketMoneyOut(BaseModel):
    since: date
    day: date
    scope: str
    scope_words: str
    buying: list[StockMoneyOut]
    selling: list[StockMoneyOut]
    biggest: list[BigDealOut]
    insider_buying: list[InsiderStockOut]
    promoter_selling: list[InsiderStockOut]
    day_trader_deals: int
    deals_coverage: CoverageOut
    insider_coverage: CoverageOut


def _stock(s: StockMoney, names: dict[str, str]) -> StockMoneyOut:
    return StockMoneyOut(
        symbol=s.symbol,
        name=names.get(s.symbol),
        net_value=_rupees(s.net_value),
        bought_value=_rupees(s.bought_value),
        sold_value=_rupees(s.sold_value),
        top_buyer=s.top_buyer,
        top_buyer_value=_rupees(s.top_buyer_value),
        top_seller=s.top_seller,
        top_seller_value=_rupees(s.top_seller_value),
        deals=s.deals,
        block_deals=s.block_deals,
        last_day=s.last_day,
    )


def _deal(d: Deal, names: dict[str, str]) -> BigDealOut:
    return BigDealOut(
        day=d.day,
        symbol=d.symbol,
        name=names.get(d.symbol),
        kind=d.kind,
        client=d.client,
        side=d.side,
        quantity=d.quantity,
        price=d.price,
        value=_rupees(d.value),
    )


def _insider(s: InsiderStock, names: dict[str, str]) -> InsiderStockOut:
    return InsiderStockOut(
        symbol=s.symbol,
        name=names.get(s.symbol),
        net_value=_rupees(s.net_value),
        bought_value=_rupees(s.bought_value),
        sold_value=_rupees(s.sold_value),
        promoter_bought=_rupees(s.promoter_bought),
        promoter_sold=_rupees(s.promoter_sold),
        buyers=s.buyers,
        sellers=s.sellers,
        trades=s.trades,
        other_modes=s.other_modes,
        cluster=s.cluster,
        last_disclosed=s.last_disclosed,
    )


@router.get("/deals/market")
def market_deals(
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    scope: Scope = "nifty500",
    day: Annotated[date | None, Query()] = None,
) -> MarketMoneyOut:
    """Who bought and sold in size across the market over the last `days`: net buying
    and selling by stock in bulk and block deals (same-day traders left out), the
    biggest deals, insider buying on the market (clusters first) and promoter selling."""
    v = service.money_view(session, _today(day), days, scope)
    m = v.money
    return MarketMoneyOut(
        since=v.since,
        day=v.day,
        scope=scope,
        scope_words=SCOPE_WORDS[scope],
        buying=[_stock(s, v.names) for s in m.buying],
        selling=[_stock(s, v.names) for s in m.selling],
        biggest=[_deal(d, v.names) for d in m.biggest],
        insider_buying=[_insider(s, v.names) for s in m.insider_buying],
        promoter_selling=[_insider(s, v.names) for s in m.promoter_selling],
        day_trader_deals=m.day_trader_deals,
        deals_coverage=CoverageOut(
            first=v.deals_coverage.first, last=v.deals_coverage.last, days=v.deals_coverage.days
        ),
        insider_coverage=CoverageOut(
            first=v.insider_coverage.first,
            last=v.insider_coverage.last,
            days=v.insider_coverage.days,
        ),
    )


class PulseItemOut(BaseModel):
    day: date
    event_type: str
    sentiment: int
    reason: str
    subject: str | None
    text: str
    # The stock's move against the Nifty 500 around the announcement, in percent.
    verdict_pct: float | None


class CompanyPulseOut(BaseModel):
    symbol: str
    name: str | None
    score: float
    good: int
    bad: int
    latest: date
    best: PulseItemOut | None
    worst: PulseItemOut | None


class PulseOut(BaseModel):
    since: date
    day: date
    scope: str
    scope_words: str
    event_type: str | None
    positive: list[CompanyPulseOut]
    negative: list[CompanyPulseOut]
    companies: int
    labelled: int
    labeller_ready: bool
    note: str | None


def _pulse_item(i: PulseItem | None, v: service.PulseView) -> PulseItemOut | None:
    if i is None:
        return None
    return PulseItemOut(
        day=i.day,
        event_type=i.event_type.value,
        sentiment=i.sentiment,
        reason=i.reason,
        subject=i.subject,
        text=i.text,
        verdict_pct=v.verdicts.get((i.symbol, i.day)),
    )


def _company(p: CompanyPulse, v: service.PulseView) -> CompanyPulseOut:
    return CompanyPulseOut(
        symbol=p.symbol,
        name=v.names.get(p.symbol),
        score=p.score,
        good=p.good,
        bad=p.bad,
        latest=p.latest,
        best=_pulse_item(p.best, v),
        worst=_pulse_item(p.worst, v),
    )


@router.get("/news/pulse")
def news_pulse(
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=180)] = 30,
    scope: Scope = "nifty500",
    event_type: EventType | None = None,
    day: Annotated[date | None, Query()] = None,
) -> PulseOut:
    """Companies with the best and worst news over the last `days`, by the news
    brain's score (50 = neutral), each with its strongest good and bad item and how the
    market took it."""
    v = service.pulse_view(session, _today(day), days, scope, event_type)
    settings = get_settings()
    note = None
    if not settings.news_ready:
        note = (
            missing_key(settings).split(":")[0]
            + ", so new announcements are not being labelled good or bad."
        )
    elif not v.labelled:
        note = (
            "No labelled announcements in this period yet: the labeller reads new ones "
            "after each daily run."
        )
    return PulseOut(
        since=v.since,
        day=v.day,
        scope=scope,
        scope_words=SCOPE_WORDS[scope],
        event_type=event_type.value if event_type else None,
        positive=[_company(p, v) for p in v.positive],
        negative=[_company(p, v) for p in v.negative],
        companies=v.companies,
        labelled=v.labelled,
        labeller_ready=settings.news_ready,
        note=note,
    )


class DateAheadOut(BaseModel):
    day: date
    symbol: str
    name: str | None
    kind: str
    what: str
    tags: list[str]
    mine: str | None  # "held" / "watched"


def _ahead(d: DateAhead, names: dict[str, str], mine: dict[str, bool]) -> DateAheadOut:
    held = mine.get(d.symbol)
    return DateAheadOut(
        day=d.day,
        symbol=d.symbol,
        name=names.get(d.symbol),
        kind=d.kind,
        what=d.what,
        tags=list(d.tags),
        mine=None if held is None else ("held" if held else "watched"),
    )


class PlanItemOut(BaseModel):
    day: date
    subject: str | None
    text: str
    sentiment: int | None
    reason: str


class PlanGroupOut(BaseModel):
    group: str
    name: str
    items: list[PlanItemOut]


class PlansOut(BaseModel):
    symbol: str
    since: date
    groups: list[PlanGroupOut]  # only groups with items, in GROUP_NAMES order
    ahead: list[DateAheadOut]


@router.get("/stocks/{symbol}/plans")
def stock_plans(
    symbol: str, session: SessionDep, day: Annotated[date | None, Query()] = None
) -> PlansOut:
    """What the company said it will do over the last year (its announcements about
    capacity, orders, deals, capital and outlook) and its board meetings and ex-dates
    ahead."""
    v = service.plans_view(session, symbol, _today(day))
    groups = []
    for group in PlanGroup:
        items = [
            PlanItemOut(
                day=p.day, subject=p.subject, text=p.text, sentiment=p.sentiment, reason=p.reason
            )
            for p in v.plans
            if p.group == group
        ]
        if items:
            groups.append(PlanGroupOut(group=group.value, name=GROUP_NAMES[group], items=items))
    return PlansOut(
        symbol=v.symbol, since=v.since, groups=groups, ahead=[_ahead(d, {}, {}) for d in v.ahead]
    )


class CalendarOut(BaseModel):
    start: date
    end: date
    scope: str
    scope_words: str
    dates: list[DateAheadOut]
    counts: dict[str, int]  # by tag
    tag_names: dict[str, str]


@router.get("/calendar")
def calendar(
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=120)] = 30,
    scope: Scope = "nifty500",
    day: Annotated[date | None, Query()] = None,
) -> CalendarOut:
    """Board meetings (results, dividends, fund raising, buybacks, bonus, splits) and
    ex-dates from today to `days` ahead, with the stocks I hold and watch marked."""
    v = service.calendar_view(session, _today(day), days, scope)
    counts: dict[str, int] = {}
    for d in v.dates:
        for tag in d.tags:
            counts[tag] = counts.get(tag, 0) + 1
    return CalendarOut(
        start=v.start,
        end=v.end,
        scope=scope,
        scope_words=SCOPE_WORDS[scope],
        dates=[_ahead(d, v.names, v.mine) for d in v.dates],
        counts=counts,
        tag_names=TAG_NAMES,
    )

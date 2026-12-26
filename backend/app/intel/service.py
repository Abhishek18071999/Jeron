"""Company intelligence from the database (company-intel-v1): loads the stored deals,
insider trades, announcements with their labels, board meetings and corporate actions,
and hands them to the pure modules. Reads only; nothing here is stored or signalled."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calendar.nse import TradingCalendar, UnknownCalendarYearError
from app.config import get_settings
from app.data import store
from app.data.deals import Deal, InsiderTrade
from app.data.events import BoardMeeting
from app.data.nse_lists import NIFTY_500
from app.enums import CorporateActionType, Exchange
from app.intel.money import MarketMoney, market_money
from app.intel.plans import DateAhead, PlanGroup, dates_ahead, plan_group
from app.intel.pulse import CompanyPulse, PulseItem, company_pulse, ranked, verdict
from app.intel.watch import YourStock, your_stock_lines
from app.journal.service import entry_views
from app.models import Announcement, BlockDeal, InsiderTradeRow, Instrument, WatchlistItem
from app.models import BoardMeeting as BoardMeetingRow
from app.models import NewsLabel as NewsLabelRow
from app.news.job import labeller_name
from app.news.labels import PROMPT_VERSION, EventType

SCOPES = ("nifty500", "all", "mine")
PLANS_DAYS = 365
DATES_AHEAD_DAYS = 120
YOUR_DATES_SESSIONS = 5
SHARE_COUNT = (CorporateActionType.SPLIT, CorporateActionType.BONUS)


def names(session: Session, symbols: Iterable[str]) -> dict[str, str]:
    wanted = sorted(set(symbols))
    if not wanted:
        return {}
    rows = session.execute(
        select(Instrument.symbol, Instrument.name).where(
            Instrument.exchange == Exchange.NSE, Instrument.symbol.in_(wanted)
        )
    )
    return {symbol: name for symbol, name in rows if name}


def my_stocks(session: Session, day: date) -> list[YourStock]:
    """Open journal positions (held) and the watchlist."""
    held = {v.entry.ticker for v in entry_views(session, as_of=day) if v.position.status == "open"}
    watched = set(session.scalars(select(WatchlistItem.ticker)))
    return [YourStock(s, s in held) for s in sorted(held | watched)]


def scope_symbols(session: Session, scope: str, day: date) -> set[str] | None:
    """The symbols a view covers: None for every stock. Nifty 500 falls back to every
    stock when no membership is stored."""
    if scope == "mine":
        return {s.symbol for s in my_stocks(session, day)}
    if scope == "nifty500":
        return store.index_members(session, NIFTY_500, day) or None
    return None


def _keep(symbol: str, allowed: set[str] | None) -> bool:
    return allowed is None or symbol in allowed


# --- Big money ---------------------------------------------------------------------------


def deals_between(session: Session, start: date, end: date) -> list[Deal]:
    rows = session.scalars(
        select(BlockDeal)
        .where(BlockDeal.day.between(start, end))
        .order_by(BlockDeal.day, BlockDeal.id)
    )
    return [
        Deal(r.day, r.symbol, r.kind, r.client, r.side, r.quantity, r.price, r.remarks)
        for r in rows
    ]


def insider_between(session: Session, start: date, end: date) -> list[InsiderTrade]:
    rows = session.scalars(
        select(InsiderTradeRow)
        .where(InsiderTradeRow.disclosed.between(start, end))
        .order_by(InsiderTradeRow.disclosed, InsiderTradeRow.id)
    )
    return [
        InsiderTrade(
            symbol=r.symbol,
            person=r.person,
            category=r.category,
            side=r.side,
            quantity=r.quantity,
            value=r.value,
            traded_from=r.traded_from,
            traded_to=r.traded_to,
            disclosed=r.disclosed,
            mode=r.mode,
            before_pct=r.before_pct,
            after_pct=r.after_pct,
        )
        for r in rows
    ]


@dataclass(frozen=True)
class MoneyView:
    since: date
    day: date
    money: MarketMoney
    names: dict[str, str]
    deals_coverage: store.Coverage
    insider_coverage: store.Coverage


def money_view(session: Session, day: date, days: int, scope: str) -> MoneyView:
    since = day - timedelta(days=days)
    allowed = scope_symbols(session, scope, day)
    found = [d for d in deals_between(session, since, day) if _keep(d.symbol, allowed)]
    trades = [t for t in insider_between(session, since, day) if _keep(t.symbol, allowed)]
    money = market_money(found, trades)
    shown = (
        [s.symbol for s in money.buying + money.selling]
        + [d.symbol for d in money.biggest]
        + [s.symbol for s in money.insider_buying + money.promoter_selling]
    )
    return MoneyView(
        since,
        day,
        money,
        names(session, shown),
        store.deals_coverage(session, since),
        store.insider_coverage(session, since),
    )


# --- News pulse --------------------------------------------------------------------------


def labelled_news(session: Session, start: date, end: date) -> list[PulseItem]:
    """Announcements from `start` to `end` with the current labeller's label."""
    labeller = labeller_name(get_settings())
    rows = session.execute(
        select(
            Announcement.symbol,
            Announcement.day,
            Announcement.subject,
            Announcement.text,
            NewsLabelRow.event_type,
            NewsLabelRow.sentiment,
            NewsLabelRow.reason,
        )
        .join(NewsLabelRow, NewsLabelRow.announcement_id == Announcement.id)
        .where(
            Announcement.day.between(start, end),
            NewsLabelRow.labeller == labeller,
            NewsLabelRow.prompt_version == PROMPT_VERSION,
        )
        .order_by(Announcement.day, Announcement.id)
    )
    return [
        PulseItem(symbol, day, EventType(kind), sentiment, reason or "", subject, text)
        for symbol, day, subject, text, kind, sentiment, reason in rows
    ]


def market_verdicts(
    session: Session, items: Iterable[PulseItem], day: date
) -> dict[tuple[str, date], float | None]:
    """How the market took each item: `pulse.verdict` against the Nifty 500."""
    wanted = {(i.symbol, i.day) for i in items}
    if not wanted:
        return {}
    start = min(d for _, d in wanted) - timedelta(days=10)
    index = store.index_closes(session, NIFTY_500, start, day + timedelta(days=10))
    out: dict[tuple[str, date], float | None] = {}
    for symbol in sorted({s for s, _ in wanted}):
        closes = {
            b.trade_date: b.close
            for b in store.symbol_bars(
                session, symbol, store.NSE_BARS, start, day + timedelta(days=10)
            )
        }
        changes = [
            a.record.ex_date
            for a in store.symbol_actions(session, symbol, store.NSE_ACTIONS)
            if a.record.action_type in SHARE_COUNT
        ]
        for s, d in wanted:
            if s == symbol:
                out[(s, d)] = verdict(closes, index, d, changes)
    return out


@dataclass(frozen=True)
class PulseView:
    since: date
    day: date
    positive: list[CompanyPulse]
    negative: list[CompanyPulse]
    companies: int  # with labelled news in the window
    labelled: int  # labelled announcements in the window
    verdicts: dict[tuple[str, date], float | None]
    names: dict[str, str]


def pulse_view(
    session: Session, day: date, days: int, scope: str, event_type: EventType | None = None
) -> PulseView:
    since = day - timedelta(days=days)
    allowed = scope_symbols(session, scope, day)
    items = [
        i
        for i in labelled_news(session, since, day)
        if _keep(i.symbol, allowed) and (event_type is None or i.event_type == event_type)
    ]
    pulses = company_pulse(items, day)
    positive, negative = ranked(pulses)
    strongest = [p.best for p in positive if p.best] + [p.worst for p in negative if p.worst]
    return PulseView(
        since,
        day,
        positive,
        negative,
        len(pulses),
        len(items),
        market_verdicts(session, strongest, day),
        names(session, [p.symbol for p in positive + negative]),
    )


# --- Plans and dates ahead -----------------------------------------------------------------


def meetings_between(
    session: Session, start: date, end: date, symbol: str | None = None
) -> list[BoardMeeting]:
    stmt = select(BoardMeetingRow).where(BoardMeetingRow.meeting_date.between(start, end))
    if symbol:
        stmt = stmt.where(BoardMeetingRow.symbol == symbol)
    return [
        BoardMeeting(r.symbol, r.meeting_date, r.purpose, r.description, r.announced_at)
        for r in session.scalars(stmt)
    ]


def ahead(
    session: Session, start: date, end: date, symbols: Iterable[str] | None = None
) -> list[DateAhead]:
    wanted = None if symbols is None else sorted(set(symbols))
    meetings = meetings_between(session, start, end)
    if wanted is not None:
        meetings = [m for m in meetings if m.symbol in wanted]
    actions = store.actions_between(session, store.NSE_ACTIONS, start, end, wanted)
    return dates_ahead(meetings, actions, start, end)


@dataclass(frozen=True)
class PlanItem:
    group: PlanGroup
    day: date
    subject: str | None
    text: str
    sentiment: int | None  # the labeller's, when it read it
    reason: str


@dataclass(frozen=True)
class PlansView:
    symbol: str
    since: date
    plans: list[PlanItem]  # newest first
    ahead: list[DateAhead]


def plans_view(session: Session, symbol: str, day: date) -> PlansView:
    symbol = symbol.strip().upper()
    since = day - timedelta(days=PLANS_DAYS)
    labeller = labeller_name(get_settings())
    rows = session.execute(
        select(
            Announcement.day,
            Announcement.subject,
            Announcement.text,
            NewsLabelRow.sentiment,
            NewsLabelRow.reason,
        )
        .outerjoin(
            NewsLabelRow,
            (NewsLabelRow.announcement_id == Announcement.id)
            & (NewsLabelRow.labeller == labeller)
            & (NewsLabelRow.prompt_version == PROMPT_VERSION),
        )
        .where(Announcement.symbol == symbol, Announcement.day.between(since, day))
        .order_by(Announcement.day.desc(), Announcement.id.desc())
    )
    plans = []
    for found_day, subject, text, sentiment, reason in rows:
        group = plan_group(subject, text)
        if group is not None:
            plans.append(PlanItem(group, found_day, subject, text, sentiment, reason or ""))
    return PlansView(
        symbol, since, plans, ahead(session, day, day + timedelta(days=DATES_AHEAD_DAYS), [symbol])
    )


@dataclass(frozen=True)
class CalendarView:
    start: date
    end: date
    dates: list[DateAhead]
    mine: dict[str, bool]  # symbol -> held (True) or watched (False)
    names: dict[str, str]


def calendar_view(session: Session, day: date, days: int, scope: str) -> CalendarView:
    end = day + timedelta(days=days)
    allowed = scope_symbols(session, scope, day)
    found = ahead(session, day, end, allowed)
    return CalendarView(
        day,
        end,
        found,
        {s.symbol: s.held for s in my_stocks(session, day)},
        names(session, [d.symbol for d in found]),
    )


# --- The daily summary's "Your stocks" -------------------------------------------------------


def sessions_ahead_end(day: date, sessions: int, calendar: TradingCalendar | None = None) -> date:
    """The day of the `sessions`-th session after `day` (calendar days past the end of
    the holiday file)."""
    calendar = calendar or TradingCalendar.default()
    end = day
    try:
        for _ in range(sessions):
            end = calendar.next_trading_day(end)
    except UnknownCalendarYearError:
        end = day + timedelta(days=sessions + 2 * (sessions // 5 + 1))
    return end


def your_stocks(session: Session, day: date) -> list[str]:
    """The daily summary's lines about the stocks I hold and watch."""
    mine = my_stocks(session, day)
    if not mine:
        return []
    symbols = {s.symbol for s in mine}
    deals = [d for d in deals_between(session, day, day) if d.symbol in symbols]
    insider = [t for t in insider_between(session, day, day) if t.symbol in symbols]
    news = [i for i in labelled_news(session, day, day) if i.symbol in symbols]
    end = sessions_ahead_end(day, YOUR_DATES_SESSIONS)
    dates = ahead(session, day + timedelta(days=1), end, symbols)
    return your_stock_lines(mine, insider, deals, news, dates)

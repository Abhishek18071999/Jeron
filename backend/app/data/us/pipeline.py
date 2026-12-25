"""The US instance's data jobs (docs/plans/US1.md; decision 0021): listings and S&P 500
membership, Yahoo prices and corporate actions, index closes, and the daily quality
report. Run by `python -m app.cli lists|backfill|daily|quality` in the US instance.

Free data only (Abhishek's choice): Wikipedia for membership, Nasdaq Trader for
listings, Yahoo Finance for prices. Every network call goes through `get` (the
`Fetcher`'s), so tests pass a fake and never touch the network. Prices are stored raw
(decision 0003): `parse_chart` undoes Yahoo's split adjustment.
"""

import json
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.calendar.nse import TradingCalendar
from app.data.http import FetchError, NotPublishedError
from app.data.nse_lists import IndexClose
from app.data.provider import Bar, CorporateActionRecord
from app.data.store import record_source_file, save_index_closes
from app.data.us import quality
from app.data.us.listings import NASDAQ_LISTED, OTHER_LISTED, Listing, parse_listings
from app.data.us.sp500 import load_renames, parse_changes, parse_current, rebuild, yahoo_symbol
from app.data.yahoo import parse_chart
from app.enums import US_EXCHANGES, CorporateActionType, Exchange, QualityStatus
from app.models import (
    CorporateAction,
    DailyBar,
    DataQualityReport,
    IndexBar,
    IndexMembership,
    Instrument,
    SourceFile,
)

Get = Callable[[str, dict[str, str] | None], bytes]
Log = Callable[[str], None]

SOURCE = "yahoo"
LISTS_SOURCE = "us_lists"
INDEX_NAME = "S&P 500"
INDEX_TICKERS = {
    "S&P 500": "^GSPC",
    "S&P 500 TR": "^SP500TR",
    "VIX": "^VIX",
    # The 13-week T-bill rate (% a year): what idle cash earns in Gate T's SPY line.
    "T-bill 13w": "^IRX",
}
# Instruments that are not index members but are needed: SPY, with its dividends, is
# Gate T's benchmark (docs/plans/us-strategies-v1.md).
BENCHMARK_SYMBOLS = ("SPY",)
SINCE = date(2011, 1, 1)
LOOKBACK_DAYS = 10
LISTS_MAX_AGE_DAYS = 6
END_SLACK_DAYS = 10
ET = ZoneInfo("America/New_York")
# A day's bars are taken as final from this time (Yahoo's end-of-day data).
DAY_READY = time(18, 0)
WIKI = "https://en.wikipedia.org/w/index.php?title={title}&action=raw"
WIKI_CURRENT = WIKI.format(title="List_of_S%26P_500_companies")
WIKI_CHANGES = WIKI.format(title="Historical_components_of_the_S%26P_500")
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
_CHUNK = 2000

Spans = list[tuple[date | None, date | None]]


# --- Pure helpers -----------------------------------------------------------------------


def session_for(now: datetime, calendar: TradingCalendar) -> date:
    """The newest NYSE session whose data is ready at `now`: today after 18:00 ET on a
    trading day, otherwise the session before."""
    local = now.astimezone(ET)
    day = local.date()
    if calendar.is_trading_day(day) and local.time() >= DAY_READY:
        return day
    return calendar.previous_trading_day(day)


def data_covers(first: date, last: date, spans: Spans, start: date, until: date) -> str | None:
    """Why a ticker's data for [start, until] cannot be this member's (None if it can):
    it must begin by the membership's start (or `start`, if later) and run to the
    membership's end. A ticker a later company reused begins after the old membership."""
    for joined, left in spans:
        need_from = max(joined or SINCE, start)
        if first > need_from + timedelta(days=7):
            return f"data starts {first}, membership {need_from}"
        if left is not None and need_from < left <= until and (left - last).days > END_SLACK_DAYS:
            return f"data ends {last}, membership {left}"
    return None


def unchanged_run(closes: list[float]) -> int:
    """How many sessions in a row, ending with the last, have the last close."""
    n = 0
    for c in reversed(closes):
        if c != closes[-1]:
            break
        n += 1
    return n


# --- Instruments and membership --------------------------------------------------------


def us_instrument_ids(
    session: Session, symbols: Iterable[str], listings: dict[str, Listing] | None = None
) -> dict[str, int]:
    """Instrument ids by symbol across the US exchanges, creating missing ones (exchange
    from `listings`, else "US") and moving a stock whose listed exchange changed."""
    wanted = sorted(set(symbols))
    if not wanted:
        return {}
    listings = listings or {}
    found: dict[str, tuple[int, Exchange]] = {}
    for start in range(0, len(wanted), _CHUNK):
        rows = session.execute(
            select(Instrument.symbol, Instrument.id, Instrument.exchange).where(
                Instrument.exchange.in_(US_EXCHANGES),
                Instrument.symbol.in_(wanted[start : start + _CHUNK]),
            )
        )
        found.update({s: (i, e) for s, i, e in rows})
    for symbol in wanted:
        listing = listings.get(symbol)
        if symbol not in found:
            session.add(
                Instrument(
                    exchange=listing.exchange if listing else Exchange.US,
                    symbol=symbol,
                    series="EQ",
                    name=listing.name if listing else None,
                )
            )
        elif listing and found[symbol][1] != listing.exchange:
            session.execute(
                update(Instrument)
                .where(Instrument.id == found[symbol][0])
                .values(exchange=listing.exchange)
            )
    session.flush()
    pairs = session.execute(
        select(Instrument.symbol, Instrument.id).where(
            Instrument.exchange.in_(US_EXCHANGES), Instrument.symbol.in_(wanted)
        )
    )
    return {s: i for s, i in pairs}


def sync_membership(
    session: Session, spans: dict[str, Spans], ids: dict[str, int]
) -> dict[str, Any]:
    """Stores the rebuilt membership, append-only: a new interval adds a row, an open one
    gets its end date. A stored interval that disagrees is reported, never changed."""
    rows = {
        (m.instrument_id, m.start_date): m
        for m in session.scalars(
            select(IndexMembership).where(IndexMembership.index_name == INDEX_NAME)
        )
    }
    added = closed = 0
    conflicts = []
    for symbol, intervals in sorted(spans.items()):
        for start, end in intervals:
            key = (ids[symbol], start or SINCE)
            row = rows.get(key)
            if row is None:
                session.add(
                    IndexMembership(
                        index_name=INDEX_NAME,
                        instrument_id=ids[symbol],
                        start_date=start or SINCE,
                        end_date=end,
                    )
                )
                added += 1
            elif row.end_date is None and end is not None:
                row.end_date = end
                closed += 1
            elif row.end_date != end:
                conflicts.append(f"{symbol} from {key[1]}: stored end {row.end_date}, now {end}")
    session.flush()
    return {"added": added, "closed": closed, "conflicts": conflicts}


def member_spans(session: Session) -> dict[str, Spans]:
    """Every stored S&P 500 interval by symbol (start None for the 2011 start)."""
    out: dict[str, Spans] = defaultdict(list)
    rows = session.execute(
        select(Instrument.symbol, IndexMembership.start_date, IndexMembership.end_date)
        .join(Instrument, Instrument.id == IndexMembership.instrument_id)
        .where(IndexMembership.index_name == INDEX_NAME)
    )
    for symbol, start, end in rows:
        out[symbol].append((None if start == SINCE else start, end))
    return dict(out)


def members_on(session: Session, day: date) -> set[str]:
    rows = session.scalars(
        select(Instrument.symbol)
        .join(IndexMembership, IndexMembership.instrument_id == Instrument.id)
        .where(
            IndexMembership.index_name == INDEX_NAME,
            IndexMembership.start_date <= day,
            (IndexMembership.end_date.is_(None)) | (IndexMembership.end_date > day),
        )
    )
    return set(rows)


def refresh_lists(session: Session, get: Get, today: date, log: Log) -> dict[str, Any]:
    listings = parse_listings(get(NASDAQ_LISTED, None).decode(), get(OTHER_LISTED, None).decode())
    current = parse_current(get(WIKI_CURRENT, None).decode())
    changes, unread = parse_changes(get(WIKI_CHANGES, None).decode())
    membership = rebuild({c.symbol for c in current}, changes, SINCE, load_renames())
    ids = us_instrument_ids(session, set(membership.intervals) | set(BENCHMARK_SYMBOLS), listings)
    for c in current:
        session.execute(
            update(Instrument)
            .where(Instrument.id == ids[c.symbol])
            .values(name=c.name, sector=c.sector or None)
        )
    counts = sync_membership(session, membership.intervals, ids)
    details = {
        "listings": len(listings),
        "current_members": len(current),
        "tickers_since_2011": len(membership.intervals),
        "unread_change_rows": unread,
        "rebuild_checks": membership.checks,
        **counts,
    }
    record_source_file(session, LISTS_SOURCE, today, "ok", rows=len(current), details=details)
    session.commit()
    log(
        f"S&P 500: {len(current)} members today, {len(membership.intervals)} since 2011; "
        f"{counts['added']} intervals added, {counts['closed']} closed"
    )
    for line in membership.checks + counts["conflicts"]:
        log(f"  ! {line}")
    return details


def lists_age(session: Session, today: date) -> int | None:
    last = session.scalar(
        select(SourceFile.trade_date)
        .where(SourceFile.source == LISTS_SOURCE)
        .order_by(SourceFile.trade_date.desc())
        .limit(1)
    )
    return None if last is None else (today - last).days


# --- Prices, actions, indices ----------------------------------------------------------


def chart(get: Get, ticker: str, start: date, end: date) -> dict[str, Any] | None:
    """Yahoo's chart for [start, end]; None when Yahoo has nothing for it."""
    period1 = int(datetime.combine(start, time(0), tzinfo=UTC).timestamp())
    period2 = int(datetime.combine(end + timedelta(days=1), time(0), tzinfo=UTC).timestamp())
    try:
        raw = get(
            CHART.format(ticker=ticker),
            {
                "period1": str(period1),
                "period2": str(period2),
                "interval": "1d",
                "events": "div,split",
            },
        )
    except (NotPublishedError, FetchError):
        return None
    payload: dict[str, Any] = json.loads(raw)
    result = (payload.get("chart") or {}).get("result") or []
    return payload if result and result[0].get("timestamp") else None


def save_bars(session: Session, ids: dict[str, int], bars: Iterable[Bar]) -> int:
    rows = [
        {
            "instrument_id": ids[b.symbol],
            "trade_date": b.trade_date,
            "source": SOURCE,
            "series": None,
            "open": b.open,
            "high": b.high,
            "low": b.low,
            "close": b.close,
            "prev_close": None,
            "volume": b.volume,
            "turnover": b.close * b.volume,
        }
        for b in bars
    ]
    for start in range(0, len(rows), _CHUNK):
        stmt = pg_insert(DailyBar).values(rows[start : start + _CHUNK])
        columns = ("open", "high", "low", "close", "volume", "turnover")
        stmt = stmt.on_conflict_do_update(
            index_elements=["instrument_id", "trade_date", "source"],
            set_={c: stmt.excluded[c] for c in columns},
        )
        session.execute(stmt)
    return len(rows)


def save_actions(
    session: Session, ids: dict[str, int], actions: Iterable[CorporateActionRecord]
) -> int:
    rows = [
        {
            "instrument_id": ids[a.symbol],
            "ex_date": a.ex_date,
            "action_type": a.action_type,
            "ratio_new": a.ratio_new,
            "ratio_old": a.ratio_old,
            "amount": a.amount,
            "source": SOURCE,
            "raw_text": (a.raw_text or "")[:500],
        }
        for a in actions
    ]
    if rows:
        session.execute(
            pg_insert(CorporateAction)
            .values(rows)
            .on_conflict_do_nothing(constraint="uq_corporate_actions_identity")
        )
    return len(rows)


def load_history(
    session: Session,
    get: Get,
    symbols: dict[str, Spans],
    start: date,
    end: date,
    log: Log,
    *,
    check_cover: bool,
) -> dict[str, Any]:
    ids = us_instrument_ids(session, symbols)
    stored, missing, skipped = 0, [], {}
    for n, (symbol, spans) in enumerate(sorted(symbols.items()), 1):
        payload = chart(get, yahoo_symbol(symbol), start, end)
        if payload is None:
            missing.append(symbol)
            continue
        history = parse_chart(symbol, payload)
        bars = [b for b in history.bars if start <= b.trade_date <= end]
        if not bars:
            missing.append(symbol)
            continue
        if check_cover:
            why = data_covers(bars[0].trade_date, bars[-1].trade_date, spans, start, end)
            if why:
                skipped[symbol] = why
                continue
        stored += save_bars(session, ids, bars)
        save_actions(session, ids, history.actions)
        if n % 25 == 0:
            session.commit()
            log(f"  {n}/{len(symbols)} tickers")
    for name, ticker in INDEX_TICKERS.items():
        payload = chart(get, ticker, start, end)
        if payload is None:
            missing.append(ticker)
            continue
        closes = [
            IndexClose(name, b.trade_date, b.open, b.high, b.low, b.close)
            for b in parse_chart(ticker, payload).bars
            if start <= b.trade_date <= end
        ]
        save_index_closes(session, closes)
    session.commit()
    return {"bars": stored, "missing": missing, "skipped": skipped}


def backfill(
    session: Session, get: Get, start: date, end: date, today: date, log: Log
) -> dict[str, Any]:
    """Prices, actions and index closes for every member since 2011."""
    if lists_age(session, today) is None:
        refresh_lists(session, get, today, log)
    spans = member_spans(session) | {s: [] for s in BENCHMARK_SYMBOLS}
    log(f"Backfill {start} to {end}: {len(spans)} tickers and {len(INDEX_TICKERS)} indices")
    out = load_history(session, get, spans, start, end, log, check_cover=True)
    log(
        f"{out['bars']} bars; no data for {len(out['missing'])}; "
        f"{len(out['skipped'])} skipped (ticker reused or data too short)"
    )
    return out


# --- The quality report and the daily run ----------------------------------------------


def build_quality(session: Session, day: date) -> tuple[QualityStatus, dict[str, Any]]:
    members = members_on(session, day)
    ids = us_instrument_ids(session, members)
    by_id = {i: s for s, i in ids.items()}
    history: dict[str, list[tuple[date, float, int]]] = defaultdict(list)
    rows = session.execute(
        select(DailyBar.instrument_id, DailyBar.trade_date, DailyBar.close, DailyBar.volume)
        .where(
            DailyBar.source == SOURCE,
            DailyBar.instrument_id.in_(list(by_id)),
            DailyBar.trade_date.between(day - timedelta(days=15), day),
        )
        .order_by(DailyBar.trade_date)
    )
    for iid, d, close, volume in rows:
        history[by_id[iid]].append((d, float(close), int(volume)))
    split_ids = set(
        session.scalars(
            select(CorporateAction.instrument_id).where(
                CorporateAction.source == SOURCE,
                CorporateAction.ex_date == day,
                CorporateAction.action_type == CorporateActionType.SPLIT,
            )
        )
    )
    bars = {}
    for symbol, h in history.items():
        if h[-1][0] != day:
            continue
        closes = [c for _, c, _ in h]
        bars[symbol] = quality.DayBar(
            close=closes[-1],
            volume=h[-1][2],
            prev_close=closes[-2] if len(closes) > 1 else None,
            split=ids[symbol] in split_ids,
            unchanged_sessions=unchanged_run(closes),
        )
    indices: dict[str, float | None] = {}
    for name in quality.REQUIRED_INDICES:
        index_close = session.scalar(
            select(IndexBar.close).where(IndexBar.index_name == name, IndexBar.trade_date == day)
        )
        indices[name] = None if index_close is None else float(index_close)
    status, details = quality.report(day, members, bars, indices)
    stmt = pg_insert(DataQualityReport).values(trade_date=day, status=status, details=details)
    stmt = stmt.on_conflict_do_update(
        index_elements=["trade_date"],
        set_={"status": stmt.excluded.status, "details": stmt.excluded.details},
    )
    session.execute(stmt)
    session.commit()
    return status, details


def daily(session: Session, get: Get, day: date, today: date, log: Log) -> QualityStatus:
    """Lists when stale, the last 10 days' bars for the day's members and the indices,
    then the day's quality report."""
    age = lists_age(session, today)
    if age is None or age > LISTS_MAX_AGE_DAYS:
        refresh_lists(session, get, today, log)
    members = members_on(session, day)
    spans: dict[str, Spans] = {s: [] for s in members | set(BENCHMARK_SYMBOLS)}
    out = load_history(
        session, get, spans, day - timedelta(days=LOOKBACK_DAYS), day, log, check_cover=False
    )
    record_source_file(
        session,
        SOURCE,
        day,
        "ok" if not out["missing"] else "partial",
        rows=out["bars"],
        details={"missing": out["missing"][:50]},
    )
    session.commit()
    status, details = build_quality(session, day)
    log(f"US data for {day}: {status.value.upper()} ({details['with_bar']}/{details['members']})")
    for line in details["problems"] + details["warnings"]:
        log(f"  - {line}")
    return status

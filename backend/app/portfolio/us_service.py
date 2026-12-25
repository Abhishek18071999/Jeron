"""The US instance's real portfolio from its journal (US7, docs/plans/US7.md; decision
0021). Fills (typed, or imported from Interactive Brokers) are restated through the
stored Yahoo splits to today's share basis, valued at the newest US close, and given
the Indian-resident tax view (`us_tax`). A position whose last close is below its stop
is flagged "sell at the next open", the engine's stop rule. Reads the US database only.
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.adjust import build_adjustments
from app.data.provider import Bar, CorporateActionRecord
from app.data.us.pipeline import SOURCE, us_instrument_ids
from app.enums import CorporateActionType
from app.journal.basis import restate_fills, share_changes
from app.journal.calc import Fill, position
from app.models import CorporateAction, DailyBar, JournalEntry, JournalFill
from app.portfolio.calc import open_lots
from app.portfolio.us_tax import UsLot, account_notes, lot_notes, lot_taxes

SPLITS = (CorporateActionType.SPLIT, CorporateActionType.BONUS)


def _changes(session: Session, symbol: str, instrument_id: int) -> list[Any]:
    actions = [
        CorporateActionRecord(
            symbol, a.ex_date, a.action_type, a.ratio_new, a.ratio_old, a.amount, a.raw_text
        )
        for a in session.scalars(
            select(CorporateAction).where(
                CorporateAction.instrument_id == instrument_id,
                CorporateAction.source == SOURCE,
                CorporateAction.action_type.in_(SPLITS),
            )
        )
    ]
    if not actions:
        return []
    start = min(a.ex_date for a in actions) - timedelta(days=10)
    bars = [
        Bar(symbol, b.trade_date, b.open, b.high, b.low, b.close, int(b.volume))
        for b in session.scalars(
            select(DailyBar)
            .where(
                DailyBar.instrument_id == instrument_id,
                DailyBar.source == SOURCE,
                DailyBar.trade_date >= start,
            )
            .order_by(DailyBar.trade_date)
        )
    ]
    return share_changes(build_adjustments(bars, actions))


def _last_close(session: Session, instrument_id: int, as_of: date) -> tuple[date, float] | None:
    row = session.execute(
        select(DailyBar.trade_date, DailyBar.close)
        .where(
            DailyBar.instrument_id == instrument_id,
            DailyBar.source == SOURCE,
            DailyBar.trade_date <= as_of,
        )
        .order_by(DailyBar.trade_date.desc())
        .limit(1)
    ).first()
    return None if row is None else (row[0], float(row[1]))


def us_portfolio(session: Session, as_of: date | None = None) -> dict[str, Any]:
    as_of = as_of or session.scalar(
        select(func.max(DailyBar.trade_date)).where(DailyBar.source == SOURCE)
    )
    if as_of is None:
        as_of = date.today()
    fills_by_entry: dict[int, list[JournalFill]] = defaultdict(list)
    for f in session.scalars(select(JournalFill).order_by(JournalFill.trade_date, JournalFill.id)):
        fills_by_entry[f.entry_id].append(f)
    entries = session.scalars(
        select(JournalEntry).where(JournalEntry.id.in_(list(fills_by_entry)))
    ).all()
    ids = us_instrument_ids(session, {e.ticker for e in entries})
    positions: list[dict[str, Any]] = []
    lots: list[UsLot] = []
    closes: dict[str, float | None] = {}
    buys: list[tuple[date, float]] = []
    for e in entries:
        raw = [
            Fill(f.trade_date, f.side, f.shares, f.price, f.charges) for f in fills_by_entry[e.id]
        ]
        buys += [(f.trade_date, float(f.price) * f.shares) for f in raw if f.side == "buy"]
        instrument = ids.get(e.ticker)
        fills = (
            restate_fills(raw, _changes(session, e.ticker, instrument), as_of)
            if instrument
            else raw
        )
        last = _last_close(session, instrument, as_of) if instrument else None
        close = None if last is None else last[1]
        pos = position(fills, e.stop, None if close is None else _dec(close))
        if pos.held <= 0:
            continue
        closes[e.ticker] = close
        own_lots = open_lots(fills)
        lots += [UsLot(e.ticker, lot.buy_date, lot.shares, float(lot.price)) for lot in own_lots]
        stop = None if e.stop is None else float(e.stop)
        positions.append(
            {
                "entry_id": e.id,
                "symbol": e.ticker,
                "shares": pos.held,
                "avg_entry": None if pos.avg_entry is None else float(pos.avg_entry),
                "last_close": close,
                "last_close_date": None if last is None else str(last[0]),
                "value": None if close is None else round(close * pos.held, 2),
                "pnl": None
                if pos.open_pnl is None
                else round(float(pos.realised_pnl + pos.open_pnl), 2),
                "stop": stop,
                "action": "sell at the next open (closed below the stop)"
                if stop is not None and close is not None and close < stop
                else "hold",
                "first_buy": str(pos.first_date) if pos.first_date else None,
            }
        )
    value = sum(float(p["value"] or 0.0) for p in positions)
    taxes = lot_taxes(lots, {k: v for k, v in closes.items() if v is not None}, as_of)
    return {
        "as_of": str(as_of),
        "positions": positions,
        "value": round(value, 2),
        "lots": [
            {
                "symbol": t.symbol,
                "bought": str(t.bought),
                "shares": t.shares,
                "gain": t.gain,
                "long_term_on": str(t.long_term_on),
                "days_left": t.days_left,
                "tax_now": t.tax_now,
                "tax_after": t.tax_after,
            }
            for t in taxes
        ],
        "notes": lot_notes(taxes) + account_notes(buys, value, as_of),
        # Lots within 60 days of their long-term date, for the daily summary.
        "tax_soon": lot_notes(taxes),
    }


def _dec(value: float) -> Decimal:
    return Decimal(f"{value:.4f}")

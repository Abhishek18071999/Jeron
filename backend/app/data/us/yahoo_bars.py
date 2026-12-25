"""Yahoo Finance's chart answer as the backtester's `StockData` (pure).

Yahoo's open, high, low, close and volume are split-adjusted, and so are its dividend
amounts (checked on Apple's 4-for-1 split of 31 August 2020: the 2019 dividend of $0.77
shows as $0.1925). The raw price is the adjusted one times the splits that came later,
so `factor` (raw = adjusted / factor) is 1 / that product. Dividends are stored raw, net
of the US tax withheld from an Indian resident (25%), because they are what lands in the
account. Turnover is the dollar value traded (adjusted close x adjusted volume).
"""

from datetime import UTC, date, datetime
from typing import Any

import numpy as np

from app.backtest.market import StockData


def _day(ts: int, offset: int) -> date:
    return datetime.fromtimestamp(ts + offset, tz=UTC).date()


def chart_dates(payload: dict[str, Any]) -> list[date]:
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return []
    offset = int(result[0].get("meta", {}).get("gmtoffset", 0))
    return [_day(ts, offset) for ts in result[0].get("timestamp") or []]


def stock_data(
    symbol: str,
    payload: dict[str, Any],
    *,
    end: date | None = None,
    withholding_pct: float = 25.0,
    sector: str | None = None,
) -> StockData | None:
    """None when Yahoo has no bars. Days after `end` are dropped."""
    result = (payload.get("chart") or {}).get("result") or []
    if not result or not result[0].get("timestamp"):
        return None
    r = result[0]
    offset = int(r.get("meta", {}).get("gmtoffset", 0))
    quote = (r.get("indicators", {}).get("quote") or [{}])[0]
    events = r.get("events") or {}
    splits = sorted(
        (_day(int(s["date"]), offset), float(s["numerator"]) / float(s["denominator"]))
        for s in (events.get("splits") or {}).values()
        if float(s.get("denominator") or 0) > 0 and float(s.get("numerator") or 0) > 0
    )

    def later_splits(day: date) -> float:
        product = 1.0
        for split_day, ratio in splits:
            if split_day > day:
                product *= ratio
        return product

    days: list[date] = []
    rows: list[tuple[float, ...]] = []
    for i, ts in enumerate(r["timestamp"]):
        day = _day(int(ts), offset)
        if end is not None and day > end:
            continue
        values = [quote.get(k, [None] * (i + 1))[i] for k in ("open", "high", "low", "close")]
        volume = (quote.get("volume") or [None] * (i + 1))[i]
        if any(v is None or v <= 0 for v in values) or volume is None:
            continue
        if days and day == days[-1]:
            continue
        days.append(day)
        rows.append((*values, float(volume)))
    if not days:
        return None
    a = np.array(rows, dtype=float)
    factor = np.array([1.0 / later_splits(d) for d in days])
    dividends: dict[date, float] = {}
    keep = 1 - withholding_pct / 100
    for d in (events.get("dividends") or {}).values():
        day = _day(int(d["date"]), offset)
        if day < days[0] or day > days[-1]:
            continue
        raw = float(d["amount"]) * later_splits(day)
        dividends[day] = dividends.get(day, 0.0) + raw * keep
    return StockData(
        symbol=symbol,
        dates=days,
        open=a[:, 0],
        high=a[:, 1],
        low=a[:, 2],
        close=a[:, 3],
        volume=a[:, 4],
        factor=factor,
        turnover=a[:, 3] * a[:, 4],
        eq_series=np.ones(len(days)),
        dividends=dividends,
        sector=sector,
    )


def index_closes(payload: dict[str, Any], end: date | None = None) -> dict[date, float]:
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return {}
    r = result[0]
    offset = int(r.get("meta", {}).get("gmtoffset", 0))
    closes = (r.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    out = {}
    for ts, c in zip(r.get("timestamp") or [], closes, strict=False):
        day = _day(int(ts), offset)
        if c is not None and (end is None or day <= end):
            out[day] = float(c)
    return out

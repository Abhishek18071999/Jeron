"""The free-data US study market (docs/plans/us-strategies-v1.md, amendment 1), built
from the files `docs/backtests/us-stocks-v1/scripts/fetch.py` cached. It reads local
files only (no network, no database) and is research only: the data is
survivorship-biased.

- Universe: S&P 500 members by day from Wikipedia's tables, from 2011, with US2's price
  ($5), dollar-volume ($20M) and history (200 sessions) rules.
- Stocks: Yahoo bars from 2010 to 2025-11-28 (the holdout is never read). A removed
  member's ticker is used only if its data covers the membership (a reused ticker
  starts later).
- Benchmark: the S&P 500 total return index (^SP500TR) as the market's index; ^GSPC
  and VIX for the risk-off flag; SPY and the T-bill rate (^IRX) as `us_rotation.Prices`.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np

from app.backtest.market import Market, MarketInputs, StockData, build_market
from app.backtest.us_rotation import Prices
from app.data.us.sp500 import (
    Membership,
    load_renames,
    parse_changes,
    parse_current,
    rebuild,
    yahoo_symbol,
)
from app.data.us.yahoo_bars import index_closes, stock_data
from app.scan.universe import UniverseRules

FIRST_DAY = date(2010, 1, 1)
LAST_DAY = date(2025, 11, 28)
SINCE = date(2011, 1, 1)
# A removed member's data must reach this close to the end of its membership.
END_SLACK_DAYS = 10
US_UNIVERSE = UniverseRules(
    min_price=Decimal("5"),
    min_median_turnover=Decimal("20000000"),
    turnover_sessions=20,
    min_history=200,
)

Spans = list[tuple[date | None, date | None]]


@dataclass
class FreeData:
    market: Market
    spy: Prices
    cash_rate: np.ndarray  # ^IRX on the market's days, % a year, carried forward
    membership: Membership
    spans: dict[str, Spans]
    excluded: dict[str, str]
    member_days_with_data: float
    unread_change_rows: int
    digest: str


def covers(stock: StockData, spans: Spans) -> str | None:
    """Why the data cannot be this member's (None if it can): it must start by the
    membership's start and run to its end (a reused ticker starts later)."""
    first, last = stock.dates[0], stock.dates[-1]
    for start, end in spans:
        need_from = max(start or SINCE, FIRST_DAY)
        if first > need_from + timedelta(days=7):
            return f"data starts {first}, membership {need_from}"
        if end is not None and end <= LAST_DAY and (end - last).days > END_SLACK_DAYS:
            return f"data ends {last}, membership {end}"
    return None


def _carried(values: dict[date, float], days: list[date]) -> np.ndarray:
    out, last = [], float("nan")
    for d in days:
        last = values.get(d, last)
        out.append(last)
    return np.array(out)


def load_free_data(root: Path) -> FreeData:
    stocks_dir = root / "stocks"

    def load(name: str) -> dict[str, Any] | None:
        path = stocks_dir / f"{name.replace('^', '_')}.json"
        return json.loads(path.read_bytes()) if path.exists() else None

    current = parse_current((root / "sp500_wiki.txt").read_text())
    changes, unread = parse_changes((root / "sp500_hist_wiki.txt").read_text())
    membership = rebuild({c.symbol for c in current}, changes, SINCE, load_renames())
    spans = {yahoo_symbol(t): v for t, v in membership.intervals.items()}

    gspc = index_closes(load("^GSPC") or {}, end=LAST_DAY)
    days = sorted(d for d in gspc if d >= FIRST_DAY)
    day_set = set(days)
    tr = index_closes(load("^SP500TR") or {}, end=LAST_DAY)
    vix = index_closes(load("^VIX") or {}, end=LAST_DAY)

    digest = hashlib.sha256()
    stocks: list[StockData] = []
    excluded: dict[str, str] = {}
    for symbol in sorted(spans):
        payload = load(symbol)
        if payload is None:
            excluded[symbol] = "Yahoo has no data"
            continue
        digest.update(symbol.encode() + json.dumps(payload, sort_keys=True).encode())
        s = stock_data(symbol, payload, end=LAST_DAY)
        if s is None:
            excluded[symbol] = "no bars"
            continue
        keep = [i for i, d in enumerate(s.dates) if d in day_set]
        if not keep:
            excluded[symbol] = "no bars in the window"
            continue
        s = StockData(
            s.symbol,
            [s.dates[i] for i in keep],
            s.open[keep],
            s.high[keep],
            s.low[keep],
            s.close[keep],
            s.volume[keep],
            s.factor[keep],
            s.turnover[keep],
            s.eq_series[keep],
            {d: v for d, v in s.dividends.items() if d in day_set},
        )
        why = covers(s, spans[symbol])
        if why:
            excluded[symbol] = why
            continue
        stocks.append(s)
    for name in ("^GSPC", "^SP500TR", "^VIX", "SPY"):
        digest.update(json.dumps(load(name), sort_keys=True).encode())

    member_days = covered = 0
    have = {s.symbol for s in stocks}
    for d in days:
        if d < SINCE:
            continue
        for symbol, sp in spans.items():
            if any((a is None or a <= d) and (b is None or d < b) for a, b in sp):
                member_days += 1
                covered += symbol in have

    market = build_market(MarketInputs(days, stocks, tr, gspc, vix, membership=spans), US_UNIVERSE)

    spy_stock = stock_data("SPY", load("SPY") or {}, end=LAST_DAY, withholding_pct=0.0)
    if spy_stock is None:
        raise ValueError("no SPY data")
    irx = index_closes(json.loads((root / "_IRX.json").read_bytes()), end=LAST_DAY)
    spy_days = [d for d in spy_stock.dates if d in day_set]
    idx = [spy_stock.dates.index(d) for d in spy_days]
    spy = Prices(
        spy_days,
        ["SPY"],
        np.array([spy_stock.open[idx]]),
        np.array([spy_stock.close[idx]]),
        np.array([[spy_stock.dividends.get(d, 0.0) for d in spy_days]]),
        _carried(irx, spy_days),
    )
    return FreeData(
        market=market,
        spy=spy,
        cash_rate=_carried(irx, days),
        membership=membership,
        spans=spans,
        excluded=excluded,
        member_days_with_data=covered / member_days if member_days else 0.0,
        unread_change_rows=unread,
        digest=digest.hexdigest(),
    )


def window(prices: Prices, first: date, last: date) -> Prices:
    """`prices` from the last session before `first` (the close the first orders are
    decided at) to `last`."""
    i0 = max(0, next(i for i, d in enumerate(prices.days) if d >= first) - 1)
    i1 = max(i for i, d in enumerate(prices.days) if d <= last)
    return Prices(
        prices.days[i0 : i1 + 1],
        prices.symbols,
        prices.open[:, i0 : i1 + 1],
        prices.close[:, i0 : i1 + 1],
        prices.dividend[:, i0 : i1 + 1],
        prices.cash_rate[i0 : i1 + 1],
    )

"""The first US study: sector-trend-us-v1 against SPY, after US costs and Indian tax
(docs/plans/us-strategies-v1.md). Research only, never saved as a run.

Downloads daily prices from Yahoo Finance up to 2025-11-28 only: the 12 months from
December 2025 are the holdout, kept for the engine run (US3), and are never fetched
here. The raw answers are kept in backend/data/us-study/ (not committed) and their
SHA-256 is printed, so a re-run can show it used the same data.

    cd backend && uv run python ../docs/backtests/us-sector-trend-v1/scripts/run_study.py
"""

import hashlib
import json
import sys
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from app.backtest.us_rotation import (
    Prices,
    StudySettings,
    hold_rule,
    period_return,
    sector_trend_rule,
    simulate,
    stats,
)
from app.data.http import Fetcher

SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY", "XLRE", "XLC"]
ORIGINAL_NINE = SECTORS[:9]
FIRST = datetime(1998, 12, 1, tzinfo=UTC)
# Exclusive end: nothing on or after 2025-11-29 (UTC) is requested.
HOLDOUT_FROM = datetime(2025, 11, 29, tzinfo=UTC)
LAST_STUDY_DAY = date(2025, 11, 28)
CACHE = Path(__file__).resolve().parents[4] / "backend" / "data" / "us-study"
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
PERIODS = [
    ("2000-2002 dot-com fall", date(2000, 1, 1), date(2002, 12, 31)),
    ("2003-2007 recovery", date(2003, 1, 1), date(2007, 12, 31)),
    ("2008-2009 crisis", date(2008, 1, 1), date(2009, 12, 31)),
    ("2010-2019 bull market", date(2010, 1, 1), date(2019, 12, 31)),
    ("2020-2025 (to Nov)", date(2020, 1, 1), LAST_STUDY_DAY),
    ("2022 bear year", date(2022, 1, 1), date(2022, 12, 31)),
]


def fetch(fetcher: Fetcher, ticker: str) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{ticker.replace('^', '_')}.json"
    if not path.exists():
        raw = fetcher.get(
            URL.format(ticker=ticker),
            params={
                "period1": str(int(FIRST.timestamp())),
                "period2": str(int(HOLDOUT_FROM.timestamp())),
                "interval": "1d",
                "events": "div,split",
            },
        )
        path.write_bytes(raw)
    return json.loads(path.read_bytes())


def series(payload: dict) -> tuple[dict, dict, dict, list]:
    result = payload["chart"]["result"][0]
    offset = int(result["meta"].get("gmtoffset", 0))
    quote = result["indicators"]["quote"][0]
    opens, closes = {}, {}
    for ts, o, c in zip(result["timestamp"], quote["open"], quote["close"], strict=True):
        day = datetime.fromtimestamp(ts + offset, tz=UTC).date()
        if day > LAST_STUDY_DAY:
            raise SystemExit(f"{day}: data past the study's end; the holdout must not be read")
        if c is not None:
            closes[day] = float(c)
            opens[day] = float(o) if o is not None else float(c)
    events = result.get("events") or {}
    dividends = {}
    for d in (events.get("dividends") or {}).values():
        day = datetime.fromtimestamp(d["date"] + offset, tz=UTC).date()
        dividends[day] = dividends.get(day, 0.0) + float(d["amount"])
    splits = [
        (datetime.fromtimestamp(s["date"] + offset, tz=UTC).date(), s["splitRatio"])
        for s in (events.get("splits") or {}).values()
    ]
    return opens, closes, dividends, splits


def main() -> int:
    fetcher = Fetcher(min_interval=1.5)
    payloads = {t: fetch(fetcher, t) for t in ["SPY", *SECTORS, "^IRX"]}
    digest = hashlib.sha256()
    for t in sorted(payloads):
        digest.update(json.dumps(payloads[t], sort_keys=True).encode())
    spy_open, spy_close, _, _ = series(payloads["SPY"])
    days = sorted(spy_close)
    symbols = ["SPY", *SECTORS]
    n = len(days)
    open_ = np.full((len(symbols), n), np.nan)
    close = np.full((len(symbols), n), np.nan)
    div = np.zeros((len(symbols), n))
    index = {d: t for t, d in enumerate(days)}
    notes = []
    for s, sym in enumerate(symbols):
        o, c, dv, splits = series(payloads[sym])
        for d, v in c.items():
            if d in index:
                close[s, index[d]] = v
                open_[s, index[d]] = o[d]
        for d, v in dv.items():
            if d in index:
                div[s, index[d]] = v
        first = min(c)
        notes.append(
            f"{sym}: from {first}, {len(c)} sessions, {len(dv)} dividends, splits {splits}"
        )
    _, irx, _, _ = series(payloads["^IRX"])
    rate = np.array([np.nan] * n)
    last = np.nan
    for t, d in enumerate(days):
        last = irx.get(d, last)
        rate[t] = last
    prices = Prices(days, symbols, open_, close, div, rate)

    # The first rebalance with 252 sessions of history for all nine original funds.
    first_day = max(
        days.index(min(d for d in days if not np.isnan(close[symbols.index(s), index[d]])))
        for s in ORIGINAL_NINE
    )
    month_starts = [t for t in range(1, n) if days[t].month != days[t - 1].month]
    start = next(t for t in month_starts if t >= first_day + 252)

    runs = {
        "sector-trend-us-v1": (sector_trend_rule(SECTORS)(prices), True, 0.05),
        "SPY, bought and held": (hold_rule({"SPY": 1.0})(prices), False, 0.0),
        "Nine sector funds, equal, held": (
            hold_rule({s: 1 / 9 for s in ORIGINAL_NINE})(prices),
            False,
            0.0,
        ),
    }
    out: dict = {
        "data_sha256": digest.hexdigest(),
        "first_rebalance": str(days[start]),
        "last_day": str(days[-1]),
        "notes": notes,
        "runs": {},
    }
    for capital in (10_000.0, 100_000.0):
        for name, (rule, sells, band) in runs.items():
            base = dict(capital=capital, allow_sells=sells, band=band)
            pre = simulate(prices, rule, start, StudySettings(pay_indian_tax=False, **base))
            post = simulate(prices, rule, start, StudySettings(pay_indian_tax=True, **base))
            st = stats(pre, rate[start:], capital)
            after = stats(post, rate[start:], capital)
            out["runs"][f"{name} | ${capital:,.0f}"] = {
                "pre_tax": asdict(st),
                "after_tax_wealth": post.after_tax_wealth,
                "after_tax_cagr": after.after_tax_cagr,
                "indian_tax_paid": post.tax_paid + post.final_tax,
                "us_tax_withheld": pre.withheld,
                "costs": pre.costs,
                "periods": {p: period_return(pre, a, b) for p, a, b in PERIODS},
            }
    json.dump(out, sys.stdout, indent=2, default=str)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Downloads the free data for the US stock study (docs/plans/us-strategies-v1.md,
amendment 1): Wikipedia's S&P 500 pages and Yahoo Finance daily bars for every ticker
that was a member from 2011, plus ^GSPC, ^SP500TR, ^VIX and SPY. Nothing after
2025-11-28 is requested (the holdout). Answers are cached in backend/data/us-study/;
a ticker Yahoo no longer has is recorded as missing.

    cd backend && PYTHONPATH=. uv run python ../docs/backtests/us-stocks-v1/scripts/fetch.py
"""

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from app.data.http import Fetcher, FetchError, NotPublishedError
from app.data.us.sp500 import load_renames, parse_changes, parse_current, rebuild, yahoo_symbol

ROOT = Path(__file__).resolve().parents[4] / "backend" / "data" / "us-study"
STOCKS = ROOT / "stocks"
WIKI = "https://en.wikipedia.org/w/index.php?title={title}&action=raw"
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
FIRST = datetime(2009, 12, 1, tzinfo=UTC)
END = datetime(2025, 11, 29, tzinfo=UTC)  # exclusive: the holdout is never requested
SINCE = date(2011, 1, 1)
INDICES = ["^GSPC", "^SP500TR", "^VIX", "SPY"]


def wiki(fetcher: Fetcher, title: str, name: str) -> str:
    path = ROOT / name
    if not path.exists():
        path.write_bytes(fetcher.get(WIKI.format(title=title)))
    return path.read_text()


def chart(fetcher: Fetcher, ticker: str) -> str:
    STOCKS.mkdir(parents=True, exist_ok=True)
    path = STOCKS / f"{ticker.replace('^', '_')}.json"
    missing = path.with_suffix(".missing")
    if path.exists() or missing.exists():
        return "cached"
    try:
        raw = fetcher.get(
            CHART.format(ticker=ticker),
            params={
                "period1": str(int(FIRST.timestamp())),
                "period2": str(int(END.timestamp())),
                "interval": "1d",
                "events": "div,split",
            },
        )
    except NotPublishedError:
        missing.write_text("404")
        return "missing"
    except FetchError as e:
        missing.write_text(str(e))
        return "failed"
    payload = json.loads(raw)
    if not ((payload.get("chart") or {}).get("result") or [{}])[0].get("timestamp"):
        missing.write_text("no bars")
        return "missing"
    path.write_bytes(raw)
    return "ok"


def main() -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher(min_interval=1.0, max_attempts=4)
    current = parse_current(wiki(fetcher, "List_of_S%26P_500_companies", "sp500_wiki.txt"))
    changes, _ = parse_changes(
        wiki(fetcher, "Historical_components_of_the_S%26P_500", "sp500_hist_wiki.txt")
    )
    m = rebuild({c.symbol for c in current}, changes, SINCE, load_renames())
    tickers = INDICES + sorted(yahoo_symbol(t) for t in m.intervals)
    counts: dict[str, int] = {}
    for i, t in enumerate(tickers, 1):
        outcome = chart(fetcher, t)
        counts[outcome] = counts.get(outcome, 0) + 1
        if i % 50 == 0 or i == len(tickers):
            print(f"{i}/{len(tickers)} {counts}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

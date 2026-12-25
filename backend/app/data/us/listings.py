"""Nasdaq Trader's symbol directory: every US-listed symbol's exchange and name (pure).

Two pipe-separated files, official and free:
- `nasdaqlisted.txt`: Symbol|Security Name|Market Category|Test Issue|...|ETF|...
  (all on Nasdaq);
- `otherlisted.txt`: ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot
  Size|Test Issue|NASDAQ Symbol, where Exchange is A (NYSE American), N (NYSE),
  P (NYSE Arca), Z (Cboe BZX) or V (IEX).
Share classes are written with a dot (BRK.B), as Wikipedia writes them.
"""

from dataclasses import dataclass

from app.enums import Exchange

NASDAQ_LISTED = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
OTHER_LISTED = "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"
_OTHER_EXCHANGES = {
    "N": Exchange.NYSE,
    "A": Exchange.NYSE_AMERICAN,
    "P": Exchange.NYSE_ARCA,
    "Z": Exchange.CBOE_BZX,
}


@dataclass(frozen=True)
class Listing:
    symbol: str
    name: str
    exchange: Exchange
    etf: bool


def _rows(text: str) -> list[dict[str, str]]:
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    header = lines[0].split("|")
    out = []
    for line in lines[1:]:
        if line.startswith("File Creation Time"):
            continue
        cells = line.split("|")
        if len(cells) >= len(header):
            out.append(dict(zip(header, cells, strict=False)))
    return out


def parse_listings(nasdaq_listed: str, other_listed: str) -> dict[str, Listing]:
    """Listings by symbol, test issues left out. Exchanges not in the list (IEX) are
    left out too."""
    out: dict[str, Listing] = {}
    for r in _rows(nasdaq_listed):
        if r.get("Test Issue") == "Y":
            continue
        symbol = r["Symbol"].strip()
        out[symbol] = Listing(symbol, r["Security Name"].strip(), Exchange.NASDAQ, r["ETF"] == "Y")
    for r in _rows(other_listed):
        exchange = _OTHER_EXCHANGES.get(r.get("Exchange", ""))
        if r.get("Test Issue") == "Y" or exchange is None:
            continue
        symbol = r["ACT Symbol"].strip()
        out[symbol] = Listing(symbol, r["Security Name"].strip(), exchange, r["ETF"] == "Y")
    return out

"""The daily summary's "Your stocks" lines (company-intel-v1). Pure.

For the stocks I hold and watch, what the day brought:
- insider trades on the market;
- bulk and block deals by firms that kept the shares;
- news the labeller called good or bad;
- the dates ahead.
Information only: nothing here is a signal (decision 0011).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.data.deals import BUY, Deal, InsiderTrade
from app.intel.money import by_symbol, holders
from app.intel.plans import DateAhead
from app.intel.pulse import PulseItem

MAX_LINES = 12
SENTIMENT_WORDS = {2: "very good", 1: "good", -1: "bad", -2: "very bad"}


def rupees(value: float) -> str:
    """₹ in crore, or lakh below a crore."""
    a = abs(value)
    if a >= 1e7:
        return f"₹{a / 1e7:,.1f} cr"
    return f"₹{a / 1e5:,.1f} lakh"


@dataclass(frozen=True)
class YourStock:
    symbol: str
    held: bool  # False: on the watchlist only


def your_stock_lines(
    stocks: Sequence[YourStock],
    insider: Iterable[InsiderTrade],
    deals: Iterable[Deal],
    news: Iterable[PulseItem],
    dates: Iterable[DateAhead],
) -> list[str]:
    """One line per fact, held stocks first, at most MAX_LINES (then "and N more").
    `insider`, `deals` and `news` are the day's; `dates` the ones ahead."""
    mine = {s.symbol: s for s in stocks}

    def who(symbol: str) -> str:
        return f"{symbol} ({'held' if mine[symbol].held else 'watched'})"

    lines: list[tuple[bool, str, str]] = []  # (watched only, symbol, line)

    def add(symbol: str, text: str) -> None:
        lines.append((not mine[symbol].held, symbol, f"• {who(symbol)}: {text}"))

    for t in insider:
        if t.symbol not in mine or not t.on_market:
            continue
        person = "a promoter" if t.is_promoter else f"an insider ({t.category or 'other'})"
        verb = "bought" if t.side == BUY else "sold"
        value = f" {rupees(float(t.value))}" if t.value else f" {t.quantity:,} shares"
        add(t.symbol, f"{person}, {t.person}, {verb}{value} on the market")
    for symbol, found in by_symbol(d for d in deals if d.symbol in mine).items():
        kept = holders(found)
        for d in found:
            if d.client in kept:
                verb = "bought" if d.side == BUY else "sold"
                add(symbol, f"{d.kind} deal: {d.client} {verb} {rupees(float(d.value))}")
    for item in news:
        if item.symbol in mine and item.sentiment:
            reason = f": {item.reason}" if item.reason else ""
            add(
                item.symbol,
                f"{SENTIMENT_WORDS[item.sentiment]} news "
                f"({item.event_type.value.replace('_', ' ')}){reason}",
            )
    for ahead in dates:
        if ahead.symbol in mine:
            add(ahead.symbol, f"{ahead.what} on {ahead.day:%a %d %b}")
    lines.sort(key=lambda row: (row[0], row[1]))
    out = [line for _, _, line in lines[:MAX_LINES]]
    if len(lines) > MAX_LINES:
        out.append(f"• and {len(lines) - MAX_LINES} more on the Calendar and stock pages")
    return out

"""Company-wise good and bad news across the market (company-intel-v1). Pure.

Each company's news score is the news brain's own `news_score` (50 = neutral; each
label fades with its event type's half-life). The pulse ranks companies by it and keeps
each one's strongest good and bad announcement with the reason the labeller gave.

Beside a label, `verdict` is how the market took the announcement: the stock's move
against the index from the close before the announcement to the close of the session
after it. A fact about the past, to check the label against, not a forecast.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.news.labels import DatedLabel, EventType, news_score


@dataclass(frozen=True)
class PulseItem:
    symbol: str
    day: date  # the day NSE listed the announcement
    event_type: EventType
    sentiment: int  # -2..+2 from the news labeller
    reason: str
    subject: str | None
    text: str


@dataclass(frozen=True)
class CompanyPulse:
    symbol: str
    score: float
    good: int
    bad: int
    best: PulseItem | None  # the strongest good item, newest of equals
    worst: PulseItem | None  # the strongest bad item, newest of equals
    latest: date


def company_pulse(items: Iterable[PulseItem], day: date) -> list[CompanyPulse]:
    """One row per company with labelled news on or before `day`, by symbol."""
    grouped: dict[str, list[PulseItem]] = defaultdict(list)
    for item in items:
        if item.day <= day:
            grouped[item.symbol].append(item)
    out = []
    for symbol, found in sorted(grouped.items()):
        good = [i for i in found if i.sentiment > 0]
        bad = [i for i in found if i.sentiment < 0]
        score = news_score((DatedLabel(i.day, i.event_type, i.sentiment) for i in found), day)
        out.append(
            CompanyPulse(
                symbol=symbol,
                score=round(score, 1),
                good=len(good),
                bad=len(bad),
                best=max(good, key=lambda i: (i.sentiment, i.day), default=None),
                worst=min(bad, key=lambda i: (i.sentiment, -i.day.toordinal()), default=None),
                latest=max(i.day for i in found),
            )
        )
    return out


def ranked(
    pulses: Iterable[CompanyPulse], top: int = 20
) -> tuple[list[CompanyPulse], list[CompanyPulse]]:
    """(most positive, most negative): above 50 with good news, below 50 with bad."""
    rows = list(pulses)
    positive = sorted(
        (p for p in rows if p.score > 50 and p.good), key=lambda p: (-p.score, -p.good, p.symbol)
    )
    negative = sorted(
        (p for p in rows if p.score < 50 and p.bad), key=lambda p: (p.score, -p.bad, p.symbol)
    )
    return positive[:top], negative[:top]


def verdict(
    closes: Mapping[date, Decimal],
    index: Mapping[date, Decimal],
    day: date,
    share_changes: Sequence[date] = (),
) -> float | None:
    """The stock's return less the index's, in percent, from the last close before `day`
    to the first close after it (both sessions when `day` is a trading day, so news
    during the day or after the close is inside). None without both closes for both, or
    when a split or bonus goes ex inside the span (raw prices would show a fall)."""
    sessions = sorted(d for d in index if d in closes)
    before = [d for d in sessions if d < day]
    after = [d for d in sessions if d > day]
    if not before or not after:
        return None
    start, end = before[-1], after[0]
    if any(start < ex <= end for ex in share_changes):
        return None
    stock = float(closes[end]) / float(closes[start]) - 1
    market = float(index[end]) / float(index[start]) - 1
    return round(100 * (stock - market), 2)

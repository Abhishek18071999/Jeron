"""A stock's shareholding as known at a moment, and its direction over a year
(shareholding-v1). Pure: no database.

Point in time: a filing is known from the moment NSE broadcast it. A quarter's figures
are the newest filing for it broadcast before the moment; a filing with a problem
(`data.shareholding.check`) is never used. Besides the quarterly filings, companies file
within 10 days of a capital change, dated that day (`is_quarter_end` tells them apart):
the newest of either is the latest figure, and only quarter ends count as quarters.

Pledges are measured against the promoters' own holding, the usual reading of "pledged
promoter shares" and the spec's 25%. Newer filings (seen from 2025) separate pledges from
other encumbrances; older ones file only "pledged or otherwise encumbered", so that is the
figure for those quarters, and every result says which basis it is on. A change over a
year compares like with like: pledge only when both quarters have it, otherwise pledged
or encumbered for both.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from app.data.shareholding import ShpFigures, ShpRef

# The quarter compared with the newest, "a year ago": its quarter end this far back.
YEAR_AGO_DAYS = (330, 400)
PLEDGE_FLAG_PCT = 25.0
PLEDGE_RISING_PCT = 2.0
PLEDGE_SHARP_RISE_PCT = 10.0
INSTITUTIONS_DOWN_PCT = -3.0
SELLING_QUARTERS = 3


@dataclass(frozen=True)
class Holding:
    """One filing's figures for one quarter."""

    symbol: str
    quarter_end: date
    broadcast_at: datetime
    revised: bool
    promoter_pct: Decimal | None
    promoter_shares: int | None = None
    total_shares: int | None = None
    pledged_shares: int | None = None  # pledge only: in newer filings
    encumbered_shares: int | None = None  # pledged or otherwise encumbered: every year
    fii_pct: Decimal | None = None
    dii_pct: Decimal | None = None
    mf_pct: Decimal | None = None
    public_pct: Decimal | None = None
    retail_pct: Decimal | None = None
    problems: tuple[str, ...] = ()

    def _of(self, count: int | None, base: int | None) -> float | None:
        if count is None or not base:
            return None
        return 100.0 * count / base

    @property
    def pledged_of_promoter(self) -> float | None:
        return self._of(self.pledged_shares, self.promoter_shares)

    @property
    def pledged_of_total(self) -> float | None:
        return self._of(self.pledged_shares, self.total_shares)

    @property
    def encumbered_of_promoter(self) -> float | None:
        return self._of(self.encumbered_shares, self.promoter_shares)

    @property
    def encumbered_of_total(self) -> float | None:
        return self._of(self.encumbered_shares, self.total_shares)

    @property
    def pledge_basis(self) -> str | None:
        """What `pledge_pct` measures: "pledged", or "pledged or encumbered" where the
        filing doesn't separate them (older filings)."""
        if self.pledged_of_promoter is not None:
            return "pledged"
        if self.encumbered_of_promoter is not None:
            return "pledged or encumbered"
        return None

    @property
    def pledge_pct(self) -> float | None:
        """Pledged promoter shares as a % of the promoters' holding (see `pledge_basis`)."""
        p = self.pledged_of_promoter
        return p if p is not None else self.encumbered_of_promoter

    @property
    def institutions_pct(self) -> Decimal | None:
        if self.fii_pct is None or self.dii_pct is None:
            return None
        return self.fii_pct + self.dii_pct


def holding(ref: ShpRef, figures: ShpFigures | None, problems: Sequence[str] = ()) -> Holding:
    """A filing as a `Holding`: the XBRL's figures, or the list's alone before 2018."""
    if figures is None:
        return Holding(
            ref.symbol,
            ref.quarter_end,
            ref.broadcast_at,
            ref.revised,
            ref.promoter_pct,
            public_pct=ref.public_pct,
            problems=tuple(problems),
        )
    return Holding(
        ref.symbol,
        ref.quarter_end,
        ref.broadcast_at,
        ref.revised,
        figures.promoter_pct,
        figures.promoter_shares,
        figures.total_shares,
        figures.pledged_shares,
        figures.encumbered_shares,
        figures.fii_pct,
        figures.dii_pct,
        figures.mf_pct,
        figures.public_pct,
        figures.retail_pct,
        tuple(problems),
    )


def known_quarters(filings: Iterable[Holding], before: datetime) -> list[Holding]:
    """Per quarter, the newest filing broadcast before `before` without a problem;
    oldest quarter first."""
    best: dict[date, Holding] = {}
    for h in filings:
        if h.problems or h.broadcast_at >= before:
            continue
        old = best.get(h.quarter_end)
        if old is None or h.broadcast_at > old.broadcast_at:
            best[h.quarter_end] = h
    return [best[q] for q in sorted(best)]


def _change(now: float | Decimal | None, then: float | Decimal | None) -> float | None:
    if now is None or then is None:
        return None
    return round(float(now) - float(then), 4)


@dataclass(frozen=True)
class Trend:
    quarters: list[Holding]  # known quarters, oldest first
    latest: Holding | None
    year_ago: Holding | None  # the quarter about a year before the latest
    promoter_change: float | None  # percentage points over the year
    pledge_change: float | None  # percentage points of promoter holding, like with like
    pledge_change_basis: str | None
    institution_change: float | None  # FII + DII, percentage points over the year
    selling_quarters: int  # of the last four quarter-end to quarter-end steps, falls
    flags: list[str]


def is_quarter_end(day: date) -> bool:
    """A regular quarterly filing's date. Companies also file within 10 days of a capital
    change (a rights or preferential issue, say): those dates are anywhere in a quarter."""
    return (day.month, day.day) in {(3, 31), (6, 30), (9, 30), (12, 31)}


def _year_ago(quarters: Sequence[Holding], latest: Holding) -> Holding | None:
    low, high = (latest.quarter_end - timedelta(days=d) for d in reversed(YEAR_AGO_DAYS))
    found = [q for q in quarters if low <= q.quarter_end <= high]
    return found[-1] if found else None


def _pledge_change(now: Holding, then: Holding) -> tuple[float | None, str | None]:
    pledged = _change(now.pledged_of_promoter, then.pledged_of_promoter)
    if pledged is not None:
        return pledged, "pledged"
    encumbered = _change(now.encumbered_of_promoter, then.encumbered_of_promoter)
    return encumbered, None if encumbered is None else "pledged or encumbered"


def trend(quarters: Sequence[Holding]) -> Trend:
    """The latest known quarter and its direction over a year, with the flags the stock
    page shows (information, not a signal)."""
    if not quarters:
        return Trend([], None, None, None, None, None, None, 0, [])
    latest = quarters[-1]
    ago = _year_ago(quarters, latest)
    pledge_change, basis = _pledge_change(latest, ago) if ago else (None, None)
    regular = [q for q in quarters if is_quarter_end(q.quarter_end)]

    # Missing filings must neither bridge a gap nor extend the lookback.
    def quarter_number(h: Holding) -> int:
        return h.quarter_end.year * 4 + (h.quarter_end.month - 1) // 3

    last = [q for q in regular if quarter_number(regular[-1]) - quarter_number(q) <= 4]
    steps = list(zip(last, last[1:], strict=False))
    selling = sum(
        1
        for a, b in steps
        if quarter_number(b) == quarter_number(a) + 1
        and a.promoter_pct is not None
        and b.promoter_pct is not None
        and b.promoter_pct < a.promoter_pct - Decimal("0.01")
    )
    t = Trend(
        list(quarters),
        latest,
        ago,
        _change(latest.promoter_pct, ago.promoter_pct) if ago else None,
        pledge_change,
        basis,
        _change(latest.institutions_pct, ago.institutions_pct) if ago else None,
        selling,
        [],
    )
    t.flags.extend(flags(t))
    return t


def flags(t: Trend) -> list[str]:
    """What stands out, in words."""
    out: list[str] = []
    latest = t.latest
    if latest is None:
        return out
    pledge = latest.pledge_pct
    if pledge is not None and pledge > PLEDGE_FLAG_PCT:
        out.append(
            f"{pledge:.1f}% of the promoters' shares are {latest.pledge_basis}: above "
            f"{PLEDGE_FLAG_PCT:.0f}%."
        )
    if t.pledge_change is not None and t.pledge_change >= PLEDGE_RISING_PCT:
        measure = (
            "Pledged shares"
            if t.pledge_change_basis == "pledged"
            else "Pledged or otherwise encumbered shares"
        )
        change = "up sharply" if t.pledge_change >= PLEDGE_SHARP_RISE_PCT else "up"
        out.append(
            f"{measure} {change} {t.pledge_change:.1f} percentage points "
            "of the promoters' holding in a year."
        )
    if t.selling_quarters >= SELLING_QUARTERS:
        out.append(f"Promoters' holding fell in {t.selling_quarters} of the last 4 quarters.")
    if t.institution_change is not None and t.institution_change <= INSTITUTIONS_DOWN_PCT:
        out.append(f"Institutions (FII + DII) down {-t.institution_change:.1f} points in a year.")
    return out

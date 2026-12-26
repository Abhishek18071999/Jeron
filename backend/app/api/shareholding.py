"""A stock's shareholding pattern for its page (shareholding-v1,
docs/plans/shareholding-v1.md): eight quarters of promoter holding, pledges (as a % of the
promoters' holding and of all shares, always both), FII, DII, mutual funds, public and
retail, the year's direction, the flags, and fund-v2's pledge reject. Information beside
the score, as the deals card is (decision 0011)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_session
from app.fundamentals.score import pledge_reject
from app.shareholding.history import Holding, is_quarter_end
from app.shareholding.job import loaded, stock_trend
from app.signals.build import IST

router = APIRouter(tags=["shareholding"])
SessionDep = Annotated[Session, Depends(get_session)]
SHOWN = 8


def _f(value: float | Decimal | None) -> float | None:
    return None if value is None else round(float(value), 2)


class QuarterOut(BaseModel):
    quarter_end: date  # the "as on" date: a quarter end, or a capital change's date
    regular: bool  # a quarterly filing (False: filed after a capital change)
    filed: datetime  # when NSE broadcast it: known from then
    revised: bool
    promoter_pct: float | None
    pledged_of_promoter: float | None  # pledge only, in newer filings
    pledged_of_total: float | None
    encumbered_of_promoter: float | None  # pledged or otherwise encumbered, every year
    encumbered_of_total: float | None
    pledge_basis: str | None
    fii_pct: float | None
    dii_pct: float | None
    mf_pct: float | None
    public_pct: float | None
    retail_pct: float | None


class ShareholdingOut(BaseModel):
    symbol: str
    as_of: date
    loaded: bool  # any shareholding stored at all (the backfill has started)
    quarters: list[QuarterOut]  # newest first
    promoter_change: float | None  # percentage points over a year
    pledge_change: float | None
    pledge_change_basis: str | None
    institution_change: float | None
    selling_quarters: int
    flags: list[str]
    reject: str | None  # fund-v2's pledge reject, in words


def _quarter(h: Holding) -> QuarterOut:
    return QuarterOut(
        quarter_end=h.quarter_end,
        regular=is_quarter_end(h.quarter_end),
        filed=h.broadcast_at,
        revised=h.revised,
        promoter_pct=_f(h.promoter_pct),
        pledged_of_promoter=_f(h.pledged_of_promoter),
        pledged_of_total=_f(h.pledged_of_total),
        encumbered_of_promoter=_f(h.encumbered_of_promoter),
        encumbered_of_total=_f(h.encumbered_of_total),
        pledge_basis=h.pledge_basis,
        fii_pct=_f(h.fii_pct),
        dii_pct=_f(h.dii_pct),
        mf_pct=_f(h.mf_pct),
        public_pct=_f(h.public_pct),
        retail_pct=_f(h.retail_pct),
    )


@router.get("/stocks/{symbol}/shareholding")
def stock_shareholding(
    symbol: str, session: SessionDep, day: Annotated[date | None, Query()] = None
) -> ShareholdingOut:
    """The shareholding pattern as known at the end of `day` (default today)."""
    symbol = symbol.strip().upper()
    as_of_day = day or datetime.now(IST).date()
    before = datetime.combine(as_of_day + timedelta(days=1), time(0), tzinfo=IST)
    t = stock_trend(session, symbol, before)
    if t is None or t.latest is None:
        return ShareholdingOut(
            symbol=symbol,
            as_of=as_of_day,
            loaded=loaded(session),
            quarters=[],
            promoter_change=None,
            pledge_change=None,
            pledge_change_basis=None,
            institution_change=None,
            selling_quarters=0,
            flags=[],
            reject=None,
        )
    latest = t.latest
    return ShareholdingOut(
        symbol=symbol,
        as_of=as_of_day,
        loaded=True,
        quarters=[_quarter(h) for h in reversed(t.quarters[-SHOWN:])],
        promoter_change=_f(t.promoter_change),
        pledge_change=_f(t.pledge_change),
        pledge_change_basis=t.pledge_change_basis,
        institution_change=_f(t.institution_change),
        selling_quarters=t.selling_quarters,
        flags=t.flags,
        reject=pledge_reject(
            latest.pledge_pct, latest.pledge_basis, t.pledge_change, t.pledge_change_basis
        ),
    )

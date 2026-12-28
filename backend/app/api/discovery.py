"""India research across the latest scan. No new trading rule or stored score."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from statistics import median
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.fundamentals.health import health
from app.fundamentals.job import quarter_of
from app.fundamentals.score import Quarter, fund_score, known_quarters, units_mismatch
from app.markets import Market
from app.models import FinancialResult, ScanResult, ScanRun
from app.scan.score import SCORE_VERSION
from app.signals.build import IST

router = APIRouter(tags=["fundamentals"])


class Candidate(BaseModel):
    symbol: str
    sector: str | None
    period: date | None = None
    financial: bool | None = None
    sales: float | None = None
    earnings: float | None = None
    margin_change: float | None = None
    conversion: float | None = None
    cash_year: date | None = None
    roe: float | None = None
    leverage: float | None = None
    peers: int = 0
    median_sales: float | None = None
    reason: str | None = None
    warnings: list[str] = Field(default_factory=list)


class Discovery(BaseModel):
    day: date
    rows: list[Candidate]


def analyze(symbol: str, sector: str | None, day: date, history: list[Quarter]) -> Candidate:
    row = Candidate(symbol=symbol, sector=sector)
    if not history:
        row.reason = "No recent filing"
        return row
    latest = history[-1]
    row.period = latest.period_end
    row.financial = latest.financial
    recent = history[-8:]
    if (day - latest.period_end).days > 200:
        row.reason = "Stale results"
    elif len(recent) < 8 or any(
        not 80 <= (b.period_end - a.period_end).days <= 100
        for a, b in zip(recent, recent[1:], strict=False)
    ):
        row.reason = "Need eight consecutive quarters"
    elif len({(q.consolidated, q.financial) for q in recent}) != 1:
        row.reason = "Reporting basis changed"
    elif any(units_mismatch(q) for q in recent):
        row.warnings.append("Check reported EPS and profit units")
    if row.reason or row.warnings:
        return row
    score = fund_score(recent, day, None)
    facts = score.facts
    row.sales = facts.get("sales_growth")
    row.earnings = facts.get("eps_growth")
    if row.sales is None or row.earnings is None:
        row.reason = "Missing figures or nonpositive base"
    if score.rejected:
        row.warnings.append(score.rejected)
    now, then = facts.get("margin"), facts.get("margin_1y")
    if now is not None and then is not None and not latest.financial:
        row.margin_change = 100 * (now - then)
    h = health(recent, day, None)
    row.warnings.extend(h.warnings)
    row.roe = h.roe
    row.leverage = h.debt_equity
    if not latest.financial and h.cash_flow:
        year = h.cash_flow[0]
        if year.profit is not None and year.profit > 0 and (day - year.year_end).days <= 550:
            row.cash_year = year.year_end
            row.conversion = year.operating_cash_flow / year.profit
    return row


def peer_groups(rows: list[Candidate]) -> None:
    groups: dict[tuple[str, date, bool], list[Candidate]] = defaultdict(list)
    for c in rows:
        if c.sector and c.period and c.financial is not None and c.sales is not None:
            groups[c.sector, c.period, c.financial].append(c)
    for group in groups.values():
        for c in group:
            values = [r.sales for r in group if r is not c and r.sales is not None]
            c.peers = len(values)
            if len(values) >= 3:
                c.median_sales = median(values)


@router.get("/research/discovery")
def discovery(session: Annotated[Session, Depends(get_session)]) -> Discovery:
    if get_settings().market != Market.IN:
        raise HTTPException(404, "India only")
    run = session.scalar(
        select(ScanRun)
        .where(ScanRun.score_version == SCORE_VERSION)
        .order_by(ScanRun.trade_date.desc())
        .limit(1)
    )
    if run is None or run.status != "ok":
        raise HTTPException(409, "A completed latest scan is required. Check Data and Scanner.")
    day = run.trade_date
    before = datetime.combine(day + timedelta(days=1), time.min, tzinfo=IST)
    universe = session.execute(
        select(ScanResult.symbol, ScanResult.sector)
        .where(ScanResult.run_id == run.id)
        .order_by(ScanResult.symbol)
    ).all()
    rows = []
    for i in range(0, len(universe), 100):
        batch = universe[i : i + 100]
        query = (
            select(FinancialResult)
            .where(
                FinancialResult.symbol.in_([s for s, _ in batch]),
                FinancialResult.period_end.between(day - timedelta(days=950), day),
                FinancialResult.disseminated_at < before,
            )
            .order_by(FinancialResult.disseminated_at, FinancialResult.id)
        )
        history: dict[str, list[Quarter]] = defaultdict(list)
        for filing in session.scalars(query.execution_options(yield_per=100)):
            history[filing.symbol].append(quarter_of(filing))
        for symbol, sector in batch:
            rows.append(analyze(symbol, sector, day, known_quarters(history[symbol], before)))
    peer_groups(rows)
    return Discovery(day=day, rows=rows)

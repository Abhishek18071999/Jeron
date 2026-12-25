"""The US daily scan (US2, docs/plans/US2.md; decision 0021). The US instance only.

The same technical score as India's (`app.scan.score`: trend, momentum, volume,
nearness to the 52-week high, relative strength), versioned `tech-us-v1` because its
relative strength is against the S&P 500 total return index, not the Nifty 500.

- Candidates: the day's S&P 500 members (`index_memberships`).
- Universe: a bar on the day, raw close at least $5, 20-session median dollar volume at
  least $20M, and 200 sessions of history.
- Prices are split-adjusted on read from the stored Yahoo splits (decision 0003).
- Blocked, and stored as blocked saying why, when the day's quality report is missing
  or FAILed.
"""

import statistics
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.data.adjust import adjust_bars, build_adjustments
from app.data.provider import Bar, CorporateActionRecord
from app.data.us.pipeline import INDEX_NAME, SOURCE, members_on, us_instrument_ids
from app.enums import QualityStatus
from app.models import (
    CorporateAction,
    DailyBar,
    DataQualityReport,
    IndexBar,
    Instrument,
    ScanResult,
    ScanRun,
)
from app.scan.score import PriceHistory, percentile_ranks, score, snapshot, total

SCORE_VERSION = "tech-us-v1"
BENCHMARK = "S&P 500 TR"
LOOKBACK_SESSIONS = 450
MIN_PRICE = Decimal("5")
MIN_MEDIAN_DOLLAR_VOLUME = Decimal("20000000")
TURNOVER_SESSIONS = 20
MIN_HISTORY = 200

Log = Callable[[str], None]


@dataclass(frozen=True)
class UsScanOutcome:
    run_id: int
    day: date
    status: str
    reasons: list[str]
    universe_size: int


def _quiet(_: str) -> None:
    pass


def blocking_reasons(session: Session, day: date) -> list[str]:
    status = session.scalar(
        select(DataQualityReport.status).where(DataQualityReport.trade_date == day)
    )
    if status is None:
        return [f"no data-quality report for {day}: run `daily` first"]
    if status == QualityStatus.FAIL:
        return [f"the data-quality report for {day} FAILed"]
    return []


def session_dates(session: Session, day: date, sessions: int) -> list[date]:
    """The last `sessions` sessions up to `day`, from the S&P 500's closes."""
    rows = session.scalars(
        select(IndexBar.trade_date)
        .where(IndexBar.index_name == INDEX_NAME, IndexBar.trade_date <= day)
        .order_by(IndexBar.trade_date.desc())
        .limit(sessions)
    ).all()
    return sorted(rows)


def median_dollar_volume(bars: list[Bar], sessions: int = TURNOVER_SESSIONS) -> Decimal:
    recent = bars[-sessions:]
    return Decimal(str(statistics.median(float(b.close) * b.volume for b in recent)))


def price_history(bars: list[Bar], actions: list[CorporateActionRecord]) -> PriceHistory:
    adjusted = adjust_bars(bars, build_adjustments(bars, actions))
    return PriceHistory(
        dates=[a.raw.trade_date for a in adjusted],
        highs=[float(a.high) for a in adjusted],
        lows=[float(a.low) for a in adjusted],
        closes=[float(a.close) for a in adjusted],
        volumes=[float(a.volume) for a in adjusted],
    )


def _save_run(
    session: Session, day: date, status: str, size: int, seconds: float, details: dict[str, Any]
) -> ScanRun:
    session.execute(
        delete(ScanRun).where(ScanRun.trade_date == day, ScanRun.score_version == SCORE_VERSION)
    )
    run = ScanRun(
        trade_date=day,
        score_version=SCORE_VERSION,
        status=status,
        universe_size=size,
        duration_seconds=Decimal(f"{seconds:.3f}"),
        details=details,
    )
    session.add(run)
    session.flush()
    return run


def run_us_scan(
    session: Session,
    day: date,
    *,
    log: Log = _quiet,
    clock: Callable[[], float] = time.perf_counter,
) -> UsScanOutcome:
    started = clock()
    reasons = blocking_reasons(session, day)
    if reasons:
        run = _save_run(session, day, "blocked", 0, clock() - started, {"reasons": reasons})
        session.commit()
        for reason in reasons:
            log(f"US scan blocked: {reason}")
        return UsScanOutcome(run.id, day, "blocked", reasons, 0)

    members = members_on(session, day)
    ids = us_instrument_ids(session, members)
    window = session_dates(session, day, LOOKBACK_SESSIONS)
    bars: dict[str, list[Bar]] = defaultdict(list)
    rows = session.execute(
        select(Instrument.symbol, DailyBar)
        .join(Instrument, Instrument.id == DailyBar.instrument_id)
        .where(
            DailyBar.source == SOURCE,
            DailyBar.instrument_id.in_(list(ids.values())),
            DailyBar.trade_date.between(window[0], day),
        )
        .order_by(DailyBar.trade_date)
    )
    for symbol, b in rows:
        bars[symbol].append(
            Bar(symbol, b.trade_date, b.open, b.high, b.low, b.close, int(b.volume))
        )
    actions: dict[str, list[CorporateActionRecord]] = defaultdict(list)
    for symbol, a in session.execute(
        select(Instrument.symbol, CorporateAction)
        .join(Instrument, Instrument.id == CorporateAction.instrument_id)
        .where(
            CorporateAction.source == SOURCE, CorporateAction.instrument_id.in_(list(ids.values()))
        )
    ):
        actions[symbol].append(
            CorporateActionRecord(
                symbol, a.ex_date, a.action_type, a.ratio_new, a.ratio_old, a.amount, a.raw_text
            )
        )
    benchmark = {
        d: float(c)
        for d, c in session.execute(
            select(IndexBar.trade_date, IndexBar.close).where(
                IndexBar.index_name == BENCHMARK, IndexBar.trade_date.between(window[0], day)
            )
        )
    }

    excluded: dict[str, list[str]] = defaultdict(list)
    snapshots = {}
    for symbol in sorted(members):
        own = bars.get(symbol, [])
        if not own or own[-1].trade_date != day:
            excluded["no_bar"].append(symbol)
        elif own[-1].close < MIN_PRICE:
            excluded["low_price"].append(symbol)
        elif median_dollar_volume(own) < MIN_MEDIAN_DOLLAR_VOLUME:
            excluded["low_turnover"].append(symbol)
        elif len(own) < MIN_HISTORY:
            excluded["short_history"].append(symbol)
        else:
            snapshots[symbol] = snapshot(price_history(own, actions.get(symbol, [])), benchmark)
    rs3 = percentile_ranks({s: v.rs_3m for s, v in snapshots.items()})
    rs6 = percentile_ranks({s: v.rs_6m for s, v in snapshots.items()})
    scored = []
    for symbol, snap in snapshots.items():
        components = score(snap, rs3.get(symbol), rs6.get(symbol))
        scored.append((total(components), symbol, snap, components))
    scored.sort(key=lambda r: (-r[0], r[1]))

    sectors = dict(
        session.execute(
            select(Instrument.symbol, Instrument.sector).where(
                Instrument.id.in_(list(ids.values()))
            )
        ).all()
    )
    details: dict[str, Any] = {
        "market": "us",
        "benchmark": BENCHMARK,
        "candidates": len(members),
        "exclusions": {k: {"count": len(v), "symbols": v[:100]} for k, v in excluded.items()},
        "window": [str(window[0]), str(day)],
        "notes": [] if benchmark else [f"no {BENCHMARK} closes: relative strength not scored"],
    }
    run = _save_run(session, day, "ok", len(scored), clock() - started, details)
    out = [
        {
            "run_id": run.id,
            "instrument_id": ids[symbol],
            "symbol": symbol,
            "rank": rank,
            "score": Decimal(f"{points:.1f}"),
            "close": bars[symbol][-1].close,
            "in_nifty500": True,  # here: in the S&P 500 (the US universe's index)
            "sector": sectors.get(symbol),
            "components": [c.to_dict() for c in components],
            "indicators": snap.to_dict(),
        }
        for rank, (points, symbol, snap, components) in enumerate(scored, 1)
    ]
    for chunk in range(0, len(out), 1000):
        session.execute(insert(ScanResult), out[chunk : chunk + 1000])
    run.duration_seconds = Decimal(f"{clock() - started:.3f}")
    session.commit()
    log(f"US scan {day}: {len(members)} members, {len(scored)} in the universe")
    return UsScanOutcome(run.id, day, "ok", [], len(scored))

"""US backtests saved in the US database (US3, docs/plans/US3.md; decision 0021).

The US instance's `backtest` command: build the US `Market` from the US database
(US1's Yahoo bars, splits, dividends, S&P 500 membership and index closes), run each
US strategy (`strategies_us.US_STRATEGIES`) through the same walk-forward as India's,
add Gate T to the run's summary, and store it with `save_evaluation`, as India's are.
Runs are never overwritten. On free data every run is labelled survivorship-biased:
research only.
"""

import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtest.costs_us import US_ENGINE_COSTS
from app.backtest.engine import PortfolioRules
from app.backtest.features import Array, percentile_ranks
from app.backtest.gate_t import after_tax_equity
from app.backtest.job import _stock, missing_inputs, save_evaluation
from app.backtest.market import Market, MarketInputs, StockData, build_market
from app.backtest.strategies import rebalance_days
from app.backtest.strategies_us import US_STRATEGIES
from app.backtest.us_free_data import US_UNIVERSE
from app.backtest.us_rotation import Prices, StudySettings, hold_rule, simulate
from app.backtest.walkforward import Evaluation, evaluate, make_folds
from app.calendar.nse import UnknownCalendarYearError
from app.calendar.nyse import nyse_calendar
from app.data.events import ResultsDate
from app.data.provider import CorporateActionRecord
from app.data.us import edgar
from app.data.us.pipeline import SOURCE, member_spans, us_instrument_ids
from app.models import (
    BacktestRun,
    CorporateAction,
    DailyBar,
    IndexBar,
    Instrument,
    UsFact,
    UsFiling,
)

Log = Callable[[str], None]
WITHHELD = 0.25  # US tax withheld from an Indian resident's dividends
CASH_RATE_PCT = 1.5
LABEL = "survivorship-biased: research only (free data)"


def _quiet(_: str) -> None:
    pass


def _index(session: Session, name: str, start: date, end: date) -> dict[date, float]:
    rows = session.execute(
        select(IndexBar.trade_date, IndexBar.close).where(
            IndexBar.index_name == name, IndexBar.trade_date.between(start, end)
        )
    )
    return {d: float(c) for d, c in rows}


def _stocks(
    session: Session, symbols: list[str], start: date, end: date, withheld: float
) -> dict[str, StockData]:
    ids = us_instrument_ids(session, symbols)
    by_id = {i: s for s, i in ids.items()}
    rows: dict[str, list[Any]] = defaultdict(list)
    for b in session.scalars(
        select(DailyBar)
        .where(
            DailyBar.source == SOURCE,
            DailyBar.instrument_id.in_(list(by_id)),
            DailyBar.trade_date.between(start, end),
        )
        .order_by(DailyBar.trade_date)
    ):
        rows[by_id[b.instrument_id]].append(
            (b.trade_date, "EQ", b.open, b.high, b.low, b.close, int(b.volume), b.turnover)
        )
    actions: dict[str, list[CorporateActionRecord]] = defaultdict(list)
    for a in session.scalars(
        select(CorporateAction).where(
            CorporateAction.source == SOURCE, CorporateAction.instrument_id.in_(list(by_id))
        )
    ):
        symbol = by_id[a.instrument_id]
        actions[symbol].append(
            CorporateActionRecord(
                symbol, a.ex_date, a.action_type, a.ratio_new, a.ratio_old, a.amount, a.raw_text
            )
        )
    sectors = dict(
        session.execute(
            select(Instrument.symbol, Instrument.sector).where(Instrument.id.in_(list(by_id)))
        )
        .tuples()
        .all()
    )
    out = {}
    for symbol in symbols:
        stock = _stock(symbol, rows.get(symbol, []), actions.get(symbol, []), sectors.get(symbol))
        if stock is not None:
            stock.dividends = {d: v * (1 - withheld) for d, v in stock.dividends.items()}
            out[symbol] = stock
    return out


def _results(session: Session, symbols: set[str]) -> dict[str, list[ResultsDate]] | None:
    """Each results 8-K's reaction day (US6), or None when no filing is loaded."""
    calendar = nyse_calendar()
    out: dict[str, list[ResultsDate]] = defaultdict(list)
    found = False
    for f in session.scalars(select(UsFiling).where(UsFiling.form == "8-K")):
        found = True
        if f.symbol not in symbols or edgar.RESULTS_ITEM not in f.items.split(","):
            continue
        try:
            day = edgar.reaction_day(f.accepted_at, calendar)
        except UnknownCalendarYearError:
            day = f.filed  # before the NYSE file's years: the filing day
        out[f.symbol].append(ResultsDate(day, f.filed))
    return dict(out) if found else None


def gp_ranks(session: Session, m: Market) -> Array | None:
    """Gross profitability (US6) as a percentile of the universe on each monthly
    rebalance day, from first-reported SEC facts filed before the day. None when no
    fact is loaded."""
    rows: dict[str, list[edgar.Fact]] = defaultdict(list)
    for f in session.scalars(select(UsFact).where(UsFact.name.in_(["gross_profit", "assets"]))):
        rows[f.symbol].append(
            edgar.Fact(
                f.symbol,
                f.name,
                f.concept,
                f.start,
                f.end,
                float(f.value),
                f.filed,
                f.form,
                f.accession,
            )
        )
    if not rows:
        return None
    rank = np.full(m.close.shape, np.nan)
    first = rebalance_days(m)[0]
    for t in np.flatnonzero(first):
        day = m.days[t]
        members = list(np.flatnonzero(m.universe[:, t]))
        values = np.full(len(members), np.nan)
        for j, s in enumerate(members):
            facts = rows.get(m.symbols[s])
            if facts:
                gp = edgar.gross_profitability(facts, day)
                if gp is not None:
                    values[j] = gp
        if np.any(~np.isnan(values)):
            rank[np.array(members), t] = percentile_ranks(values)
    return rank


def load_us_market(session: Session, start: date, end: date) -> Market:
    spans = member_spans(session)
    days = sorted(_index(session, "S&P 500", start, end))
    stocks = _stocks(session, sorted(spans), start, end, WITHHELD)
    inputs = MarketInputs(
        days,
        [stocks[s] for s in sorted(stocks)],
        _index(session, "S&P 500 TR", start, end),
        _index(session, "S&P 500", start, end),
        _index(session, "VIX", start, end),
        membership=spans,
        results=_results(session, set(stocks)),
    )
    market = build_market(inputs, US_UNIVERSE)
    market.gp_rank = gp_ranks(session, market)
    return market


def spy_prices(session: Session, days: list[date]) -> Prices | None:
    """SPY with gross dividends and the T-bill rate, on `days`, for Gate T."""
    if not days:
        return None
    spy = _stocks(session, ["SPY"], days[0], days[-1], 0.0).get("SPY")
    if spy is None:
        return None
    index = {d: i for i, d in enumerate(spy.dates)}
    keep = [d for d in days if d in index]
    if len(keep) < 2:
        return None
    rates = _index(session, "T-bill 13w", days[0], days[-1])
    rate, last = [], float("nan")
    for d in keep:
        last = rates.get(d, last)
        rate.append(last)
    idx = [index[d] for d in keep]
    # Gross dividends per adjusted share (StockData's are raw; factor converts).
    div = [spy.dividends.get(d, 0.0) * float(spy.factor[index[d]]) for d in keep]
    return Prices(
        keep,
        ["SPY"],
        np.array([spy.open[idx]]),
        np.array([spy.close[idx]]),
        np.array([div]),
        np.nan_to_num(np.array(rate)),
    )


def gate_t(ev: Evaluation, spy: Prices | None, capital: float) -> dict[str, Any]:
    days, sim, folds = ev.days, ev.sim, ev.folds
    first, last = folds.test_starts[0], folds.holdout_start - 1
    strat = after_tax_equity(days, sim, first, last, capital)
    out: dict[str, Any] = {
        "window": [str(days[first]), str(days[last])],
        "strategy_pre_tax": round(strat.equity_end, 2),
        "strategy_indian_tax": round(strat.tax, 2),
        "strategy_after_tax": round(strat.after_tax, 2),
    }
    if spy is None or days[first - 1] not in spy.days or days[last] not in spy.days:
        return out | {"passed": None, "note": "no SPY prices stored for the window"}
    i0, i1 = spy.days.index(days[first - 1]), spy.days.index(days[last])
    window = Prices(
        spy.days[i0 : i1 + 1],
        spy.symbols,
        spy.open[:, i0 : i1 + 1],
        spy.close[:, i0 : i1 + 1],
        spy.dividend[:, i0 : i1 + 1],
        spy.cash_rate[i0 : i1 + 1],
    )
    settings = StudySettings(capital=capital, allow_sells=False, band=0.0)
    held = simulate(window, hold_rule({"SPY": 1.0})(window), 0, settings)
    return out | {
        "spy_after_tax": round(held.after_tax_wealth, 2),
        "passed": strat.after_tax > held.after_tax_wealth,
    }


def run_us_backtests(
    session: Session,
    start: date,
    end: date,
    capital: float,
    log: Log = _quiet,
    market: Market | None = None,
) -> list[BacktestRun]:
    began = time.perf_counter()
    market = market or load_us_market(session, start, end)
    log(f"US market: {len(market.symbols)} stocks, {len(market.days)} sessions")
    try:
        make_folds(market.days)
    except ValueError as exc:
        log(f"No US backtest: {exc}. Backfill more history first (`backfill --start 2010-01-01`).")
        return []
    spy = spy_prices(session, market.days)
    rules = PortfolioRules(capital=capital, cash_rate_pct=CASH_RATE_PCT)
    runs = []
    for strategy in US_STRATEGIES:
        missing = missing_inputs(market, strategy)
        if missing:
            log(f"{strategy.version}: skipped, {missing}")
            continue
        mark = time.perf_counter()
        ev = evaluate(market, strategy, rules=rules, costs=US_ENGINE_COSTS)
        ev.summary["market"] = "us"
        ev.summary["label"] = LABEL
        ev.summary["gate_t"] = gate_t(ev, spy, capital)
        # Free data misses delisted stocks: never live-eligible on it.
        ev.live_eligible = False
        ev.summary["live_eligible"] = False
        run = save_evaluation(session, ev, time.perf_counter() - mark)
        oos = ev.summary["out_of_sample"]["trades"]
        g = ev.summary["gate_t"]
        log(
            f"{strategy.version}: {oos['trades']} out-of-sample trades, expectancy "
            f"{oos['expectancy_r']}R; Gate T {'passed' if g.get('passed') else 'failed'} "
            f"(run {run.id}, {LABEL})"
        )
        for gate in ev.summary["gates"]:
            log(f"  [{'pass' if gate['passed'] else 'FAIL'}] {gate['label']}: {gate['value']}")
        runs.append(run)
    log(f"US backtests done in {time.perf_counter() - began:.0f} s")
    return runs

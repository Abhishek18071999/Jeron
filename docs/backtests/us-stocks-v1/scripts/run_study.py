"""The free-data study of momentum-us-v1 and low-vol-us-v1 through the engine and the
walk-forward (docs/plans/us-strategies-v1.md, amendment 1). Research only: the data is
survivorship-biased, so no result here can pass the gates. Never saved as a run.

Reads only what fetch.py cached in backend/data/us-study/ (data up to 2025-11-28).

    cd backend && PYTHONPATH=. uv run python ../docs/backtests/us-stocks-v1/scripts/run_study.py
"""

import hashlib
import json
import sys
from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np

from app.backtest.costs_us import US_ENGINE_COSTS
from app.backtest.engine import PortfolioRules
from app.backtest.gate_t import after_tax_equity
from app.backtest.market import MarketInputs, StockData, build_market
from app.backtest.strategies_us import US_STRATEGIES
from app.backtest.us_rotation import Prices, StudySettings, hold_rule, simulate
from app.backtest.walkforward import Evaluation, evaluate
from app.data.us.sp500 import load_renames, parse_changes, parse_current, rebuild, yahoo_symbol
from app.data.us.yahoo_bars import index_closes, stock_data
from app.scan.universe import UniverseRules

ROOT = Path(__file__).resolve().parents[4] / "backend" / "data" / "us-study"
STOCKS = ROOT / "stocks"
FIRST_DAY = date(2010, 1, 1)
LAST_DAY = date(2025, 11, 28)
SINCE = date(2011, 1, 1)
CAPITAL = 100_000.0
CASH_RATE = 1.5
# A removed member's data must reach this close to the end of its membership.
END_SLACK_DAYS = 10
US_UNIVERSE = UniverseRules(
    min_price=Decimal("5"),
    min_median_turnover=Decimal("20000000"),
    turnover_sessions=20,
    min_history=200,
)


def load(name: str) -> dict[str, Any] | None:
    path = STOCKS / f"{name.replace('^', '_')}.json"
    return json.loads(path.read_bytes()) if path.exists() else None


def covers(stock: StockData, spans: list[tuple[date | None, date | None]]) -> str | None:
    """Why the data cannot be this member's (None if it can): it must start by the
    membership's start and run to its end (a reused ticker starts later)."""
    first, last = stock.dates[0], stock.dates[-1]
    for start, end in spans:
        need_from = max(start or SINCE, FIRST_DAY)
        if first > need_from + timedelta(days=7):
            return f"data starts {first}, membership {need_from}"
        if end is not None and end <= LAST_DAY and (end - last).days > END_SLACK_DAYS:
            return f"data ends {last}, membership {end}"
    return None


def gate_t(ev: Evaluation, spy: Prices) -> dict[str, Any]:
    days, sim, folds = ev.days, ev.sim, ev.folds
    first, last = folds.test_starts[0], folds.holdout_start - 1
    strat = after_tax_equity(days, sim, first, last, CAPITAL)

    # SPY bought at the out-of-sample start and held to its end, taxed the same way.
    i0 = spy.days.index(days[first - 1])
    i1 = spy.days.index(days[last])
    window = Prices(
        spy.days[i0 : i1 + 1],
        spy.symbols,
        spy.open[:, i0 : i1 + 1],
        spy.close[:, i0 : i1 + 1],
        spy.dividend[:, i0 : i1 + 1],
        spy.cash_rate[i0 : i1 + 1],
    )
    base = {"capital": CAPITAL, "allow_sells": False, "band": 0.0}
    rule = hold_rule({"SPY": 1.0})(window)
    pre = simulate(window, rule, 0, StudySettings(pay_indian_tax=False, **base))
    post = simulate(window, rule, 0, StudySettings(pay_indian_tax=True, **base))
    years = (days[last] - days[first - 1]).days / 365.25
    return {
        "window": [str(days[first]), str(days[last])],
        "strategy_pre_tax": strat.equity_end,
        "strategy_indian_tax": strat.tax,
        "strategy_after_tax": strat.after_tax,
        "strategy_after_tax_cagr": (strat.after_tax / CAPITAL) ** (1 / years) - 1,
        "spy_pre_tax": pre.liquidation_value,
        "spy_after_tax": post.after_tax_wealth,
        "spy_after_tax_cagr": (post.after_tax_wealth / CAPITAL) ** (1 / years) - 1,
        "passed": strat.after_tax > post.after_tax_wealth,
        "short_term_sales": strat.short_term_sales,
        "long_term_sales": strat.long_term_sales,
    }


def main() -> int:
    current = parse_current((ROOT / "sp500_wiki.txt").read_text())
    changes, unread = parse_changes((ROOT / "sp500_hist_wiki.txt").read_text())
    membership = rebuild({c.symbol for c in current}, changes, SINCE, load_renames())
    spans = {yahoo_symbol(t): v for t, v in membership.intervals.items()}

    gspc = index_closes(load("^GSPC") or {}, end=LAST_DAY)
    days = sorted(d for d in gspc if d >= FIRST_DAY)
    day_set = set(days)
    tr = index_closes(load("^SP500TR") or {}, end=LAST_DAY)
    vix = index_closes(load("^VIX") or {}, end=LAST_DAY)

    digest = hashlib.sha256()
    stocks: list[StockData] = []
    excluded: dict[str, str] = {}
    for symbol in sorted(spans):
        payload = load(symbol)
        if payload is None:
            excluded[symbol] = "Yahoo has no data"
            continue
        digest.update(symbol.encode() + json.dumps(payload, sort_keys=True).encode())
        s = stock_data(symbol, payload, end=LAST_DAY)
        if s is None:
            excluded[symbol] = "no bars"
            continue
        keep = [i for i, d in enumerate(s.dates) if d in day_set]
        if not keep:
            excluded[symbol] = "no bars in the window"
            continue
        s = StockData(
            s.symbol,
            [s.dates[i] for i in keep],
            s.open[keep],
            s.high[keep],
            s.low[keep],
            s.close[keep],
            s.volume[keep],
            s.factor[keep],
            s.turnover[keep],
            s.eq_series[keep],
            {d: v for d, v in s.dividends.items() if d in day_set},
        )
        why = covers(s, spans[symbol])
        if why:
            excluded[symbol] = why
            continue
        stocks.append(s)
    for name in ("^GSPC", "^SP500TR", "^VIX", "SPY"):
        digest.update(json.dumps(load(name), sort_keys=True).encode())

    # Survivorship: member-days with data, of all member-days in the universe's years.
    member_days = covered = 0
    have = {s.symbol for s in stocks}
    for d in days:
        if d < SINCE:
            continue
        for symbol, sp in spans.items():
            if any((a is None or a <= d) and (b is None or d < b) for a, b in sp):
                member_days += 1
                covered += symbol in have

    inputs = MarketInputs(days, stocks, tr, gspc, vix, membership=spans)
    market = build_market(inputs, US_UNIVERSE)
    universe_size = market.universe.sum(axis=0)

    spy_payload = load("SPY")
    spy_stock = stock_data("SPY", spy_payload or {}, end=LAST_DAY, withholding_pct=0.0)
    assert spy_stock is not None
    irx = index_closes(json.loads((ROOT / "_IRX.json").read_bytes()), end=LAST_DAY)
    spy_days = [d for d in spy_stock.dates if d in day_set]
    idx = [spy_stock.dates.index(d) for d in spy_days]
    rate, last_rate = [], float("nan")
    for d in spy_days:
        last_rate = irx.get(d, last_rate)
        rate.append(last_rate)
    div = np.array([[spy_stock.dividends.get(d, 0.0) for d in spy_days]])
    spy = Prices(
        spy_days,
        ["SPY"],
        np.array([spy_stock.open[idx]]),
        np.array([spy_stock.close[idx]]),
        div,
        np.array(rate),
    )

    rules = PortfolioRules(capital=CAPITAL, cash_rate_pct=CASH_RATE)
    out: dict[str, Any] = {
        "label": "survivorship-biased: research only",
        "data_sha256": digest.hexdigest(),
        "days": [str(days[0]), str(days[-1])],
        "membership": {
            "since": str(SINCE),
            "tickers": len(spans),
            "unread_change_rows": unread,
            "checks": membership.checks,
            "members_by_year": {
                y: len(membership.members_on(date(y, 1, 15))) for y in range(2011, 2026)
            },
        },
        "coverage": {
            "stocks_used": len(stocks),
            "excluded": len(excluded),
            "excluded_examples": dict(list(excluded.items())[:40]),
            "member_days_with_data": covered / member_days if member_days else 0.0,
        },
        "universe_median": float(np.median(universe_size[universe_size > 0])),
        "exclusions": market.exclusions,
        "strategies": {},
    }
    for strategy in US_STRATEGIES:
        ev = evaluate(market, strategy, rules=rules, costs=US_ENGINE_COSTS)
        s = ev.summary
        oos = s["out_of_sample"]
        out["strategies"][strategy.version] = {
            "periods": s["periods"],
            "oos_trades": oos["trades"],
            "oos_curve": oos["curve"],
            "oos_benchmark_sp500_tr": oos["benchmark"],
            "yearly_returns": oos["yearly_returns"],
            "benchmark_yearly_returns": oos["benchmark_yearly_returns"],
            "by_regime": oos["by_regime"],
            "deflated_sharpe": oos["deflated_sharpe"],
            "gates": s["gates"],
            "confidence_rating": ((s.get("confidence") or {}).get("out_of_sample") or {}).get(
                "rating"
            ),
            "profile": oos["profile"],
            "holdout_internal": {
                "trades": s["holdout"]["trades"],
                "curve": s["holdout"]["curve"],
                "benchmark": s["holdout"]["benchmark"],
            },
            "exit_reasons": s["exit_reasons"],
            "skipped_entries": s["skipped_entries"],
            "gate_t": gate_t(ev, spy),
            "live_eligible_ignored": ev.live_eligible,
        }
        print(f"done {strategy.version}", file=sys.stderr, flush=True)
    json.dump(
        out,
        sys.stdout,
        indent=2,
        default=lambda o: asdict(o) if hasattr(o, "__dataclass_fields__") else str(o),
    )
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())

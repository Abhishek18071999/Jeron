"""The free-data study of momentum-us-v1 and low-vol-us-v1 through the engine and the
walk-forward (docs/plans/us-strategies-v1.md, amendment 1). Research only: the data is
survivorship-biased, so no result here can pass the gates. Never saved as a run.

Reads only what fetch.py cached in backend/data/us-study/ (data up to 2025-11-28).

    cd backend && PYTHONPATH=. uv run python ../docs/backtests/us-stocks-v1/scripts/run_study.py
"""

import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from app.backtest.costs_us import US_ENGINE_COSTS
from app.backtest.engine import PortfolioRules
from app.backtest.gate_t import after_tax_equity
from app.backtest.strategies_us import US_STRATEGIES
from app.backtest.us_free_data import SINCE, load_free_data
from app.backtest.us_rotation import Prices, StudySettings, hold_rule, simulate
from app.backtest.walkforward import Evaluation, evaluate

ROOT = Path(__file__).resolve().parents[4] / "backend" / "data" / "us-study"
CAPITAL = 100_000.0
CASH_RATE = 1.5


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
    data = load_free_data(ROOT)
    market, spy, membership = data.market, data.spy, data.membership
    universe_size = market.universe.sum(axis=0)

    rules = PortfolioRules(capital=CAPITAL, cash_rate_pct=CASH_RATE)
    out: dict[str, Any] = {
        "label": "survivorship-biased: research only",
        "data_sha256": data.digest,
        "days": [str(market.days[0]), str(market.days[-1])],
        "membership": {
            "since": str(SINCE),
            "tickers": len(data.spans),
            "unread_change_rows": data.unread_change_rows,
            "checks": membership.checks,
            "members_by_year": {
                y: len(membership.members_on(date(y, 1, 15))) for y in range(2011, 2026)
            },
        },
        "coverage": {
            "stocks_used": len(market.symbols),
            "excluded": len(data.excluded),
            "excluded_examples": dict(list(data.excluded.items())[:40]),
            "member_days_with_data": data.member_days_with_data,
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

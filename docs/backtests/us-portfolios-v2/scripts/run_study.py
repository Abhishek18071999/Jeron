"""momentum-us-v2 and low-vol-us-v2 (docs/plans/us-strategies-v2.md): fully invested
monthly portfolios against SPY, before and after Indian tax. Survivorship-biased
research only; never saved as a run. Reads the files cached by
docs/backtests/us-stocks-v1/scripts/fetch.py (data up to 2025-11-28).

    cd backend && PYTHONPATH=. uv run python ../docs/backtests/us-portfolios-v2/scripts/run_study.py
"""

import json
import sys
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path
from typing import Any

from app.backtest.us_free_data import load_free_data
from app.backtest.us_portfolio import (
    LOW_VOL_V2_BAND,
    MOMENTUM_V2_BAND,
    RankedPortfolio,
    low_vol_v2,
    market_prices,
    momentum_v2,
)
from app.backtest.us_rotation import (
    Prices,
    Result,
    StudySettings,
    first_sessions_of_month,
    hold_rule,
    period_return,
    simulate,
    stats,
)

ROOT = Path(__file__).resolve().parents[4] / "backend" / "data" / "us-study"
CAPITAL = 100_000.0
WINDOWS = {
    "main (v1 out-of-sample)": (date(2013, 11, 29), date(2024, 11, 27)),
    "final year": (date(2024, 11, 29), date(2025, 11, 28)),
}
YEARS = range(2014, 2026)


def bounds(p: Prices, first: date, last: date) -> tuple[int, int]:
    """The first rebalance (first session of a month) on or after `first`, and the last
    session on or before `last`."""
    months = first_sessions_of_month(p.days)
    i0 = next(i for i, d in enumerate(p.days) if d >= first and months[i])
    i1 = max(i for i, d in enumerate(p.days) if d <= last)
    return i0, i1


def cut(p: Prices, i0: int, i1: int) -> Prices:
    return Prices(
        p.days[i0 : i1 + 1],
        p.symbols,
        p.open[:, i0 : i1 + 1],
        p.close[:, i0 : i1 + 1],
        p.dividend[:, i0 : i1 + 1],
        p.cash_rate[i0 : i1 + 1],
    )


def summary(pre: Result, post: Result, cash_rate: Any) -> dict[str, Any]:
    st = asdict(stats(pre, cash_rate, CAPITAL))
    after = stats(post, cash_rate, CAPITAL)
    lt_gain = sum(s.gain for s in post.sales if s.long_term and s.gain > 0)
    all_gain = sum(s.gain for s in post.sales if s.gain > 0)
    return {
        "pre_tax": st,
        "after_tax_wealth": post.after_tax_wealth,
        "after_tax_cagr": after.after_tax_cagr,
        "indian_tax": post.tax_paid + post.final_tax,
        "us_tax_withheld": pre.withheld,
        "costs": pre.costs,
        "long_term_share_of_gains": lt_gain / all_gain if all_gain else 0.0,
        "yearly": {
            y: period_return(pre, date(y, 1, 1), date(y, 12, 31))
            for y in YEARS
            if pre.days[0] <= date(y, 12, 31) and pre.days[-1] >= date(y, 1, 1)
        },
    }


def main() -> int:
    data = load_free_data(ROOT)
    m = data.market
    stocks = market_prices(m, data.cash_rate)
    out: dict[str, Any] = {
        "label": "survivorship-biased: research only",
        "data_sha256": data.digest,
        "member_days_with_data": data.member_days_with_data,
        "windows": {},
    }
    for name, (first, last) in WINDOWS.items():
        i0, i1 = bounds(stocks, first, last)
        window = cut(stocks, i0, i1)
        s0, s1 = bounds(data.spy, stocks.days[i0], stocks.days[i1])
        spy = cut(data.spy, s0, s1)
        assert spy.days == window.days, "SPY and the market must share the window's days"
        runs: dict[str, Any] = {"days": [str(window.days[0]), str(window.days[-1])]}
        for version, make, band in (
            ("momentum-us-v2", momentum_v2, MOMENTUM_V2_BAND),
            ("low-vol-us-v2", low_vol_v2, LOW_VOL_V2_BAND),
        ):
            base = make(m)
            ranks = base.rank[:, i0 : i1 + 1]

            def fresh(base: RankedPortfolio = base, ranks: Any = ranks) -> RankedPortfolio:
                return replace(base, rank=ranks, held=set())

            settings = {"capital": CAPITAL, "band": band}
            pre = simulate(window, fresh(), 0, StudySettings(pay_indian_tax=False, **settings))
            post = simulate(window, fresh(), 0, StudySettings(pay_indian_tax=True, **settings))
            runs[version] = summary(pre, post, window.cash_rate)
            print(f"{name}: {version} done", file=sys.stderr, flush=True)
        hold = {"capital": CAPITAL, "allow_sells": False, "band": 0.0}
        rule = hold_rule({"SPY": 1.0})
        pre = simulate(spy, rule(spy), 0, StudySettings(pay_indian_tax=False, **hold))
        post = simulate(spy, rule(spy), 0, StudySettings(pay_indian_tax=True, **hold))
        runs["SPY, bought and held"] = summary(pre, post, spy.cash_rate)
        for version in ("momentum-us-v2", "low-vol-us-v2"):
            runs[version]["gate_t_passed"] = (
                runs[version]["after_tax_wealth"] > runs["SPY, bought and held"]["after_tax_wealth"]
            )
        out["windows"][name] = runs
    json.dump(out, sys.stdout, indent=2, default=str)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""multifactor-v1 (docs/plans/multifactor-v1.md): the point-in-time quality measures and
rank, the multi-factor rank, entries and exits."""

from dataclasses import replace
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from app.backtest.market import (
    _IST,
    multifactor_ranks,
    quality_facts,
    quality_measures,
    quality_ranks,
)
from app.backtest.strategies import MULTIFACTOR, STRATEGIES, Tier
from app.fundamentals.score import Quarter
from tests.backtest_helpers import market_of, one_stock_market

NAN = np.nan
ENDS = [
    date(2022, 3, 31),
    date(2022, 6, 30),
    date(2022, 9, 30),
    date(2022, 12, 31),
    date(2023, 3, 31),
    date(2023, 6, 30),
    date(2023, 9, 30),
    date(2023, 12, 31),
]


def quarter(end: date, filed: date, profit: float, **kw: object) -> Quarter:
    q = Quarter(
        period_end=end,
        disseminated_at=datetime(filed.year, filed.month, filed.day, 18, 0, tzinfo=_IST),
        consolidated=True,
        revenue=profit * 10,
        net_profit=profit,
        eps=profit / 100,
        finance_costs=10.0,
        depreciation=5.0,
        profit_before_tax=profit * 1.3,
        other_income=0.0,
        shares=100.0,
    )
    return replace(q, **kw)  # type: ignore[arg-type]


def company(last_filed: date, *, financial: bool = False) -> list[Quarter]:
    """Eight quarters, profit 100 a quarter in 2022 and 120 in 2023; the March 2023
    filing carries a balance sheet (equity 2,000, debt 500) and a year's operating cash
    flow of 400; the last one is published on `last_filed`."""
    out = []
    for i, end in enumerate(ENDS):
        filed = end + timedelta(days=40) if i < 7 else last_filed
        profit = 100.0 if end.year == 2022 else 120.0
        extra: dict[str, object] = {"financial": financial}
        if end == date(2023, 3, 31):
            extra |= {"equity": 2000.0, "debt": 500.0, "cash": 50.0, "ocf_ytd": 400.0}
        out.append(quarter(end, filed, profit, **extra))
    return out


def test_quality_facts():
    quarters = company(date(2024, 2, 10))
    profitability, safety, cash, growth = quality_facts(quarters, date(2024, 2, 10))
    # ROCE: (PBT 4 x 156 + interest 40) / (2,000 + 500).
    assert profitability == pytest.approx((4 * 156 + 40) / 2500)
    assert safety == pytest.approx(-0.25)
    # The year to March 2023: 100 + 100 + 100 + 120 of profit, 400 of cash.
    assert cash == pytest.approx(400 / 420)
    assert growth == pytest.approx(480 / 400 - 1)


def test_a_lender_has_roe_and_growth_only():
    quarters = company(date(2024, 2, 10), financial=True)
    profitability, safety, cash, growth = quality_facts(quarters, date(2024, 2, 10))
    assert profitability == pytest.approx(480 / 2000)
    assert np.isnan(safety) and np.isnan(cash)
    assert growth == pytest.approx(0.2)


def test_measures_are_used_only_after_publication():
    days = [date(2024, 2, 1) + timedelta(days=i) for i in range(30)]
    filed = days[9]
    out = quality_measures(days, ["A"], {"A": company(filed)})
    assert out is not None
    # Before the December filing (evening of day 9) seven quarters were known: ROCE but no
    # year-on-year growth. From the next session, eight: growth 20%.
    assert out[0, 0, 9] > 0
    assert np.isnan(out[3, 0, 9])
    assert out[3, 0, 10] == pytest.approx(0.2)
    assert quality_measures(days, ["A"], None) is None


def test_quality_rank_needs_profitability_and_one_more():
    universe = np.ones((3, 1), dtype=bool)
    measures = np.array(
        [
            [[0.30], [0.10], [NAN]],  # profitability
            [[-0.1], [-2.0], [0.0]],  # safety
            [[NAN], [NAN], [1.0]],  # cash conversion
            [[0.2], [0.1], [0.5]],  # growth
        ]
    )
    rank = quality_ranks(measures, universe)
    assert rank[0, 0] == 1.0 and rank[1, 0] == 0.0
    assert np.isnan(rank[2, 0])  # no profitability


def test_multifactor_rank_needs_momentum_and_quality():
    universe = np.ones((3, 1), dtype=bool)
    mom = np.array([[0.9], [0.2], [NAN]])
    quality = np.array([[0.8], [0.4], [1.0]])
    other = np.array([[0.5], [0.5], [0.5]])
    rank = multifactor_ranks(universe, mom, quality, other, other, other)
    assert rank is not None
    assert rank[0, 0] == 1.0 and rank[1, 0] == 0.0 and np.isnan(rank[2, 0])
    assert multifactor_ranks(universe, mom, None, None, other, other) is None


def test_entries_on_rebalance_days_above_the_200_day_ema_and_exits_below_07():
    flat = [(100.0, 101.0, 99.0, 100.0)] * 3
    m = market_of({"A": flat, "B": flat, "C": flat})
    m.days = [date(2024, 1, 31), date(2024, 2, 1), date(2024, 2, 2)]
    m.ema200 = np.array([[90.0] * 3, [110.0] * 3, [90.0] * 3])
    m.mf_rank = np.array([[0.95] * 3, [0.95] * 3, [0.5, 0.95, 0.95]])
    entries = MULTIFACTOR.entries(m, MULTIFACTOR.default)
    assert entries.tolist() == [
        [True, True, False],
        [False, False, False],  # below the 200-day EMA
        [False, True, False],
    ]
    exits = MULTIFACTOR.exits(m, MULTIFACTOR.default)
    assert exits is not None
    assert exits.when.tolist() == [[False] * 3, [False] * 3, [True, False, False]]


def test_multifactor_needs_the_results():
    m = one_stock_market([(100, 101, 99, 100)] * 3)
    with pytest.raises(ValueError, match="fundamentals-import"):
        MULTIFACTOR.entries(m, MULTIFACTOR.default)
    assert STRATEGIES["multifactor"].tier is Tier.INVEST
    assert len(MULTIFACTOR.grid) == 1

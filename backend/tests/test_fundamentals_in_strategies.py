"""fundamentals-in-strategies-v1 (docs/plans/fundamentals-in-strategies-v1.md): the
point-in-time results check, momentum-quality-v1 and earnings-drift-v1."""

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from app.backtest.market import (
    _IST,
    RESULTS_FRESH_DAYS,
    results_growth,
    year_on_year_growth,
)
from app.backtest.strategies import (
    EARNINGS_DRIFT,
    MOMENTUM,
    MOMENTUM_QUALITY,
    RESULTS_DRIFT,
    STRATEGIES,
    Tier,
)
from app.fundamentals.score import Quarter
from tests.backtest_helpers import market_of, one_stock_market

NAN = np.nan
DAYS = [date(2024, 1, 1) + timedelta(days=i) for i in range(60)]


def quarter(
    end: date, filed: date, profit: float, revenue: float = 1000.0, *, consolidated: bool = True
) -> Quarter:
    return Quarter(
        period_end=end,
        disseminated_at=datetime(filed.year, filed.month, filed.day, 18, 0, tzinfo=_IST),
        consolidated=consolidated,
        revenue=revenue,
        net_profit=profit,
        eps=profit / 100,
        finance_costs=0.0,
        depreciation=0.0,
        profit_before_tax=profit,
        other_income=0.0,
        shares=100.0,
    )


def history(profit_now: float, revenue_now: float, filed: date) -> list[Quarter]:
    """Five quarters to 2023-12-31; the year-earlier quarter (2022-12-31) made 100 on
    sales of 1,000."""
    old = date(2023, 6, 1)
    return [
        quarter(date(2022, 12, 31), old, 100.0),
        quarter(date(2023, 3, 31), old, 100.0),
        quarter(date(2023, 6, 30), date(2023, 8, 10), 100.0),
        quarter(date(2023, 9, 30), date(2023, 11, 10), 100.0),
        quarter(date(2023, 12, 31), filed, profit_now, revenue_now),
    ]


# The year-on-year test ------------------------------------------------------------


@pytest.mark.parametrize(
    ("profit", "revenue", "expected"),
    [
        (120.0, 1100.0, 1.0),  # both grew
        (120.0, 900.0, 0.0),  # profit up, sales down
        (90.0, 1100.0, 0.0),  # sales up, profit down
        (-5.0, 1100.0, 0.0),  # a loss is never growth
    ],
)
def test_growth_needs_profit_and_revenue_up_on_a_year_ago(profit, revenue, expected):
    assert year_on_year_growth(history(profit, revenue, DAYS[10])) == expected


def test_a_turnaround_from_a_loss_counts():
    quarters = history(50.0, 1100.0, DAYS[10])
    quarters[0] = quarter(date(2022, 12, 31), date(2023, 6, 1), -40.0)
    assert year_on_year_growth(quarters) == 1.0


def test_no_year_earlier_quarter_or_missing_numbers_is_unknown():
    assert year_on_year_growth(history(120.0, 1100.0, DAYS[10])[1:]) is None
    gap = history(120.0, 1100.0, DAYS[10])
    gap[0] = quarter(date(2022, 12, 31), date(2023, 6, 1), 100.0, revenue=None)  # type: ignore[arg-type]
    assert year_on_year_growth(gap) is None
    assert year_on_year_growth([]) is None


# Point in time --------------------------------------------------------------------


def test_the_check_is_used_only_after_publication_and_only_while_fresh():
    filed = DAYS[10]
    out = results_growth(DAYS, ["A"], {"A": history(120.0, 1100.0, filed)})
    assert out is not None
    # Published in the evening of day 10: unknown that day, used from day 11.
    assert np.all(np.isnan(out[0, :11]))
    fresh = [d for d in DAYS if filed < d <= filed + timedelta(days=RESULTS_FRESH_DAYS)]
    assert out[0, 11 : 11 + len(fresh)].tolist() == [1.0] * len(fresh)
    # Last season's results are not this season's surprise.
    assert np.all(np.isnan(out[0, 11 + len(fresh) :]))


def test_a_late_revision_of_an_older_quarter_is_not_fresh_results():
    filed = DAYS[10]
    rows = history(120.0, 1100.0, date(2023, 12, 20))
    # The September quarter re-filed on day 10: not the newest quarter.
    rows.append(quarter(date(2023, 9, 30), filed, 100.0))
    out = results_growth(DAYS, ["A"], {"A": rows})
    assert out is not None
    assert np.all(np.isnan(out[0]))


def test_no_results_loaded_is_none():
    assert results_growth(DAYS, ["A"], None) is None


# momentum-quality-v1 --------------------------------------------------------------


def test_momentum_quality_is_momentum_with_a_known_good_score():
    flat = [(100.0, 101.0, 99.0, 100.0)] * 3
    m = market_of({"A": flat, "B": flat, "C": flat, "D": flat})
    m.days = [date(2024, 1, 31), date(2024, 2, 1), date(2024, 2, 2)]
    m.mom_rank = np.full((4, 3), 0.95)
    m.mom_return = np.full((4, 3), 0.5)
    m.fund_score = np.array([[70.0] * 3, [59.0] * 3, [NAN] * 3, [60.0] * 3])
    params = MOMENTUM_QUALITY.default
    entries = MOMENTUM_QUALITY.entries(m, params)
    parent = MOMENTUM.entries(m, {"min_rank": 0.9, "stop_atr": 4.0})
    # Only on a month's first session (the first day counts), only where momentum-v1
    # buys, only with a known score of 60 or more.
    assert entries.tolist() == [
        [True, True, False],
        [False, False, False],
        [False, False, False],
        [True, True, False],
    ]
    assert not np.any(entries & ~parent)
    # momentum-v1's exit, unchanged.
    m.mom_rank[0, 1] = 0.5
    exits = MOMENTUM_QUALITY.exits(m, params)
    assert exits is not None
    assert exits.when[0].tolist() == [False, True, False]


def test_momentum_quality_needs_the_fundamentals():
    m = one_stock_market([(100, 101, 99, 100)] * 3)
    m.mom_rank = np.full((1, 3), 0.95)
    with pytest.raises(ValueError, match="fundamentals-import"):
        MOMENTUM_QUALITY.entries(m, MOMENTUM_QUALITY.default)


# earnings-drift-v1 ----------------------------------------------------------------


def test_earnings_drift_is_results_drift_where_the_numbers_grew():
    flat = [(100.0, 101.0, 99.0, 100.0)] * 2
    m = market_of({"A": flat, "B": flat, "C": flat})
    m.results_reaction = np.full((3, 2), 0.09)
    m.results_volume_ratio = np.full((3, 2), 3.0)
    m.results_growth = np.array([[1.0, 1.0], [0.0, 0.0], [NAN, NAN]])
    entries = EARNINGS_DRIFT.entries(m, EARNINGS_DRIFT.default)
    parent = RESULTS_DRIFT.entries(m, {"min_jump": 0.05, "stop_atr": 3.0})
    assert parent.all()
    assert entries.tolist() == [[True, True], [False, False], [False, False]]


def test_earnings_drift_needs_the_results():
    m = one_stock_market([(100, 101, 99, 100)] * 2)
    m.results_reaction = np.full((1, 2), 0.09)
    m.results_volume_ratio = np.full((1, 2), 3.0)
    with pytest.raises(ValueError, match="fundamentals-import"):
        EARNINGS_DRIFT.entries(m, EARNINGS_DRIFT.default)


def test_registered_with_one_grid_point_each():
    assert STRATEGIES["momentum-quality"].tier is Tier.INVEST
    assert STRATEGIES["earnings-drift"].tier is Tier.POSITIONAL
    for s in (MOMENTUM_QUALITY, EARNINGS_DRIFT):
        assert len(s.grid) == 1
        assert s.registered_on == date(2026, 12, 6)
        assert s.rules(s.default)

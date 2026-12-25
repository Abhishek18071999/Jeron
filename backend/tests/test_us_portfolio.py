"""The v2 US factor portfolios (app/backtest/us_portfolio.py)."""

import numpy as np
import pytest

from app.backtest.market import build_market
from app.backtest.us_portfolio import (
    LOW_VOL_V2_PLACES,
    MOMENTUM_V2_PLACES,
    RankedPortfolio,
    low_vol_v2,
    market_prices,
    momentum_v2,
)
from app.backtest.us_rotation import Prices
from tests.test_backtest_walkforward import synthetic_inputs

NAN = np.nan


def _prices(n_stocks: int, n_days: int) -> Prices:
    ones = np.ones((n_stocks, n_days))
    return Prices([], [f"S{i}" for i in range(n_stocks)], ones, ones, 0 * ones, np.zeros(n_days))


def test_keeps_holdings_that_still_pass_and_fills_free_places():
    rank = np.array(
        [
            [0.9, 0.55],  # held, still in the top half: kept
            [0.8, 0.40],  # held, fell below 0.50: sold
            [0.7, 0.95],  # the best new name
            [0.1, 0.60],
            [NAN, 0.99],  # out of the universe on day 0
        ]
    )
    rule = RankedPortfolio(rank, True, keep=0.5, places=2, weight=0.5)
    assert rule(_prices(5, 2), 0) == {0: 0.5, 1: 0.5}
    assert rule(_prices(5, 2), 1) == {0: 0.5, 4: 0.5}


def test_lower_is_better_for_the_calm_and_nan_never_passes():
    rank = np.array([[0.05, NAN], [0.20, 0.25], [0.50, 0.01]])
    rule = RankedPortfolio(rank, False, keep=0.30, places=2, weight=0.5)
    assert set(rule(_prices(3, 2), 0)) == {0, 1}
    # Stock 0 left the universe (NaN): sold; 1 still calm: kept; 2 fills the place.
    assert set(rule(_prices(3, 2), 1)) == {1, 2}


def test_never_more_than_the_places():
    rank = np.tile(np.linspace(0, 1, 10)[:, None], (1, 1))
    rule = RankedPortfolio(rank, True, keep=0.0, places=3, weight=1 / 3)
    assert sorted(rule(_prices(10, 1), 0)) == [7, 8, 9]


@pytest.fixture(scope="module")
def market():
    return build_market(synthetic_inputs(n_days=320, n_stocks=30))


def test_market_prices_carry_the_last_close_and_gross_up_dividends(market):
    m = market
    m.close[0, -5:] = NAN
    m.open[0, -5:] = NAN
    m.dividend[1, 300] = 0.75
    p = market_prices(m, np.full(len(m.days), 2.0))
    last = m.close[0, -6]
    assert p.close[0, -1] == last and p.open[0, -1] == last
    assert p.dividend[1, 300] == pytest.approx(1.0)
    assert not np.isnan(p.close[2]).any()


def test_the_v2_rules_read_the_market(market):
    mom = momentum_v2(market)
    calm = low_vol_v2(market)
    assert (mom.places, mom.weight, mom.keep) == (MOMENTUM_V2_PLACES, 0.05, 0.5)
    assert (calm.places, calm.weight, calm.keep) == (LOW_VOL_V2_PLACES, 0.02, 0.3)
    p = market_prices(market, np.zeros(len(market.days)))
    picks = mom(p, len(market.days) - 1)
    assert 0 < len(picks) <= MOMENTUM_V2_PLACES

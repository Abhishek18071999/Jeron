"""Gate T's after-tax equity on an engine run (app/backtest/gate_t.py), worked by hand."""

from datetime import date, timedelta

import numpy as np
import pytest

from app.backtest.engine import Fill, SimResult, Trade
from app.backtest.gate_t import after_tax_equity, realised_sales
from app.backtest.market import Regime

DAYS = [date(2020, 1, 1) + timedelta(days=i) for i in range(1000)]


def _trade(entry_day: int, exits: list[Fill], entry=100.0, shares=10.0, charges=1.0) -> Trade:
    t = Trade(
        s=0,
        symbol="A",
        variant="x",
        signal_day=entry_day - 1,
        entry_day=entry_day,
        entry=entry,
        stop0=90.0,
        t1=120.0,
        shares=shares,
        raw_shares=int(shares),
        entry_charges=charges,
        score=0.0,
        regime=Regime.BULL,
        risk_off=False,
    )
    t.exits = exits
    return t


def test_each_exit_fill_is_a_sale_with_its_share_of_entry_charges():
    t = _trade(10, [Fill(20, 110.0, 5.0, 1.0, "t1"), Fill(800, 130.0, 5.0, 1.0, "trail")])
    first, second = realised_sales(DAYS, [t], last=999)
    # 5 x (110 - 100) - 1 - half of the 1 entry charge.
    assert first.gain == pytest.approx(48.5) and not first.long_term
    # Sold 790 days after the buy: more than 24 months.
    assert second.gain == pytest.approx(148.5) and second.long_term
    # Fills after the window are not sales in it.
    assert len(realised_sales(DAYS, [t], last=500)) == 1


def test_after_tax_equity_taxes_sales_dividends_interest_and_what_is_held():
    t = _trade(10, [Fill(20, 110.0, 10.0, 1.0, "t1")])  # +98 short-term
    equity = np.full(100, 100_000.0)
    # Equity at the end: 98 realised + 75 net dividends + 10 interest + 100 unrealised.
    equity[-1] = 100_000.0 + 98 + 75 + 10 + 100
    sim = SimResult(
        start=0,
        end=99,
        equity=equity,
        trades=[t],
        skipped=[],
        brake_events=[],
        dividends=[(30, 75.0)],
        interest=[(40, 10.0)],
    )
    r = after_tax_equity(DAYS, sim, first=1, last=99, capital=100_000.0)
    # 30% of (98 + 100 held, taxed as if sold) + 5% top-up on the 100 gross dividend
    # + 30% of the interest.
    assert r.tax == pytest.approx(0.3 * 198 + 5 + 3)
    assert r.after_tax == pytest.approx(equity[-1] - r.tax)
    assert (r.short_term_sales, r.long_term_sales) == (1, 0)

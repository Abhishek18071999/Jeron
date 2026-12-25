"""The US fund-rotation study simulator (app/backtest/us_rotation.py), on small made-up
price series where each answer can be worked out by hand."""

from datetime import date, timedelta

import numpy as np
import pytest

from app.backtest.costs_us import UsCostModel
from app.backtest.us_rotation import (
    Prices,
    StudySettings,
    first_sessions_of_month,
    hold_rule,
    period_return,
    sector_trend_rule,
    simulate,
)

# No commission or fees, so sums are easy to check.
FREE = UsCostModel(
    per_share=0.0,
    min_per_order=0.0,
    sec_fee=((date(2000, 1, 1), 0.0),),
    finra_taf=((date(2000, 1, 1), 0.0, 0.0),),
)


def _days(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _prices(closes: dict[str, list[float]], start=date(2020, 1, 1), rate=0.0, dividends=None):
    n = len(next(iter(closes.values())))
    days = _days(start, n)
    close = np.array([closes[s] for s in closes], dtype=float)
    div = np.zeros_like(close)
    for (sym, t), amount in (dividends or {}).items():
        div[list(closes).index(sym), t] = amount
    return Prices(days, list(closes), close.copy(), close, div, np.full(n, rate))


def _no_tax(**kw):
    return StudySettings(costs=FREE, slippage_pct=0.0, pay_indian_tax=False, **kw)


def test_first_sessions_of_month():
    days = [date(2020, 1, 30), date(2020, 1, 31), date(2020, 2, 3), date(2020, 2, 4)]
    assert first_sessions_of_month(days) == [True, False, True, False]


def test_total_return_index_reinvests_dividends():
    p = _prices({"A": [100.0, 100.0, 99.0]}, dividends={("A", 2): 1.0})
    assert p.total_return_index()[0].tolist() == pytest.approx([1.0, 1.0, 1.0])


def test_buy_and_hold_fills_whole_shares_at_the_next_open():
    p = _prices({"A": [100.0, 100.0, 110.0]})
    r = simulate(p, hold_rule({"A": 1.0})(p), 0, _no_tax(capital=1_050.0, band=0.0))
    buy, sale = r.trades  # the sale is the liquidation at the last close
    assert (buy.day, buy.shares, buy.price) == (p.days[1], 10, 100.0)
    assert (sale.side, sale.day, sale.price) == ("sell", p.days[-1], 110.0)
    # 10 shares at 110 plus 50 cash; sold at the last close.
    assert r.equity[-1] == pytest.approx(1_150.0)
    assert r.liquidation_value == pytest.approx(1_150.0)


def test_slippage_and_commission_are_paid():
    p = _prices({"A": [100.0] * 3})
    s = StudySettings(capital=10_000.0, slippage_pct=0.05, pay_indian_tax=False, band=0.0)
    r = simulate(p, hold_rule({"A": 1.0})(p), 0, s)
    buy = r.trades[0]
    assert buy.price == pytest.approx(100.05)
    assert buy.charges == pytest.approx(1.00)  # 99 shares x $0.005, raised to the $1 minimum
    assert r.costs > 0


def test_dividends_net_of_us_tax_go_to_shares_held_at_the_last_close():
    # Bought at day 1's open; ex-dividend on day 1 itself: no dividend for those shares.
    p = _prices({"A": [100.0] * 4}, dividends={("A", 1): 2.0, ("A", 3): 2.0})
    r = simulate(p, hold_rule({"A": 1.0})(p), 0, _no_tax(capital=1_000.0, band=0.0))
    assert r.dividends_gross == [(p.days[3], 20.0)]
    assert r.withheld == pytest.approx(5.0)
    assert r.liquidation_value == pytest.approx(1_015.0)


def test_cash_earns_the_t_bill_rate():
    p = _prices({"A": [100.0] * 2}, rate=3.65)
    r = simulate(p, lambda p, t: {}, 0, _no_tax(capital=1_000.0))
    days = (p.days[1] - p.days[0]).days
    assert r.liquidation_value == pytest.approx(1_000.0 * (1 + 0.0365 * days / 365))


def _trend_market():
    """Six funds over 300 sessions: F1 > F2 > F3 > F4 > F5 by steady rise. F6 rose far
    more over the year, then fell 55% in the last 15 sessions: still among the best
    four by score, but below its 200-session average."""
    n = 300
    t = np.arange(n)
    closes = {f"F{k}": list(100 * (1 + 0.0004 * (6 - k)) ** t) for k in range(1, 6)}
    f6 = 100 * 1.008**t
    f6[-15:] = f6[-16] * 0.45
    closes["F6"] = list(f6)
    return _prices(closes)


def test_sector_trend_picks_the_best_four_above_their_average():
    p = _trend_market()
    last = len(p.days) - 1
    tr = p.total_return_index()
    score = {
        p.symbols[i]: np.mean([tr[i, last] / tr[i, last - k] - 1 for k in (63, 126, 252)])
        for i in range(len(p.symbols))
    }
    top4 = sorted(score, key=score.get, reverse=True)[:4]
    assert "F6" in top4  # the case under test: a top-four fund below its average
    assert p.close[5, last] < p.close[5, last - 199 : last + 1].mean()

    picked = sector_trend_rule([f"F{k}" for k in range(1, 7)])(p)(p, last)
    # F6 is left out and its slot stays cash: F4, fifth by score, does not replace it.
    assert sorted(p.symbols[i] for i in picked) == ["F1", "F2", "F3"]
    assert all(w == 0.25 for w in picked.values())


def test_sector_trend_needs_252_sessions_of_history():
    p = _trend_market()
    rule = sector_trend_rule(["F1"])(p)
    assert rule(p, 251) == {}
    assert rule(p, 252) != {}


def test_short_term_gain_is_taxed_at_the_slab_at_the_year_end():
    # Bought in January 2020, the price doubles; sold on 1 April (a new financial
    # year starts): the tax on the 2019 year's gain is paid then.
    days = _days(date(2020, 1, 1), 80)
    i_apr = days.index(date(2020, 4, 1))
    close = [100.0] * 5 + [200.0] * 75
    p = _prices({"A": close})
    sells_in_march = {0: {0: 1.0}}

    def rule(prices, t):
        return sells_in_march.get(t, {})

    s = StudySettings(capital=1_000.0, costs=FREE, slippage_pct=0.0, band=0.0)
    r = simulate(p, rule, 0, s)
    # The rule asks for nothing at the first rebalance of February and March: sold then.
    (sale,) = [x for x in r.sales if x.sell_date < date(2020, 4, 1)]
    assert sale.gain == pytest.approx(1_000.0) and not sale.long_term
    assert r.tax_paid == pytest.approx(300.0)
    assert p.days[i_apr] == date(2020, 4, 1)
    assert r.after_tax_wealth == pytest.approx(1_700.0)


def test_final_tax_on_liquidation_long_term_after_24_months():
    days = _days(date(2020, 1, 1), 560)
    close = [100.0] * 5 + [200.0] * 555
    p = _prices({"A": close})
    s = StudySettings(capital=1_000.0, costs=FREE, slippage_pct=0.0, band=0.0, allow_sells=False)
    r = simulate(p, hold_rule({"A": 1.0})(p), 0, s)
    assert days[-1] > date(2022, 1, 3)
    (sale,) = r.sales
    assert sale.long_term and sale.gain == pytest.approx(1_000.0)
    assert r.final_tax == pytest.approx(125.0)
    assert r.after_tax_wealth == pytest.approx(1_875.0)


def test_tax_is_raised_by_selling_when_fully_invested():
    # Interest-free; dividends in 2019's year are taxed in April 2020 with no cash.
    p = _prices({"A": [100.0] * 80}, dividends={("A", 3): 10.0})
    s = StudySettings(capital=1_000.0, costs=FREE, slippage_pct=0.0, band=0.0, allow_sells=False)
    r = simulate(p, hold_rule({"A": 1.0})(p), 0, s)
    # 100 gross dividend: 25 withheld, 5 more due in India, paid from the 75 cash
    # (reinvested monthly as whole shares, so a little cash remains or a share is sold).
    assert r.tax_paid == pytest.approx(5.0)


def test_period_return():
    p = _prices({"A": [100.0, 100.0, 110.0, 121.0]})
    r = simulate(p, hold_rule({"A": 1.0})(p), 0, _no_tax(capital=1_000.0, band=0.0))
    assert period_return(r, p.days[2], p.days[3]) == pytest.approx(0.21)
    assert period_return(r, date(2030, 1, 1), date(2030, 2, 1)) is None
    # A period starting before the run is measured from the run's first close.
    assert period_return(r, date(2019, 1, 1), p.days[3]) == pytest.approx(0.21)
    assert period_return(r, date(2019, 1, 1), date(2019, 6, 1)) is None

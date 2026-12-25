"""The US cost model and the Indian tax on US shares (app/backtest/costs_us.py)."""

from datetime import date

import pytest

from app.backtest.costs_us import (
    SEC_FEE,
    UsCostModel,
    UsSale,
    UsShareTaxRules,
    dividend_withheld,
    estimate_us_share_tax,
    in_force,
    long_term_from,
)

COSTS = UsCostModel()


def test_commission_per_share_with_minimum_and_cap():
    # 100 shares at $50: $0.50 by the share, raised to the $1.00 minimum.
    assert COSTS.commission(5_000, 100) == pytest.approx(1.00)
    # 1,000 shares at $50: $5.00.
    assert COSTS.commission(50_000, 1_000) == pytest.approx(5.00)
    # 10,000 shares at $0.20 ($2,000): $50 by the share, capped at 1% of value, $20.
    assert COSTS.commission(2_000, 10_000) == pytest.approx(20.00)
    assert COSTS.commission(0, 0) == 0.0


def test_buys_pay_commission_only():
    c = COSTS.charges(50_000, "buy", shares=1_000, day=date(2026, 6, 1))
    assert (c.sec_fee, c.taf) == (0.0, 0.0)
    assert c.total == pytest.approx(5.00)


def test_sales_pay_the_sec_fee_in_force_on_the_trade_date():
    # $1,000,000 sold: $0.00 between 14 May 2025 and 3 April 2026, $20.60 from 4 April.
    before = COSTS.charges(1_000_000, "sell", shares=10_000, day=date(2026, 4, 3))
    after = COSTS.charges(1_000_000, "sell", shares=10_000, day=date(2026, 4, 4))
    assert before.sec_fee == 0.0
    assert after.sec_fee == pytest.approx(20.60)
    assert COSTS.charges(1_000_000, "sell", shares=10_000, day=date(2024, 6, 3)).sec_fee == (
        pytest.approx(27.80)
    )


def test_finra_taf_per_share_and_capped():
    c = COSTS.charges(100_000, "sell", shares=1_000, day=date(2026, 6, 1))
    assert c.taf == pytest.approx(0.195)
    big = COSTS.charges(10_000_000, "sell", shares=1_000_000, day=date(2026, 6, 1))
    assert big.taf == pytest.approx(9.79)
    old = COSTS.charges(100_000, "sell", shares=1_000, day=date(2024, 6, 3))
    assert old.taf == pytest.approx(0.166)


def test_days_before_the_first_entry_use_it_and_say_so():
    starts = [start for start, _ in SEC_FEE]
    assert in_force(starts, date(2010, 1, 4)) == (0, True)
    assert in_force(starts, date(2025, 5, 14)) == (2, False)


def test_slippage_by_dollar_volume():
    assert COSTS.slippage_pct(1e9) == 0.02
    assert COSTS.slippage_pct(150e6) == 0.05
    assert COSTS.slippage_pct(25e6) == 0.10
    assert COSTS.slippage_pct(1e6) == 0.25


# --- Indian tax on US shares -----------------------------------------------------------


def test_long_term_is_more_than_24_months_by_the_calendar():
    assert long_term_from(date(2024, 3, 15)) == date(2026, 3, 16)
    # 29 February: the anniversary is taken as 1 March, never earlier.
    assert long_term_from(date(2024, 2, 29)) == date(2026, 3, 2)
    assert long_term_from(date(2024, 12, 31)) == date(2027, 1, 1)


def test_short_term_at_slab_long_term_at_12_5_no_exemption():
    est = estimate_us_share_tax(
        [
            UsSale(date(2025, 6, 1), 10_000, long_term=False),
            UsSale(date(2025, 7, 1), 10_000, long_term=True),
        ]
    )
    (year,) = est.years
    assert year.year == 2025
    # 30% of 10,000 + 12.5% of 10,000: no ₹1.25 lakh-style exemption.
    assert year.tax == pytest.approx(3_000 + 1_250)


def test_losses_offset_then_carry_forward():
    est = estimate_us_share_tax(
        [
            UsSale(date(2025, 6, 1), -4_000, long_term=False),
            UsSale(date(2025, 7, 1), 3_000, long_term=True),  # short-term loss offsets it
            UsSale(date(2026, 6, 1), 2_000, long_term=False),  # next year: 1,000 carried
        ]
    )
    first, second = est.years
    assert first.tax == 0.0 and first.loss_carried == pytest.approx(1_000)
    assert second.tax == pytest.approx(0.3 * 1_000)


def test_long_term_losses_only_offset_long_term_gains():
    est = estimate_us_share_tax(
        [
            UsSale(date(2025, 6, 1), -5_000, long_term=True),
            UsSale(date(2025, 7, 1), 5_000, long_term=False),
        ]
    )
    assert est.total == pytest.approx(1_500)
    assert est.years[0].loss_carried == pytest.approx(5_000)


def test_dividends_pay_the_slab_less_the_us_tax_withheld():
    assert dividend_withheld(1_000) == pytest.approx(250)
    est = estimate_us_share_tax([], dividends=[(date(2025, 9, 1), 1_000)])
    # 30% Indian tax, less the 25% credit: 5% more to pay in India.
    assert est.total == pytest.approx(50)
    # A slab below the US rate: no Indian tax, and the credit is not refunded.
    low = estimate_us_share_tax(
        [], dividends=[(date(2025, 9, 1), 1_000)], rules=UsShareTaxRules(slab_pct=20)
    )
    assert low.total == 0.0


def test_interest_at_slab_and_financial_years():
    est = estimate_us_share_tax([], interest=[(date(2026, 3, 31), 100), (date(2026, 4, 1), 100)])
    assert [y.year for y in est.years] == [2025, 2026]
    assert est.total == pytest.approx(60)

# ruff: noqa: E501 - the files as NSE publishes them
"""delivery-v1 (docs/plans/delivery-v1.md): the delivery files, the delivered-volume
ratio and accumulation-v1."""

from datetime import date

import numpy as np
import pytest

from app.backtest.market import (
    DELIVERY_LONG,
    DELIVERY_SHORT,
    Regime,
    delivery_ratios,
    delivery_shares,
)
from app.backtest.strategies import ACCUMULATION, STRATEGIES, Tier
from app.data.delivery import (
    DeliveryFormatError,
    full_bhavcopy_url,
    mto_url,
    parse_delivery,
)
from tests.backtest_helpers import market_of, one_stock_market

DAY = date(2024, 12, 6)

MTO = b"""Security Wise Delivery Position - Compulsory Rolling Settlement
10,MTO,06122024,1234567,0002345
Trade Date <06-DEC-2024>,Settlement Type <N>,Settlement No <2024234>,Settlement Date <10-DEC-2024>
Record Type,Sr No,Name of Security,Type,Quantity Traded,Deliverable Quantity(gross across client level),% of Deliverable Quantity to Traded Quantity
20,1,20MICRONS,EQ,51345,30120,58.66
20,2,RELIANCE,EQ,9876543,4938271,50.00
20,3,SOMEBOND,N1,100,100,100.00
20,4,BROKEN,EQ,100,250,250.00
20,5,TFTCO,BE,2000,2000,100.00
"""

FULL = b"""SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER
RELIANCE, EQ, 06-Dec-2024, 1300.00, 1301.00, 1310.00, 1295.00, 1305.00, 1306.00, 1303.50, 9876543, 128745.20, 250000, 4938271, 50.00
NIFTYBEES, EQ, 06-Dec-2024, 270.00, 270.00, 271.00, 269.00, 270.50, 270.40, 270.20, 500, 1.35, 20, -, -
"""


def test_mto_file():
    rows = parse_delivery(MTO, DAY)
    assert [(r.symbol, r.series, r.traded, r.deliverable) for r in rows] == [
        ("20MICRONS", "EQ", 51345, 30120),
        ("RELIANCE", "EQ", 9876543, 4938271),
        ("TFTCO", "BE", 2000, 2000),  # bonds dropped, a broken row dropped
    ]


def test_full_bhavcopy_file():
    rows = parse_delivery(FULL, DAY)
    # A row with no delivery ('-') is skipped.
    assert [(r.symbol, r.traded, r.deliverable) for r in rows] == [("RELIANCE", 9876543, 4938271)]


def test_a_file_for_another_day_is_refused():
    with pytest.raises(DeliveryFormatError):
        parse_delivery(MTO, date(2024, 12, 5))
    with pytest.raises(DeliveryFormatError):
        parse_delivery(FULL, date(2024, 12, 5))
    with pytest.raises(DeliveryFormatError):
        parse_delivery(b"<html>Access Denied</html>", DAY)


def test_urls():
    assert mto_url(DAY).endswith("/archives/equities/mto/MTO_06122024.DAT")
    assert full_bhavcopy_url(DAY).endswith("/products/content/sec_bhavdata_full_06122024.csv")


def test_shares_are_placed_on_their_days():
    days = [date(2024, 1, d) for d in (1, 2, 3)]
    out = delivery_shares(days, ["A", "B"], {"A": {days[1]: 0.4, date(2023, 1, 1): 0.9}})
    assert out is not None
    assert np.isnan(out[0, 0]) and out[0, 1] == 0.4 and np.all(np.isnan(out[1]))
    assert delivery_shares(days, ["A"], None) is None


def test_the_ratio_uses_only_the_past_and_survives_a_split():
    n = DELIVERY_LONG + DELIVERY_SHORT + 10
    pct = np.full((1, n), 0.5)
    volume = np.full((1, n), 1000.0)
    # Delivered volume doubles over the last 20 sessions.
    pct[0, -DELIVERY_SHORT:] = 1.0
    ratio = delivery_ratios(pct, volume)
    assert np.all(np.isnan(ratio[0, : DELIVERY_LONG - 1]))
    assert ratio[0, DELIVERY_LONG - 1] == pytest.approx(1.0)
    long_mean = (0.5 * (DELIVERY_LONG - DELIVERY_SHORT) + 1.0 * DELIVERY_SHORT) / DELIVERY_LONG
    assert ratio[0, -1] == pytest.approx(1.0 / long_mean)
    # A change in the future never moves an earlier day.
    later = pct.copy()
    later[0, -1] = 0.0
    assert np.array_equal(delivery_ratios(later, volume)[0, :-1], ratio[0, :-1], equal_nan=True)
    # The volume is split-adjusted, so a 1:2 split (adjusted volume unchanged) is no signal.
    assert delivery_ratios(np.full((1, n), 0.5), volume)[0, -1] == pytest.approx(1.0)


def test_too_few_known_days_is_unknown():
    n = DELIVERY_LONG
    pct = np.full((1, n), np.nan)
    pct[0, -10:] = 0.5
    assert np.isnan(delivery_ratios(pct, np.full((1, n), 1000.0))[0, -1])


def test_accumulation_needs_every_condition():
    flat = [(100.0, 101.0, 99.0, 100.0)]
    m = market_of({"A": flat, "B": flat, "C": flat, "D": flat})
    m.prior_high_50 = np.array([[95.0], [95.0], [105.0], [95.0]])
    m.ema50 = np.full((4, 1), 90.0)
    m.ema200 = np.full((4, 1), 80.0)
    m.delivery_ratio = np.array([[1.6], [1.2], [2.0], [np.nan]])
    m.delivery_pct = np.full((4, 1), 0.6)
    entries = ACCUMULATION.entries(m, ACCUMULATION.default)
    # B: delivery not high enough; C: no breakout; D: delivery unknown.
    assert entries[:, 0].tolist() == [True, False, False, False]
    m.regime = [Regime.BEAR]
    assert not ACCUMULATION.entries(m, ACCUMULATION.default).any()


def test_accumulation_needs_the_delivery_data():
    m = one_stock_market([(100, 101, 99, 100)] * 2)
    with pytest.raises(ValueError, match="delivery"):
        ACCUMULATION.entries(m, ACCUMULATION.default)
    assert STRATEGIES["accumulation"].tier is Tier.POSITIONAL
    assert len(ACCUMULATION.grid) == 1

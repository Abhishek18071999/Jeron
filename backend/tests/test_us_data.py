"""US free data (decision 0021): S&P 500 membership from Wikipedia, Yahoo bars as
`StockData`, the market builder's membership rule, the US strategies and engine costs."""

from datetime import UTC, date, datetime

import numpy as np
import pytest

from app.backtest.costs_us import US_ENGINE_COSTS
from app.backtest.market import build_market
from app.backtest.strategies import STRATEGIES, rebalance_days
from app.backtest.strategies_us import (
    LOW_VOL_US,
    MOMENTUM_US,
    US_STRATEGIES,
    most_traded_vol_rank,
)
from app.data.us.sp500 import (
    Change,
    load_renames,
    parse_changes,
    parse_current,
    rebuild,
    table_rows,
    yahoo_symbol,
)
from app.data.us.yahoo_bars import index_closes, stock_data
from tests.test_backtest_walkforward import synthetic_inputs as synthetic_market_inputs

CURRENT = """intro
{| class="wikitable sortable" id="constituents"
|-
! Symbol !! Security !! Sector !! Sub-Industry !! HQ !! Date added !! CIK !! Founded
|-
|| {{NyseSymbol|MMM}}
|| [[3M]]
|| Industrials
|| Conglomerates
|| [[Saint Paul, Minnesota]]
|| 1957-03-04
|| 0000066740
|| 1902
|-
|| {{NyseSymbol|BRK.B}} <!-- DO NOT CHANGE THIS TICKER -->
|| [[Berkshire Hathaway]]
|| Financials
|| Insurance
|| [[Omaha, Nebraska]]
|| 1976-06-30
|| 0001067983
|| 1839
|-
|| {{BZX link|CBOE}}
|| [[Cboe Global Markets|Cboe]]
|| Financials
|| Exchanges
|| Chicago
|| 2017-03-01
|| 0001374310
|| 1973
|}
"""

CHANGES = """{| class="wikitable sortable" id="changes"
|-
! Effective Date !! colspan="2" | Added !! colspan="2" | Removed !! Reason !! Refs
|-
! Ticker || Security || Ticker || Security
|-
|March 1, 2017
|CBOE
|[[Cboe Global Markets]]
|PBI
|[[Pitney Bowes]]
|Market cap.
|<ref name="x">{{Cite web |title=A |url=https://example.com}}</ref>
|-
|| December 23, 2013
|| FB
|| [[Facebook]]
|| TER
|| [[Teradyne]]
|| Market cap.
|| <ref name=x/>
|-
|| June 1, 2012
||
||
|| OLD
|| [[Old Corp]]
|| Acquired.
|| <ref name=x/>
|-
|| not a date
|| ZZZ
|}
"""


def test_tables_are_read_cell_by_cell():
    rows = table_rows(CURRENT, "constituents")
    assert rows[0][:3] == ["MMM", "3M", "Industrials"]
    with pytest.raises(ValueError):
        table_rows(CURRENT, "missing")


def test_current_members_from_their_templates():
    current = parse_current(CURRENT)
    assert [c.symbol for c in current] == ["MMM", "BRK.B", "CBOE"]
    assert current[2].name == "Cboe" and current[0].added == date(1957, 3, 4)


def test_changes_with_empty_cells_and_unreadable_rows():
    changes, unread = parse_changes(CHANGES)
    assert changes == [
        Change(date(2017, 3, 1), "CBOE", "PBI"),
        Change(date(2013, 12, 23), "FB", "TER"),
        Change(date(2012, 6, 1), None, "OLD"),
    ]
    assert unread == 1


def test_membership_walks_back_from_today():
    changes, _ = parse_changes(CHANGES)
    m = rebuild({"MMM", "CBOE", "META"}, changes, date(2011, 1, 1), {"FB": "META"})
    assert m.intervals["CBOE"] == [(date(2017, 3, 1), None)]
    assert m.intervals["PBI"] == [(None, date(2017, 3, 1))]
    # FB is followed to META: a member from its 2013 addition, not before.
    assert m.intervals["META"] == [(date(2013, 12, 23), None)]
    assert m.intervals["OLD"] == [(None, date(2012, 6, 1))]
    assert m.members_on(date(2012, 5, 31)) == {"MMM", "PBI", "TER", "OLD"}
    assert m.members_on(date(2017, 3, 1)) == {"MMM", "CBOE", "META"}
    assert m.checks == []


def test_membership_reports_what_does_not_add_up():
    changes = [Change(date(2015, 1, 5), "NEW", None), Change(date(2014, 1, 6), None, "MMM")]
    m = rebuild({"MMM"}, changes, date(2011, 1, 1))
    assert m.checks == [
        "2015-01-05: NEW added but not a member after it",
        "2014-01-06: MMM removed but already a member before",
    ]


def test_changes_before_since_are_not_used():
    changes = [Change(date(2010, 6, 1), "MMM", "OLD")]
    m = rebuild({"MMM"}, changes, date(2011, 1, 1))
    assert m.intervals == {"MMM": [(None, None)]}


def test_shipped_renames_and_yahoo_symbols():
    renames = load_renames()
    assert renames["FB"] == "META" and renames["DLPH"] == "APTV"
    assert yahoo_symbol("BRK.B") == "BRK-B"


# --- Yahoo bars -------------------------------------------------------------------------


def _ts(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, 14, 30, tzinfo=UTC).timestamp())


def _payload():
    days = [date(2020, 8, 27), date(2020, 8, 28), date(2020, 8, 31), date(2020, 9, 1)]
    return {
        "chart": {
            "result": [
                {
                    "meta": {"gmtoffset": -14400},
                    "timestamp": [_ts(d) for d in days],
                    "indicators": {
                        "quote": [
                            {
                                "open": [124.0, 125.0, 127.0, None],
                                "high": [126.0, 126.0, 131.0, 134.0],
                                "low": [123.0, 124.0, 126.0, 129.0],
                                "close": [125.0, 124.8, 129.0, 134.0],
                                "volume": [100.0, 200.0, 300.0, 400.0],
                            }
                        ]
                    },
                    "events": {
                        "splits": {
                            "1": {"date": _ts(date(2020, 8, 31)), "numerator": 4, "denominator": 1}
                        },
                        "dividends": {"2": {"date": _ts(date(2020, 8, 27)), "amount": 0.205}},
                    },
                }
            ]
        }
    }


def test_yahoo_bars_with_a_split_and_a_dividend():
    s = stock_data("AAPL", _payload())
    assert s is not None
    # The day with no open is dropped.
    assert s.dates == [date(2020, 8, 27), date(2020, 8, 28), date(2020, 8, 31)]
    # Raw = adjusted / factor: before the 4-for-1 split, raw prices were 4x.
    assert s.factor.tolist() == [0.25, 0.25, 1.0]
    assert s.close[1] / s.factor[1] == pytest.approx(499.2)
    # The dividend raw per share, net of the 25% US tax withheld: 0.205 x 4 x 0.75.
    assert s.dividends == {date(2020, 8, 27): pytest.approx(0.615)}
    assert s.turnover.tolist() == [12_500.0, 24_960.0, 38_700.0]


def test_yahoo_bars_end_and_empty():
    s = stock_data("AAPL", _payload(), end=date(2020, 8, 28))
    assert s is not None and s.dates[-1] == date(2020, 8, 28)
    assert stock_data("X", {"chart": {"result": []}}) is None
    assert index_closes(_payload(), end=date(2020, 8, 28)) == {
        date(2020, 8, 27): 125.0,
        date(2020, 8, 28): 124.8,
    }


# --- The membership rule, the US strategies, the engine costs ---------------------------


def test_india_markets_have_no_membership_rule():
    m = build_market(synthetic_market_inputs(n_days=300, n_stocks=3))
    assert "not_member" not in m.exclusions


def test_only_members_are_in_the_universe():
    inputs = synthetic_market_inputs(n_days=300, n_stocks=3)
    joined = inputs.days[250]
    inputs.membership = {"S00": [(None, None)], "S01": [(joined, None)]}
    m = build_market(inputs)
    assert m.universe[0, 260] and m.universe[1, 260] and not m.universe[2, 260]
    assert not m.universe[1, 249]
    assert m.exclusions["not_member"] > 0


def test_us_strategies_are_not_india_s():
    assert {s.version for s in US_STRATEGIES} == {
        "momentum-us-v1",
        "low-vol-us-v1",
        "earnings-drift-us-v1",
        "quality-momentum-us-v1",
    }
    assert not {s.version for s in STRATEGIES.values()} & {s.version for s in US_STRATEGIES}
    assert all(len(s.grid) == 1 for s in US_STRATEGIES)  # one grid point each


def test_momentum_us_buys_no_leaders_while_risk_off():
    m = build_market(synthetic_market_inputs(n_days=300, n_stocks=3))
    m.mom_rank = np.full(m.close.shape, 0.95)
    first = np.flatnonzero(rebalance_days(m)[0])
    m.risk_off = np.zeros(len(m.days), dtype=bool)
    m.risk_off[first[-1]] = True
    entries = MOMENTUM_US.condition(m, MOMENTUM_US.default)
    assert entries[:, first[-2]].all() and not entries[:, first[-1]].any()
    m.mom_rank[1] = 0.7
    exits = MOMENTUM_US.exit_condition(m, MOMENTUM_US.default)  # type: ignore[misc]
    assert exits[1, first[-1]] and not exits[0, first[-1]]


def test_low_vol_us_ranks_only_the_most_traded():
    m = build_market(synthetic_market_inputs(n_days=300, n_stocks=3))
    t = 280
    m.universe[:, t] = True
    m.volatility = np.full(m.close.shape, np.nan)
    m.volatility[:, t] = [0.01, 0.02, 0.03]
    m.median_turnover[:, t] = [10.0, 30.0, 20.0]
    rank = most_traded_vol_rank(m, top=2)
    # S00 is the calmest but the least traded: not ranked.
    assert np.isnan(rank[0, t]) and rank[1, t] == 0.0 and rank[2, t] == 1.0
    assert LOW_VOL_US.default == {"stop_atr": 4.0}


def test_us_engine_costs():
    c = US_ENGINE_COSTS.charges(10_000, "buy")
    assert c.brokerage == pytest.approx(1.00)  # 0.01% is $1, the minimum
    assert c.total == pytest.approx(1.12)
    assert US_ENGINE_COSTS.charges(100_000, "sell").total == pytest.approx(11.2)
    assert (c.stt, c.stamp, c.gst, c.dp) == (0.0, 0.0, 0.0, 0.0)
    assert US_ENGINE_COSTS.slippage_pct(600e6) == 0.02


def test_earnings_drift_buys_two_sessions_after_a_top_tenth_reaction():
    from app.backtest.strategies_us import EARNINGS_DRIFT_US, drift_entries

    m = build_market(synthetic_market_inputs(n_days=320, n_stocks=30))
    with pytest.raises(ValueError, match="8-K"):
        drift_entries(m)
    m.results_reaction = np.full(m.close.shape, np.nan)
    # 40 ordinary reactions (0.01 to 0.40%), then one big one on day 300 for stock 5.
    for k in range(40):
        m.results_reaction[k % 30, 200 + k] = 0.0001 * (k + 1)
    m.universe[:, :] = True
    m.median_turnover[:, :] = 1e8
    m.median_turnover[7, :] = 1e10  # the most traded stock
    m.results_reaction[5, 300] = 0.08
    m.results_reaction[7, 300] = 0.09  # as strong, but among the most traded: skipped
    entries = drift_entries(m)
    assert entries[5, 301] and not entries[7, 301]
    assert not entries[5, 300]  # the reaction is known at the close of day 300
    assert EARNINGS_DRIFT_US.tier.value == "positional"


def test_quality_momentum_keeps_momentum_leaders_in_the_profitable_half():
    from app.backtest.strategies_us import MOMENTUM_US, QUALITY_MOMENTUM_US

    m = build_market(synthetic_market_inputs(n_days=320, n_stocks=30))
    m.mom_rank = np.full(m.close.shape, 0.95)
    m.risk_off = np.zeros(len(m.days), dtype=bool)
    with pytest.raises(ValueError, match="gross profitability"):
        QUALITY_MOMENTUM_US.condition(m, QUALITY_MOMENTUM_US.default)
    m.gp_rank = np.full(m.close.shape, 0.2)
    m.gp_rank[3] = 0.8
    q = QUALITY_MOMENTUM_US.condition(m, QUALITY_MOMENTUM_US.default)
    base = MOMENTUM_US.condition(m, MOMENTUM_US.default)
    assert q[3].any() and q[3].tolist() == base[3].tolist()
    assert not q[np.arange(30) != 3].any()

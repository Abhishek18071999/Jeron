"""The US strategies (decision 0021), pre-registered in docs/plans/us-strategies-v1.md.

A registry of their own: India's code reads `strategies.STRATEGIES` and never this, so
India's autopilot, paper accounts and reports never see a US strategy. They run through
the same engine and walk-forward as India's, on a US `Market` (S&P 500 index in place
of the Nifty 500, US costs from `costs_us.US_ENGINE_COSTS`).

Only the two stock families the free data supports are here; earnings-drift-us-v1 and
quality-momentum-us-v1 need SEC EDGAR, and sector-trend-us-v1 is studied with
`us_rotation` until US3 (plan, amendment 1).
"""

from datetime import date

import numpy as np

from app.backtest.features import Array, percentile_ranks
from app.backtest.market import Market
from app.backtest.strategies import Params, Strategy, Tier, rebalance_days

REGISTERED = date(2026, 12, 25)

# momentum-us-v1: momentum-v1's rank and exit, no new entries while risk-off.
MOMENTUM_US_MIN_RANK = 0.90
MOMENTUM_US_EXIT_BELOW = 0.75


def _mom_rank(m: Market) -> Array:
    if m.mom_rank is None:
        raise ValueError("this strategy needs the market's mom_rank")
    return m.mom_rank


def _momentum_us_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_mom_rank(m), nan=-1.0)
    calm = ~np.asarray(m.risk_off, dtype=bool)[None, :]
    return np.asarray((rank >= p["min_rank"]) & rebalance_days(m) & calm, dtype=bool)


def _momentum_us_exit(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_mom_rank(m), nan=1.0)  # an unknown rank is not an exit
    return np.asarray((rank < MOMENTUM_US_EXIT_BELOW) & rebalance_days(m), dtype=bool)


MOMENTUM_US = Strategy(
    key="momentum-us",
    version="momentum-us-v1",
    name="US monthly momentum leaders, crash guard (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the US stocks with the strongest steady rise over the past year; "
    "buy none while the market is risk-off.",
    grid_axes={"min_rank": (MOMENTUM_US_MIN_RANK,), "stop_atr": (4.0,)},
    default={"min_rank": MOMENTUM_US_MIN_RANK, "stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's momentum "
        f"rank is in the top {100 - 100 * p['min_rank']:g}% of the universe and the market "
        "is not risk-off (S&P 500 below its 200-day EMA, or VIX in its top tenth). "
        "Momentum is the return from 252 to 21 sessions ago divided by the volatility of "
        "daily returns over the last 252 sessions."
    ],
    condition=_momentum_us_condition,
    exit_condition=_momentum_us_exit,
    exit_reason=f"left the momentum leaders (rank below {MOMENTUM_US_EXIT_BELOW:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"momentum rank is below {MOMENTUM_US_EXIT_BELOW:g} (out of the top quarter)."
    ),
    registered_on=REGISTERED,
)

# low-vol-us-v1: the calmest tenth of the 500 most traded stocks.
LOW_VOL_US_TRADED = 500
LOW_VOL_US_MAX_RANK = 0.10
LOW_VOL_US_EXIT_ABOVE = 0.30


def most_traded_vol_rank(m: Market, top: int = LOW_VOL_US_TRADED) -> Array:
    """Each day, the volatility percentile (0 = calmest) among the universe's `top`
    stocks by 20-day median dollar volume; NaN for the rest."""
    if m.volatility is None:
        raise ValueError("this strategy needs the market's volatility")
    rank = np.full(m.close.shape, np.nan)
    for t in range(len(m.days)):
        members = np.flatnonzero(m.universe[:, t])
        if len(members) == 0:
            continue
        if len(members) > top:
            turnover = np.nan_to_num(m.median_turnover[members, t], nan=-1.0)
            members = members[np.argsort(-turnover, kind="stable")[:top]]
        rank[members, t] = percentile_ranks(m.volatility[members, t])
    return rank


def _low_vol_us_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(most_traded_vol_rank(m), nan=np.inf)
    return np.asarray((rank <= LOW_VOL_US_MAX_RANK) & rebalance_days(m), dtype=bool)


def _low_vol_us_exit(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(most_traded_vol_rank(m), nan=-1.0)  # unknown is not an exit
    return np.asarray((rank > LOW_VOL_US_EXIT_ABOVE) & rebalance_days(m), dtype=bool)


LOW_VOL_US = Strategy(
    key="low-vol-us",
    version="low-vol-us-v1",
    name="US calmest large companies, monthly (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the calmest of the 500 most traded US stocks.",
    grid_axes={"stop_atr": (4.0,)},
    default={"stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's volatility "
        "(the standard deviation of daily returns over 252 sessions) is in the calmest "
        f"{100 * LOW_VOL_US_MAX_RANK:g}% of the universe's {LOW_VOL_US_TRADED} most traded "
        "stocks by 20-day median dollar volume. No trend or market-regime filter."
    ],
    condition=_low_vol_us_condition,
    exit_condition=_low_vol_us_exit,
    exit_reason=f"no longer among the calmest (rank above {LOW_VOL_US_EXIT_ABOVE:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"volatility rank is above {LOW_VOL_US_EXIT_ABOVE:g} (out of the calmest three tenths)."
    ),
    registered_on=REGISTERED,
)

US_STRATEGIES = [MOMENTUM_US, LOW_VOL_US]

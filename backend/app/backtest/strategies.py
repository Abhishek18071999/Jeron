"""The strategies M3 evaluates. Each has few parameters and a small grid; the
walk-forward picks a grid point on training data only.

Every strategy trades the scan's universe (`app.backtest.market`), long only, and
uses the same entry, exit and sizing rules (`app.backtest.engine`). What differs is
the entry condition, the stop distance and the tier (holding period).
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from itertools import product
from typing import Any, TypeVar

import numpy as np

from app.backtest.features import Array
from app.backtest.market import Market, Regime

Params = dict[str, float]


class Tier(StrEnum):
    SWING = "swing"
    POSITIONAL = "positional"
    INVEST = "invest"


_Rules = TypeVar("_Rules")


@dataclass(frozen=True)
class TierRules:
    max_positions: int
    max_stop_pct: float  # spec section 4: entry-to-stop at most 12% swing / 20% positional
    time_stop_sessions: int  # exit if +1R not reached within this many sessions
    time_stop_label: str
    # The tier's targets and trail; None keeps `PortfolioRules`' (spec section 5: book
    # half at +2R, T2 +3R, trail 2 x ATR).
    t1_r: float | None = None
    t2_r: float | None = None
    trail_atr: float | None = None

    def apply(self, rules: _Rules) -> _Rules:
        """`rules` (a `PortfolioRules`) with this tier's targets and trail."""
        overrides = {
            k: v
            for k, v in (("t1_r", self.t1_r), ("t2_r", self.t2_r), ("trail_atr", self.trail_atr))
            if v is not None
        }
        return replace(rules, **overrides) if overrides else rules  # type: ignore[type-var]


TIERS = {
    Tier.SWING: TierRules(5, 12.0, 15, "Swing: exit if not +1R within 15 sessions"),
    Tier.POSITIONAL: TierRules(8, 20.0, 60, "Positional: exit at the 60-session review if not +1R"),
    # docs/plans/sections-v1.md: investing holds for months, so the target and the
    # trail are wider and the time stop is a year.
    Tier.INVEST: TierRules(
        15,
        20.0,
        250,
        "Invest: exit if not +1R within 250 sessions",
        t1_r=3.0,
        t2_r=5.0,
        trail_atr=4.0,
    ),
}


@dataclass(frozen=True)
class ExitSignal:
    """bool (stocks, days): sell a held position at the next open."""

    when: Array
    reason: str


# M8 part 2 (docs/plans/M8.md): the day the single-regime Gate 5 was adopted.
SINGLE_REGIME_GATE_FROM = date(2026, 10, 18)

# Score needed on risk-off days (spec section 3: require >= 85 when the regime filter
# is on).
RISK_OFF_MIN_SCORE = 85.0


def _shift(a: Array) -> Array:
    """Each stock's previous-session value (NaN on the first day)."""
    out = np.full_like(a, np.nan)
    out[:, 1:] = a[:, :-1]
    return out


@dataclass(frozen=True)
class Strategy:
    key: str
    version: str
    name: str
    tier: Tier
    summary: str
    grid_axes: dict[str, tuple[float, ...]]
    default: Params
    describe: Callable[[Params], list[str]]
    condition: Callable[[Market, Params], Array]
    # M6: no entry fills around results (spec section 2), and none while the stock's
    # news score is below this (recent bad news). Off in the M3 versions.
    results_blackout: bool = False
    min_news_score: float | None = None
    # A rule that sells at the next open (sections-v1: results weakened), with the
    # reason the trade records and the sentence `rules` adds.
    exit_condition: Callable[[Market, Params], Array] | None = None
    exit_reason: str = ""
    exit_rule: str = ""
    # M8 part 2: a strategy registered as trading only in these regimes is judged by
    # the single-regime Gate 5. Only for strategies registered on or after
    # `SINGLE_REGIME_GATE_FROM`, so no existing result is re-judged after the fact.
    single_regime: tuple[Regime, ...] = ()
    registered_on: date | None = None

    def __post_init__(self) -> None:
        if self.single_regime and (
            self.registered_on is None or self.registered_on < SINGLE_REGIME_GATE_FROM
        ):
            raise ValueError(
                f"{self.key}: the single-regime gate is only for strategies registered "
                f"from {SINGLE_REGIME_GATE_FROM}"
            )

    @property
    def grid(self) -> list[Params]:
        names = list(self.grid_axes)
        return [
            dict(zip(names, values, strict=True)) for values in product(*self.grid_axes.values())
        ]

    def entries(self, market: Market, params: Params) -> Array:
        """Bool (stocks, days): an entry signal at that day's close."""
        with np.errstate(invalid="ignore"):
            entries = market.universe & self.condition(market, params)
            if self.min_news_score is not None and market.news_score is not None:
                entries &= market.news_score >= self.min_news_score
            return np.asarray(entries, dtype=bool)

    def exits(self, market: Market, params: Params) -> ExitSignal | None:
        if self.exit_condition is None:
            return None
        with np.errstate(invalid="ignore"):
            when = np.asarray(self.exit_condition(market, params), dtype=bool)
        return ExitSignal(when, self.exit_reason)

    def rules(self, params: Params) -> list[str]:
        tier = TIERS[self.tier]
        return [
            *self.describe(params),
            f"Stop {params['stop_atr']:g} x ATR(14) below the signal close; skip if that is "
            f"more than {tier.max_stop_pct:g}% away.",
            *common_rules(self.tier),
            *self.event_rules(),
            *([self.exit_rule] if self.exit_rule else []),
            tier.time_stop_label + ".",
        ]

    def event_rules(self) -> list[str]:
        rules = []
        if self.results_blackout:
            rules.append(
                "No entry from 3 sessions before a results board meeting through the "
                "meeting day (where the results calendar has the date)."
            )
        if self.min_news_score is not None:
            rules.append(
                f"No entry while the stock's news score is below {self.min_news_score:g} "
                "(recent bad news); no filter where news isn't labelled."
            )
        return rules


COMMON_RULES = [
    "Universe: the daily scan's (EQ series, close >= ₹20, 20-day median turnover >= ₹5 "
    "crore, not on GSM/ASM, 200 sessions of history).",
    "Buy at the next open if it is at or below the signal close + 0.5 x ATR. Skip if it "
    "opens above that, opens below the stop, or is locked at the upper circuit.",
    "No entry in a stock in a 2% or 5% price band that day (it can lock at the lower "
    "circuit for days).",
    "Book half at +{t1:g}R, stop to breakeven at +1R (closing basis), trail the rest by "
    "{trail:g} x ATR(14) on closing basis, exiting at the next open.",
    "Size: 1% of equity at risk (halved when Nifty 50 is below its 200-day EMA or VIX is "
    "in its top decile, halved again in a 10% drawdown), at most 20% of equity and 1% of "
    "20-day average volume; no new entries above 6% total open risk or for 20 sessions "
    "after a 15% drawdown.",
    "Most candidates on a day go to the highest tech-v1 score first.",
]


def common_rules(tier: Tier) -> list[str]:
    """`COMMON_RULES` with the tier's target and trail."""
    rules = TIERS[tier]
    t1 = 2.0 if rules.t1_r is None else rules.t1_r
    trail = 2.0 if rules.trail_atr is None else rules.trail_atr
    return [r.format(t1=t1, trail=trail) if "{t1" in r else r for r in COMMON_RULES]


def _score_condition(m: Market, p: Params) -> Array:
    threshold = np.where(m.risk_off, max(p["min_score"], RISK_OFF_MIN_SCORE), p["min_score"])
    prev = np.nan_to_num(_shift(m.score), nan=-1.0)
    today = np.nan_to_num(m.score, nan=-1.0)
    return np.asarray((today >= threshold) & (prev < threshold), dtype=bool)


def _breakout_condition(m: Market, p: Params) -> Array:
    return (m.close > m.prior_high_52w) & (m.volume_ratio >= p["volume_x"]) & (m.close > m.ema200)


def _pullback_condition(m: Market, p: Params) -> Array:
    rsi_prev = _shift(m.rsi14)
    return (
        (m.close > m.ema200)
        & (m.ema20 > m.ema50)
        & (m.adx14 > 20)
        & (rsi_prev < p["rsi_level"])
        & (m.rsi14 >= p["rsi_level"])
    )


def _rs6_rank(m: Market) -> Array:
    if m.rs6_rank is None:
        raise ValueError("this strategy needs the market's rs6_rank")
    return np.asarray(np.nan_to_num(m.rs6_rank, nan=-1.0), dtype=float)


def _uptrend(m: Market) -> Array:
    return np.asarray((m.close > m.ema50) & (m.ema50 > m.ema200), dtype=bool)


# v2 research (docs/plans/strategies-v2.md): a 6-month RS leader is in the top fifth of
# the universe.
TREND_BREAKOUT_MIN_RS = 0.8


def _trend_breakout_condition(m: Market, p: Params) -> Array:
    return np.asarray(
        (m.close > m.prior_high_52w)
        & (m.volume_ratio >= p["volume_x"])
        & _uptrend(m)
        & (_rs6_rank(m) >= TREND_BREAKOUT_MIN_RS)
        & m.regime_is(Regime.BULL),
        dtype=bool,
    )


def _rs_pullback_condition(m: Market, p: Params) -> Array:
    return np.asarray(
        (_rs6_rank(m) >= p["min_rs"])
        & _uptrend(m)
        & (m.low <= m.ema20)
        & (m.close > m.ema20)
        & m.regime_is(Regime.BULL, Regime.SIDEWAYS),
        dtype=bool,
    )


SCORE_SWING = Strategy(
    key="score-swing",
    version="score-swing-v1",
    name="Technical score crossing (swing)",
    tier=Tier.SWING,
    summary="Buy when a stock's tech-v1 score rises to the threshold.",
    grid_axes={"min_score": (70.0, 75.0, 80.0, 85.0), "stop_atr": (1.5, 2.0, 2.5)},
    default={"min_score": 80.0, "stop_atr": 2.0},
    describe=lambda p: [
        f"Enter when the tech-v1 score closes at or above {p['min_score']:g} after being "
        f"below it the day before ({RISK_OFF_MIN_SCORE:g} when the regime filter is on)."
    ],
    condition=_score_condition,
)

BREAKOUT_52W = Strategy(
    key="breakout-52w",
    version="breakout-52w-v1",
    name="52-week-high breakout with volume (positional)",
    tier=Tier.POSITIONAL,
    summary="Buy a close above the prior 52-week high on heavy volume, in an uptrend.",
    grid_axes={"volume_x": (1.5, 2.0), "stop_atr": (2.0, 3.0)},
    default={"volume_x": 1.5, "stop_atr": 2.0},
    describe=lambda p: [
        "Enter when the close is above the highest high of the previous 252 sessions, "
        f"on volume at least {p['volume_x']:g}x the 20-day average, with the close above "
        "the 200-day EMA."
    ],
    condition=_breakout_condition,
)

PULLBACK_TREND = Strategy(
    key="pullback-trend",
    version="pullback-trend-v1",
    name="Pullback in an uptrend (swing)",
    tier=Tier.SWING,
    summary="Buy when RSI turns back up after a dip, in an established uptrend.",
    grid_axes={"rsi_level": (35.0, 40.0, 45.0), "stop_atr": (1.5, 2.0)},
    default={"rsi_level": 40.0, "stop_atr": 1.5},
    describe=lambda p: [
        "Enter in an uptrend (close above the 200-day EMA, 20-day EMA above the 50-day, "
        f"ADX(14) above 20) when RSI(14) closes back above {p['rsi_level']:g} after being "
        "below it."
    ],
    condition=_pullback_condition,
)

TREND_BREAKOUT = Strategy(
    key="trend-breakout",
    version="trend-breakout-v1",
    name="52-week breakout by a relative-strength leader (positional)",
    tier=Tier.POSITIONAL,
    summary="Buy a 52-week-high breakout on volume by a top-fifth RS stock, in a bull market.",
    grid_axes={"volume_x": (1.5, 2.0), "stop_atr": (2.5, 3.0)},
    default={"volume_x": 1.5, "stop_atr": 3.0},
    describe=lambda p: [
        "Enter when the close is above the highest high of the previous 252 sessions, on "
        f"volume at least {p['volume_x']:g}x the 20-day average, with the close above the "
        "50-day EMA and the 50-day above the 200-day, the stock's 6-month relative "
        f"strength in the top {100 - 100 * TREND_BREAKOUT_MIN_RS:g}% of the universe, and "
        "the market regime bull (Nifty 500 above its rising 200-day EMA)."
    ],
    condition=_trend_breakout_condition,
)

RS_PULLBACK = Strategy(
    key="rs-pullback",
    version="rs-pullback-v1",
    name="Pullback to the 20-day EMA by a relative-strength leader (positional)",
    tier=Tier.POSITIONAL,
    summary="Buy a dip to the 20-day EMA that holds, in a top RS stock, unless the market is bear.",
    grid_axes={"min_rs": (0.8, 0.9), "stop_atr": (2.0, 3.0)},
    default={"min_rs": 0.9, "stop_atr": 2.0},
    describe=lambda p: [
        "Enter when the stock's 6-month relative strength is in the top "
        f"{100 - 100 * p['min_rs']:g}% of the universe, the close is above the 50-day EMA "
        "and the 50-day above the 200-day, the day's low touched the 20-day EMA and the "
        "close held above it, and the market regime is not bear."
    ],
    condition=_rs_pullback_condition,
)

# v3 research (docs/plans/strategies-v3.md).
RESULTS_MIN_VOLUME_X = 2.0


def _results_drift_condition(m: Market, p: Params) -> Array:
    if m.results_reaction is None or m.results_volume_ratio is None:
        raise ValueError("this strategy needs the results calendar (run the events job)")
    reaction = np.nan_to_num(m.results_reaction, nan=-np.inf)
    volume = np.nan_to_num(m.results_volume_ratio, nan=0.0)
    return np.asarray((reaction >= p["min_jump"]) & (volume >= RESULTS_MIN_VOLUME_X), dtype=bool)


def _sector_rotation_condition(m: Market, p: Params) -> Array:
    if m.sector_rank is None or m.prior_high_50 is None:
        raise ValueError("this strategy needs the sector ranks and 50-session highs")
    rank = np.nan_to_num(m.sector_rank, nan=np.inf)
    return np.asarray(
        (rank <= p["top_n"])
        & (m.close > m.prior_high_50)
        & _uptrend(m)
        & m.regime_is(Regime.BULL, Regime.SIDEWAYS),
        dtype=bool,
    )


RESULTS_DRIFT = Strategy(
    key="results-drift",
    version="results-drift-v1",
    name="Drift after a strong results reaction (positional)",
    tier=Tier.POSITIONAL,
    summary="Buy the day after results when the stock beat Nifty 500 by a wide margin on volume.",
    grid_axes={"min_jump": (0.05, 0.08), "stop_atr": (2.5, 3.0)},
    default={"min_jump": 0.05, "stop_atr": 3.0},
    describe=lambda p: [
        "Enter at the close of the session after a results board meeting when the stock's "
        "return from the close before the meeting session beats Nifty 500's by at least "
        f"{100 * p['min_jump']:g}%, and volume on the meeting session or the one after is "
        f"at least {RESULTS_MIN_VOLUME_X:g}x the 20-day average. No trend or regime filter."
    ],
    condition=_results_drift_condition,
)

SECTOR_ROTATION = Strategy(
    key="sector-rotation",
    version="sector-rotation-v1",
    name="10-week high in a leading sector (positional)",
    tier=Tier.POSITIONAL,
    summary="Buy a fresh 10-week high in an uptrend when the stock's sector leads the market.",
    grid_axes={"top_n": (2.0, 3.0), "stop_atr": (2.5, 3.0)},
    default={"top_n": 3.0, "stop_atr": 3.0},
    describe=lambda p: [
        "Enter when the stock's sector is among the strongest "
        f"{p['top_n']:g} of ten NSE sectoral indices (3-month return against Nifty 500), "
        "the close is above the highest high of the previous 50 sessions, the close is "
        "above the 50-day EMA and the 50-day above the 200-day, and the market regime is "
        "not bear. A stock's sector is the index its excess returns followed most closely "
        "over the last year, re-measured every 21 sessions."
    ],
    condition=_sector_rotation_condition,
)

# sections-v1 (docs/plans/sections-v1.md): the investing tier's first strategy.
FUND_EXIT_BELOW = 50.0


def _fund_score(m: Market) -> Array:
    if m.fund_score is None:
        raise ValueError("this strategy needs the fundamental scores (run fundamentals-import)")
    return m.fund_score


def _quality_trend_condition(m: Market, p: Params) -> Array:
    fund = np.nan_to_num(_fund_score(m), nan=-1.0)
    ok = ((fund >= p["min_fund"]) & (m.close > m.ema50) & (m.ema50 > m.ema200)).astype(float)
    before = np.nan_to_num(_shift(ok), nan=0.0)
    return np.asarray((ok == 1.0) & (before == 0.0), dtype=bool)


def _quality_trend_exit(m: Market, p: Params) -> Array:
    # An unknown score (no filing yet, or stale) is not an exit.
    return np.asarray(np.nan_to_num(_fund_score(m), nan=100.0) < FUND_EXIT_BELOW, dtype=bool)


QUALITY_TREND = Strategy(
    key="quality-trend",
    version="quality-trend-v1",
    name="Strong results in a long-term uptrend (invest)",
    tier=Tier.INVEST,
    summary="Own companies with a high fund-v1 score while the 50-day EMA is above the 200-day.",
    grid_axes={"min_fund": (60.0, 70.0), "stop_atr": (3.0, 4.0)},
    default={"min_fund": 70.0, "stop_atr": 4.0},
    describe=lambda p: [
        f"Enter on the first day the stock's fundamental score (fund-v1, from the results "
        f"filings published before that day) is at least {p['min_fund']:g}, the close is "
        "above the 50-day EMA and the 50-day EMA is above the 200-day EMA. No market-regime "
        "filter."
    ],
    condition=_quality_trend_condition,
    exit_condition=_quality_trend_exit,
    exit_reason=f"results weakened (fund-v1 below {FUND_EXIT_BELOW:g})",
    exit_rule=(
        f"Sell at the next open after a new results filing takes fund-v1 below "
        f"{FUND_EXIT_BELOW:g} (a qualified audit opinion scores 0)."
    ),
)

# momentum-v1 (docs/plans/momentum-v1.md): enter on the first session of a month,
# sell on one when the stock has left the top quarter.
MOMENTUM_EXIT_BELOW = 0.75


def _mom_rank(m: Market) -> Array:
    if m.mom_rank is None:
        raise ValueError("this strategy needs the market's mom_rank")
    return m.mom_rank


def rebalance_days(m: Market) -> Array:
    """Bool (1, days): the first session of each calendar month."""
    first = [t == 0 or d.month != m.days[t - 1].month for t, d in enumerate(m.days)]
    return np.array([first], dtype=bool)


def _momentum_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_mom_rank(m), nan=-1.0)
    return np.asarray((rank >= p["min_rank"]) & rebalance_days(m), dtype=bool)


def _momentum_exit(m: Market, p: Params) -> Array:
    # An unknown rank (left the universe, a gap in the data) is not an exit.
    rank = np.nan_to_num(_mom_rank(m), nan=1.0)
    return np.asarray((rank < MOMENTUM_EXIT_BELOW) & rebalance_days(m), dtype=bool)


MOMENTUM = Strategy(
    key="momentum",
    version="momentum-v1",
    name="Monthly 12-1 momentum leaders (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the stocks with the strongest steady rise over the past year.",
    grid_axes={"min_rank": (0.9, 0.95), "stop_atr": (3.0, 4.0)},
    default={"min_rank": 0.9, "stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's momentum "
        f"rank is in the top {100 - 100 * p['min_rank']:g}% of the universe. Momentum is "
        "the return from 252 to 21 sessions ago divided by the volatility of daily returns "
        "over the last 252 sessions. No trend or market-regime filter."
    ],
    condition=_momentum_condition,
    exit_condition=_momentum_exit,
    exit_reason=f"left the momentum leaders (rank below {MOMENTUM_EXIT_BELOW:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"momentum rank is below {MOMENTUM_EXIT_BELOW:g} (out of the top quarter)."
    ),
    registered_on=date(2026, 10, 18),
)

# fip-momentum-v1 (docs/plans/fip-momentum-v1.md): momentum-v1's top fifth, only the
# third whose rise came most continuously; momentum-v1's exit.
FIP_MAX_RANK = 1 / 3


def _fip_condition(m: Market, p: Params) -> Array:
    if m.fip_rank is None:
        raise ValueError("this strategy needs the market's fip_rank")
    mom = np.nan_to_num(_mom_rank(m), nan=-1.0)
    fip = np.nan_to_num(m.fip_rank, nan=np.inf)
    return np.asarray(
        (mom >= p["min_rank"]) & (fip <= FIP_MAX_RANK) & rebalance_days(m), dtype=bool
    )


FIP_MOMENTUM = Strategy(
    key="fip-momentum",
    version="fip-momentum-v1",
    name="Momentum leaders that rose smoothly (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the momentum leaders whose rise came from many small steps.",
    grid_axes={"min_rank": (0.8,), "stop_atr": (4.0,)},
    default={"min_rank": 0.8, "stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's momentum "
        f"rank is in the top {100 - 100 * p['min_rank']:g}% of the universe and, among "
        "those, its rise was in the most continuous third: the most days moving with the "
        "trend and the fewest against it over the 12-1 window (frog-in-the-pan, Da, "
        "Gurun and Warachka 2014). No trend or market-regime filter."
    ],
    condition=_fip_condition,
    exit_condition=_momentum_exit,
    exit_reason=f"left the momentum leaders (rank below {MOMENTUM_EXIT_BELOW:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"momentum rank is below {MOMENTUM_EXIT_BELOW:g} (out of the top quarter)."
    ),
    registered_on=date(2026, 10, 31),
)

# low-vol-v1 (docs/plans/low-vol-v1.md): the calmest tenth of the universe, monthly.
LOW_VOL_MAX_RANK = 0.10
LOW_VOL_EXIT_ABOVE = 0.30


def _vol_rank(m: Market) -> Array:
    if m.vol_rank is None:
        raise ValueError("this strategy needs the market's vol_rank")
    return m.vol_rank


def _low_vol_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_vol_rank(m), nan=np.inf)
    return np.asarray((rank <= LOW_VOL_MAX_RANK) & rebalance_days(m), dtype=bool)


def _low_vol_exit(m: Market, p: Params) -> Array:
    # An unknown rank (left the universe, a gap in the data) is not an exit.
    rank = np.nan_to_num(_vol_rank(m), nan=-1.0)
    return np.asarray((rank > LOW_VOL_EXIT_ABOVE) & rebalance_days(m), dtype=bool)


LOW_VOL = Strategy(
    key="low-vol",
    version="low-vol-v1",
    name="The calmest stocks, monthly (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the stocks whose prices moved least over the past year.",
    grid_axes={"stop_atr": (4.0,)},
    default={"stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's volatility "
        "(the standard deviation of daily returns over 252 sessions) is in the calmest "
        f"{100 * LOW_VOL_MAX_RANK:g}% of the universe. No trend or market-regime filter."
    ],
    condition=_low_vol_condition,
    exit_condition=_low_vol_exit,
    exit_reason=f"no longer among the calmest (volatility rank above {LOW_VOL_EXIT_ABOVE:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"volatility rank is above {LOW_VOL_EXIT_ABOVE:g} (out of the calmest three tenths)."
    ),
    registered_on=date(2026, 11, 1),
)


# high52-v1 (docs/plans/high52-v1.md): the stocks nearest their 52-week high, monthly.
HIGH52_EXIT_BELOW = 0.7


def _high52_rank(m: Market) -> Array:
    if m.high52_rank is None:
        raise ValueError("this strategy needs the market's high52_rank")
    return m.high52_rank


def _high52_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_high52_rank(m), nan=-1.0)
    if m.mom_return is None:
        raise ValueError("this strategy needs the market's mom_return")
    rising = np.nan_to_num(m.mom_return, nan=-1.0) > 0
    return np.asarray((rank >= p["min_rank"]) & rising & rebalance_days(m), dtype=bool)


def _high52_exit(m: Market, p: Params) -> Array:
    # An unknown rank (left the universe, a gap in the data) is not an exit.
    rank = np.nan_to_num(_high52_rank(m), nan=1.0)
    return np.asarray((rank < HIGH52_EXIT_BELOW) & rebalance_days(m), dtype=bool)


HIGH52 = Strategy(
    key="high52",
    version="high52-v1",
    name="Stocks nearest their 52-week high (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the rising stocks trading closest to their 52-week high.",
    grid_axes={"min_rank": (0.9,), "stop_atr": (4.0,)},
    default={"min_rank": 0.9, "stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's close over "
        "its highest high of the last 252 sessions ranks in the top "
        f"{100 - 100 * p['min_rank']:g}% of the universe and its 12-1 return is above 0 "
        "(the 52-week-high effect, George and Hwang 2004). No trend or market-regime "
        "filter."
    ],
    condition=_high52_condition,
    exit_condition=_high52_exit,
    exit_reason=f"no longer near its 52-week high (rank below {HIGH52_EXIT_BELOW:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"52-week-high rank is below {HIGH52_EXIT_BELOW:g} (out of the top 30%)."
    ),
    registered_on=date(2026, 11, 6),
)

# residual-momentum-v1 (docs/plans/residual-momentum-v1.md): the top tenth by market-model
# residual momentum on rebalance days; out below the top quarter.
RESMOM_EXIT_BELOW = 0.75


def _resmom_rank(m: Market) -> Array:
    if m.resmom_rank is None:
        raise ValueError("this strategy needs the market's resmom_rank")
    return m.resmom_rank


def _resmom_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_resmom_rank(m), nan=-1.0)
    return np.asarray((rank >= p["min_rank"]) & rebalance_days(m), dtype=bool)


def _resmom_exit(m: Market, p: Params) -> Array:
    # An unknown rank (left the universe, a gap in the data) is not an exit.
    rank = np.nan_to_num(_resmom_rank(m), nan=1.0)
    return np.asarray((rank < RESMOM_EXIT_BELOW) & rebalance_days(m), dtype=bool)


RESIDUAL_MOMENTUM = Strategy(
    key="residual-momentum",
    version="residual-momentum-v1",
    name="Residual momentum leaders (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the stocks that rose most on their own, not just with the market.",
    grid_axes={"min_rank": (0.9,), "stop_atr": (4.0,)},
    default={"min_rank": 0.9, "stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's residual "
        f"momentum rank is in the top {100 - 100 * p['min_rank']:g}% of the universe. "
        "Residual momentum: over the daily returns from 251 to 21 sessions ago, the "
        "stock's return minus beta x Nifty 500's, summed and divided by its standard "
        "deviation (Blitz, Huij and Martens 2011, on the market model). No trend or "
        "market-regime filter."
    ],
    condition=_resmom_condition,
    exit_condition=_resmom_exit,
    exit_reason=f"left the residual momentum leaders (rank below {RESMOM_EXIT_BELOW:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"residual momentum rank is below {RESMOM_EXIT_BELOW:g} (out of the top quarter)."
    ),
    registered_on=date(2026, 11, 7),
)

# Bad news keeps a stock out until its score recovers: one -2 results label scores 25,
# back above 40 after about 26 days.
MIN_NEWS_SCORE = 40.0


# paper-review-v1: the Stocks section's 90+ tech-v1 stocks, paper-traded by the swing
# plan. 90 is outside score-swing's grid, so it is its own version with one grid point.
TOP_SCORE_MIN = 90.0

TOP_SCORE = Strategy(
    key="top-score",
    version="top-score-v1",
    name="Top technical score (90+)",
    tier=Tier.SWING,
    summary="Buy when a stock's tech-v1 score rises to 90 or more.",
    grid_axes={"min_score": (TOP_SCORE_MIN,), "stop_atr": (2.0,)},
    default={"min_score": TOP_SCORE_MIN, "stop_atr": 2.0},
    describe=lambda p: [
        f"Enter when the tech-v1 score closes at or above {p['min_score']:g} after being "
        "below it the day before."
    ],
    condition=_score_condition,
    results_blackout=True,
    min_news_score=MIN_NEWS_SCORE,
    registered_on=date(2026, 10, 26),
)


# reversal-v1 (docs/plans/reversal-v1.md): the week's biggest losers without news behind
# the fall, sold once they have caught up with the universe.
REVERSAL_EXIT_AT = 0.5
REVERSAL_NO_RESULTS_SESSIONS = 5


def _rev_rank(m: Market) -> Array:
    if m.rev_rank is None:
        raise ValueError("this strategy needs the market's rev_rank")
    return m.rev_rank


def recent_results(m: Market) -> Array:
    """Bool (stocks, days): a results session in the last `REVERSAL_NO_RESULTS_SESSIONS`
    sessions, that day included."""
    if m.results_session is None:
        raise ValueError("this strategy needs the results calendar (run the events job)")
    seen = np.cumsum(m.results_session.astype(int), axis=1)
    before = np.zeros_like(seen)
    n = REVERSAL_NO_RESULTS_SESSIONS
    before[:, n:] = seen[:, :-n]
    return np.asarray(seen - before > 0, dtype=bool)


def _reversal_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_rev_rank(m), nan=np.inf)
    return np.asarray((rank <= p["max_rank"]) & ~recent_results(m), dtype=bool)


def _reversal_exit(m: Market, p: Params) -> Array:
    # An unknown rank (left the universe, a gap in the data) is not an exit.
    rank = np.nan_to_num(_rev_rank(m), nan=-1.0)
    return np.asarray(rank >= REVERSAL_EXIT_AT, dtype=bool)


REVERSAL = Strategy(
    key="reversal",
    version="reversal-v1",
    name="Short-term reversal of no-news losers (swing)",
    tier=Tier.SWING,
    summary="Buy the week's biggest fallers when no results or bad news explain the fall.",
    grid_axes={"max_rank": (0.1,), "stop_atr": (2.5,)},
    default={"max_rank": 0.1, "stop_atr": 2.5},
    describe=lambda p: [
        "Enter at the close when the stock's 5-session return is in the bottom "
        f"{100 * p['max_rank']:g}% of the universe and no results session (the first "
        f"session on or after a results board meeting) fell in the last "
        f"{REVERSAL_NO_RESULTS_SESSIONS} sessions. No trend, regime or score filter."
    ],
    condition=_reversal_condition,
    results_blackout=True,
    min_news_score=MIN_NEWS_SCORE,
    exit_condition=_reversal_exit,
    exit_reason=f"caught up (5-session rank {REVERSAL_EXIT_AT:g} or more)",
    exit_rule=(
        "Sell at the next open after a session on which the stock's 5-session return rank "
        f"is {REVERSAL_EXIT_AT:g} or more (the fall made up against the universe)."
    ),
    registered_on=date(2026, 10, 28),
)


def with_events(base: Strategy) -> Strategy:
    """The M3 strategy with M6's results blackout and news filter."""
    return replace(
        base,
        key=f"{base.key}-events",
        version=f"{base.key}-events-v1",
        name=f"{base.name} + results blackout and news filter",
        summary=f"{base.summary} Not around results or after bad news.",
        results_blackout=True,
        min_news_score=MIN_NEWS_SCORE,
    )


# value-trend-v1 (docs/plans/value-trend-v1.md): the cheapest fifth by earnings yield with a
# positive 12-1 return, monthly; out above the median.
VALUE_MAX_RANK = 0.20
VALUE_EXIT_ABOVE = 0.50


def _value_rank(m: Market) -> Array:
    if m.value_rank is None:
        raise ValueError("this strategy needs the earnings yields (run fundamentals-import)")
    return m.value_rank


def _value_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_value_rank(m), nan=np.inf)
    if m.mom_return is None:
        raise ValueError("this strategy needs the market's mom_return")
    rising = np.nan_to_num(m.mom_return, nan=-1.0) > 0
    return np.asarray((rank <= VALUE_MAX_RANK) & rising & rebalance_days(m), dtype=bool)


def _value_exit(m: Market, p: Params) -> Array:
    # An unknown rank (left the universe, results stale or a loss) is not an exit.
    rank = np.nan_to_num(_value_rank(m), nan=-1.0)
    return np.asarray((rank > VALUE_EXIT_ABOVE) & rebalance_days(m), dtype=bool)


VALUE_TREND = Strategy(
    key="value-trend",
    version="value-trend-v1",
    name="The cheapest rising stocks, monthly (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the stocks cheapest against their earnings that are also rising.",
    grid_axes={"stop_atr": (4.0,)},
    default={"stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's earnings "
        "yield (the last four quarters' profit per share over the price, from filings "
        f"already published) is in the cheapest {100 * VALUE_MAX_RANK:g}% of the universe "
        "and its 12-1 return is above 0 (value with a trend condition; Basu 1977, Asness, "
        "Moskowitz and Pedersen 2013). No market-regime filter."
    ],
    condition=_value_condition,
    exit_condition=_value_exit,
    exit_reason=f"no longer cheap (value rank above {VALUE_EXIT_ABOVE:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"value rank is above {VALUE_EXIT_ABOVE:g} (out of the cheaper half)."
    ),
    registered_on=date(2026, 11, 11),
)


# fundamentals-in-strategies-v1 (docs/plans/fundamentals-in-strategies-v1.md): the two
# strongest price families with the quarterly results added, one change each.
MOMENTUM_QUALITY_MIN_FUND = 60.0


def _momentum_quality_condition(m: Market, p: Params) -> Array:
    fund = np.nan_to_num(_fund_score(m), nan=-1.0)  # unknown never buys
    return np.asarray(_momentum_condition(m, p) & (fund >= p["min_fund"]), dtype=bool)


MOMENTUM_QUALITY = Strategy(
    key="momentum-quality",
    version="momentum-quality-v1",
    name="Momentum leaders with strong results (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the momentum leaders whose latest results score well (fund-v1).",
    grid_axes={"min_rank": (0.9,), "min_fund": (MOMENTUM_QUALITY_MIN_FUND,), "stop_atr": (4.0,)},
    default={"min_rank": 0.9, "min_fund": MOMENTUM_QUALITY_MIN_FUND, "stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's momentum "
        f"rank is in the top {100 - 100 * p['min_rank']:g}% of the universe (momentum-v1) "
        f"and its fundamental score (fund-v1, from the results filings published before "
        f"that day) is at least {p['min_fund']:g}; an unknown score never buys. Price "
        "momentum backed by results (Novy-Marx 2015; Chan, Jegadeesh and Lakonishok "
        "1996). No trend or market-regime filter."
    ],
    condition=_momentum_quality_condition,
    exit_condition=_momentum_exit,
    exit_reason=f"left the momentum leaders (rank below {MOMENTUM_EXIT_BELOW:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"momentum rank is below {MOMENTUM_EXIT_BELOW:g} (out of the top quarter)."
    ),
    registered_on=date(2026, 12, 6),
)


def _results_growth(m: Market) -> Array:
    if m.results_growth is None:
        raise ValueError("this strategy needs the quarterly results (run fundamentals-import)")
    return m.results_growth


def _earnings_drift_condition(m: Market, p: Params) -> Array:
    grew = np.nan_to_num(_results_growth(m), nan=0.0) == 1.0
    return np.asarray(_results_drift_condition(m, p) & grew, dtype=bool)


EARNINGS_DRIFT = Strategy(
    key="earnings-drift",
    version="earnings-drift-v1",
    name="Drift after a strong results reaction backed by the numbers (positional)",
    tier=Tier.POSITIONAL,
    summary="results-drift-v1, only when the quarter's profit and revenue grew on a year ago.",
    grid_axes={"min_jump": (0.05,), "stop_atr": (3.0,)},
    default={"min_jump": 0.05, "stop_atr": 3.0},
    describe=lambda p: [
        "Enter at the close of the session after a results board meeting when the stock's "
        "return from the close before the meeting session beats Nifty 500's by at least "
        f"{100 * p['min_jump']:g}%, volume on the meeting session or the one after is at "
        f"least {RESULTS_MIN_VOLUME_X:g}x the 20-day average (results-drift-v1), and the "
        "filing NSE published for that quarter (before that session) shows net profit "
        "above 0 and above the same quarter a year earlier, with revenue above it too. No "
        "trend or regime filter."
    ],
    condition=_earnings_drift_condition,
    registered_on=date(2026, 12, 6),
)


# multifactor-v1 (docs/plans/multifactor-v1.md): quality, value, momentum, nearness to the
# 52-week high and calm in one rank, monthly, above the 200-day EMA.
MULTIFACTOR_EXIT_BELOW = 0.7


def _mf_rank(m: Market) -> Array:
    if m.mf_rank is None:
        raise ValueError("this strategy needs the quarterly results (run fundamentals-import)")
    return m.mf_rank


def _multifactor_condition(m: Market, p: Params) -> Array:
    rank = np.nan_to_num(_mf_rank(m), nan=-1.0)
    return np.asarray(
        (rank >= p["min_rank"]) & (m.close > m.ema200) & rebalance_days(m), dtype=bool
    )


def _multifactor_exit(m: Market, p: Params) -> Array:
    # An unknown rank (left the universe, results stale) is not an exit.
    rank = np.nan_to_num(_mf_rank(m), nan=1.0)
    return np.asarray((rank < MULTIFACTOR_EXIT_BELOW) & rebalance_days(m), dtype=bool)


MULTIFACTOR = Strategy(
    key="multifactor",
    version="multifactor-v1",
    name="Quality, value and momentum in one rank (invest)",
    tier=Tier.INVEST,
    summary="Each month, own the stocks that rank best on results quality, value, momentum, "
    "nearness to the high and calm together.",
    grid_axes={"min_rank": (0.9,), "stop_atr": (4.0,)},
    default={"min_rank": 0.9, "stop_atr": 4.0},
    describe=lambda p: [
        "Enter at the close of the first session of a month when the stock's multi-factor "
        f"rank is in the top {100 - 100 * p['min_rank']:g}% of the universe and the close "
        "is above the 200-day EMA. The rank averages five percentile ranks: quality "
        "(ROCE, or ROE for lenders; low debt/equity; operating cash flow against profit; "
        "profit growth, from filings already published), value (earnings yield), 12-1 "
        "momentum, nearness to the 52-week high and low volatility; momentum and quality "
        "are required."
    ],
    condition=_multifactor_condition,
    exit_condition=_multifactor_exit,
    exit_reason=f"left the multi-factor leaders (rank below {MULTIFACTOR_EXIT_BELOW:g})",
    exit_rule=(
        "Sell at the next open after the first session of a month on which the stock's "
        f"multi-factor rank is below {MULTIFACTOR_EXIT_BELOW:g} (out of the top 30%)."
    ),
    registered_on=date(2026, 12, 6),
)


# delivery-v1 (docs/plans/delivery-v1.md): a fresh 10-week high in an uptrend, with the
# delivered volume well above its six-month average (shares being taken home).
def _accumulation_condition(m: Market, p: Params) -> Array:
    if m.delivery_ratio is None:
        raise ValueError("this strategy needs the delivery position (run lists)")
    if m.prior_high_50 is None:
        raise ValueError("this strategy needs the 50-session highs")
    ratio = np.nan_to_num(m.delivery_ratio, nan=0.0)
    return np.asarray(
        (m.close > m.prior_high_50)
        & _uptrend(m)
        & m.regime_is(Regime.BULL, Regime.SIDEWAYS)
        & (ratio >= p["min_ratio"]),
        dtype=bool,
    )


ACCUMULATION = Strategy(
    key="accumulation",
    version="accumulation-v1",
    name="10-week high with rising delivery (positional)",
    tier=Tier.POSITIONAL,
    summary="Buy a fresh 10-week high in an uptrend when delivered volume is well above normal.",
    grid_axes={"min_ratio": (1.5,), "stop_atr": (3.0,)},
    default={"min_ratio": 1.5, "stop_atr": 3.0},
    describe=lambda p: [
        "Enter when the close is above the highest high of the previous 50 sessions, the "
        "close is above the 50-day EMA and the 50-day above the 200-day, the market "
        "regime is not bear, and the delivered volume (NSE's deliverable quantity) over "
        f"the last 20 sessions averages at least {p['min_ratio']:g}x its 120-session "
        "average."
    ],
    condition=_accumulation_condition,
    registered_on=date(2026, 12, 6),
)

STRATEGIES = {
    s.key: s
    for s in (
        SCORE_SWING,
        BREAKOUT_52W,
        PULLBACK_TREND,
        with_events(SCORE_SWING),
        with_events(BREAKOUT_52W),
        with_events(PULLBACK_TREND),
        TREND_BREAKOUT,
        RS_PULLBACK,
        RESULTS_DRIFT,
        SECTOR_ROTATION,
        QUALITY_TREND,
        MOMENTUM,
        TOP_SCORE,
        REVERSAL,
        FIP_MOMENTUM,
        LOW_VOL,
        HIGH52,
        RESIDUAL_MOMENTUM,
        VALUE_TREND,
        MOMENTUM_QUALITY,
        EARNINGS_DRIFT,
        MULTIFACTOR,
        ACCUMULATION,
    )
}


@dataclass(frozen=True)
class Combined:
    """Several strategies trading one account (a combined book), each with its own
    entry, stop and exit rules and the grid points its own walk-forward picks. On a
    busy day the strategy with fewer open positions orders first; a tie goes to the one
    listed first. Not in `STRATEGIES`: paper trading opens no account for it."""

    key: str
    version: str
    name: str
    summary: str
    members: tuple[Strategy, ...]
    # The strategies whose variants its plan counted as trials for the deflated Sharpe.
    trial_keys: tuple[str, ...] = ()

    @property
    def tier(self) -> Tier:
        tiers = {s.tier for s in self.members}
        if len(tiers) != 1:
            raise ValueError(f"{self.key}: members trade different tiers")
        return self.members[0].tier

    def rules(self, params: dict[str, Params]) -> list[str]:
        out = [
            f"One account trades {', '.join(s.version for s in self.members)}, each by its "
            "own rules below. A stock held or ordered by one is skipped by the others.",
            "When there are more signals than free slots (or open-risk room), the strategy "
            "with fewer open positions orders first; on a tie "
            f"{self.members[0].version} goes first. Within a strategy, the highest "
            "tech-v1 score first.",
        ]
        for s in self.members:
            out += [f"{s.version}: {r}" for r in s.describe(params[s.key])]
            out.append(
                f"{s.version}: stop {params[s.key]['stop_atr']:g} x ATR(14) below the signal close."
            )
        tier = TIERS[self.tier]
        return [
            *out,
            f"Skip a stop more than {tier.max_stop_pct:g}% away.",
            *common_rules(self.tier),
            tier.time_stop_label + ".",
        ]


# Pre-registered in docs/plans/combined-book-v1.md.
COMBINED_BOOK = Combined(
    key="combined-book",
    version="combined-book-v1",
    name="Combined book: RS pullback and results drift in one account (positional)",
    summary="rs-pullback-v1 and results-drift-v1 sharing one account, 8 positions, 6% heat.",
    members=(RS_PULLBACK, RESULTS_DRIFT),
    # The 60 variants registered before it (docs/plans/combined-book-v1.md).
    trial_keys=(
        "score-swing",
        "breakout-52w",
        "pullback-trend",
        "score-swing-events",
        "breakout-52w-events",
        "pullback-trend-events",
        "trend-breakout",
        "rs-pullback",
        "results-drift",
        "sector-rotation",
    ),
)

COMBINED = {COMBINED_BOOK.key: COMBINED_BOOK}


def params_label(params: Params) -> str:
    return ", ".join(f"{k}={v:g}" for k, v in params.items())


def params_json(params: Params) -> dict[str, Any]:
    return dict(params)

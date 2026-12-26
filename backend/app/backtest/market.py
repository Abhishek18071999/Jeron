"""Market data for a backtest, aligned on one calendar of NSE sessions.

Each stock's adjusted bars, indicator series, universe flag and tech-v1 score sit in
arrays shaped (stocks, days), with NaN on days the stock didn't trade. The universe
rules and the score are the daily scan's (`app.scan.universe`, `app.scan.score`),
applied to every day using only data up to that day, so a backtest trades the same
stocks the scan would have shown.

Pure module: the database job (`app.backtest.job`) builds the inputs.
"""

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

import numpy as np

from app import indicators as ind
from app.backtest.features import NAN, Array, percentile_ranks, stock_features
from app.data.events import ResultsDate, blackout_signal_days
from app.fundamentals.health import health
from app.fundamentals.score import (
    STALE_DAYS,
    Quarter,
    known_quarters,
    pe_ratio,
    score_with_history,
    ttm,
    units_mismatch,
)
from app.news.labels import SCORE_HORIZON_HALF_LIVES, SCORE_SCALE, SCORE_WEIGHTS, DatedLabel
from app.scan.score import MAX_POINTS
from app.scan.universe import UniverseRules
from app.shareholding.history import Holding, trend
from app.shareholding.history import known_quarters as known_holdings

# A security list counts for this many calendar days (as in the scan).
SECURITY_LIST_MAX_AGE_DAYS = 7
# VIX is "in its top decile" against this many sessions before the day.
VIX_LOOKBACK_SESSIONS = 1260
VIX_MIN_SESSIONS = 250
REGIME_SLOPE_SESSIONS = 20

# Strategies v3 (docs/plans/strategies-v3.md). NSE sectoral indices with history from
# 2016; a stock's sector is the one its excess returns follow most closely.
SECTOR_INDICES = (
    "Nifty Auto",
    "Nifty Financial Services",
    "Nifty PSU Bank",
    "Nifty Energy",
    "Nifty FMCG",
    "Nifty IT",
    "Nifty Media",
    "Nifty Metal",
    "Nifty Pharma",
    "Nifty Realty",
)
SECTOR_ASSIGN_EVERY = 21
SECTOR_LOOKBACK_SESSIONS = 252
SECTOR_MIN_RETURNS = 200
SECTOR_MIN_CORRELATION = 0.2
SECTOR_STRENGTH_SESSIONS = 63


class Regime(StrEnum):
    BULL = "bull"
    BEAR = "bear"
    SIDEWAYS = "sideways"


REGIME_RULES = {
    Regime.BULL: "Nifty 500 above its 200-day EMA and the EMA higher than 20 sessions before",
    Regime.BEAR: "Nifty 500 below its 200-day EMA and the EMA lower than 20 sessions before",
    Regime.SIDEWAYS: "Anything else",
}


@dataclass
class StockData:
    """One stock's bars on its own sessions (oldest first). Prices and volumes are
    split- and bonus-adjusted; raw price = adjusted price / factor."""

    symbol: str
    dates: list[date]
    open: Array
    high: Array
    low: Array
    close: Array
    volume: Array
    factor: Array
    turnover: Array  # rupees, raw; NaN if not reported
    eq_series: Array  # bool: traded in the EQ series that day
    dividends: dict[date, float] = field(default_factory=dict)  # raw rupees per share
    sector: str | None = None


@dataclass
class SecurityStatusDay:
    band_pct: float | None  # None = no band
    gsm: bool


@dataclass
class MarketInputs:
    days: list[date]
    stocks: list[StockData]
    nifty500: Mapping[date, float]
    nifty50: Mapping[date, float]
    vix: Mapping[date, float]
    # Security list days (dates NSE published one) and each stock's status on them.
    security_list_days: Sequence[date] = ()
    security_status: Mapping[str, Mapping[date, SecurityStatusDay]] = field(default_factory=dict)
    # ASM periods per symbol: (start, end or None).
    asm: Mapping[str, Sequence[tuple[date, date | None]]] = field(default_factory=dict)
    quality_fail_days: frozenset[date] = frozenset()
    # Results board meetings per symbol; None = the results calendar isn't loaded.
    results: Mapping[str, Sequence[ResultsDate]] | None = None
    # The last day upcoming meetings were downloaded.
    results_updated: date | None = None
    # News labels with a sentiment per symbol, from `news_labeller`; None = no labels.
    news: Mapping[str, Sequence[DatedLabel]] | None = None
    news_labeller: str | None = None
    # Closes of the sectoral indices in `SECTOR_INDICES`, by index name.
    sector_indices: Mapping[str, Mapping[date, float]] = field(default_factory=dict)
    # Every results filing per symbol, oldest published first; None = none loaded.
    fundamentals: Mapping[str, Sequence[Quarter]] | None = None
    # delivery-v1: the delivered share of each day's volume (0-1) per symbol; None = the
    # delivery position isn't loaded.
    delivery: Mapping[str, Mapping[date, float]] | None = None
    # An index's members by day, per symbol: [start, end) intervals, None = open. Only
    # members are in the universe. None = no membership rule (India: every stock that
    # passes the rules; the US's free-data study: the S&P 500, decision 0021).
    membership: Mapping[str, Sequence[tuple[date | None, date | None]]] | None = None
    # shareholding-v1: every shareholding filing per symbol (`shareholding.history.Holding`),
    # oldest broadcast first; None = none loaded.
    shareholding: Mapping[str, Sequence[Holding]] | None = None


@dataclass
class Market:
    days: list[date]
    symbols: list[str]
    sectors: list[str | None]
    open: Array
    high: Array
    low: Array
    close: Array
    factor: Array
    volume: Array
    avg_volume20: Array
    median_turnover: Array
    band_pct: Array  # NaN = unknown or no band
    dividend: Array  # rupees per adjusted share on ex-dates, else 0
    universe: Array  # bool
    score: Array  # tech-v1, NaN outside the universe
    atr14: Array
    ema20: Array
    ema50: Array
    ema200: Array
    rsi14: Array
    adx14: Array
    plus_di: Array
    minus_di: Array
    volume_ratio: Array
    prior_high_52w: Array
    last_swing_low: Array
    last_day: Array  # index of each stock's last session (int)
    nifty500: Array
    regime: list[Regime]
    risk_off: Array  # bool per day: Nifty 50 below 200-EMA or VIX in its top decile
    quality_fail: Array  # bool per day
    security_list_known: Array  # bool per day
    exclusions: dict[str, int] = field(default_factory=dict)
    # 6-month relative strength as a percentile (0-1) among the universe that day, the
    # ranking behind tech-v1's RS points. NaN outside the universe.
    rs6_rank: Array | None = None
    # bool (stocks, days): a signal that day would fill in a results blackout. None =
    # the results calendar isn't loaded.
    results_blackout: Array | None = None
    results: Mapping[str, Sequence[ResultsDate]] | None = None
    results_updated: date | None = None
    # News score 0-100 (50 = no news) per stock and day; None = no news labels.
    news_score: Array | None = None
    news_labeller: str | None = None
    # Strategies v3. Highest high of the 50 sessions before each day.
    prior_high_50: Array | None = None
    # Rank (1 = strongest) of the stock's measured sector that day; NaN = no sector.
    sector_rank: Array | None = None
    # On the session after a results meeting: the stock's return from the close before
    # the meeting session, minus Nifty 500's (`results_reactions`). NaN on other days.
    results_reaction: Array | None = None
    # The higher volume ratio of the meeting session and the session after it.
    results_volume_ratio: Array | None = None
    # sections-v1: fund-v1 from the filings published before each day (`fund_scores`);
    # NaN = unknown. None = no results loaded.
    fund_score: Array | None = None
    # momentum-v1 (docs/plans/momentum-v1.md): the 12-1 return, and its risk-adjusted
    # score's percentile (0-1) among the universe that day. NaN outside the universe.
    mom_return: Array | None = None
    mom_rank: Array | None = None
    # bool (stocks, days): the first session on or after a results board meeting (the
    # session results can move). None = the results calendar isn't loaded.
    results_session: Array | None = None
    # reversal-v1 (docs/plans/reversal-v1.md): the 5-session return, and its percentile
    # (0-1, 0 = fell most) among the universe that day. NaN outside the universe.
    rev_return: Array | None = None
    rev_rank: Array | None = None
    # fip-momentum-v1 (docs/plans/fip-momentum-v1.md): information discreteness over the
    # 12-1 window (low = the trend came from many small moves), and its percentile (0 =
    # most continuous) among the day's momentum top fifth. NaN for every other stock.
    fip_id: Array | None = None
    fip_rank: Array | None = None
    # low-vol-v1 (docs/plans/low-vol-v1.md): the standard deviation of daily returns over
    # 252 sessions, and its percentile (0 = calmest) among the day's universe.
    volatility: Array | None = None
    vol_rank: Array | None = None
    # high52-v1 (docs/plans/high52-v1.md): close over the 252-session highest high, and
    # its percentile (1 = nearest the high) among the universe that day.
    high52_ratio: Array | None = None
    high52_rank: Array | None = None
    # residual-momentum-v1 (docs/plans/residual-momentum-v1.md): the 12-1 market-model
    # residuals' sum over their standard deviation, and its percentile (1 = strongest)
    # among the universe that day.
    resmom_score: Array | None = None
    # value-trend-v1 (docs/plans/value-trend-v1.md): trailing profit per share over the
    # price, point in time, and its percentile (0 = cheapest) among the day's universe
    # stocks that have one. None = no results loaded.
    earnings_yield: Array | None = None
    value_rank: Array | None = None
    resmom_rank: Array | None = None
    # fundamentals-in-strategies-v1 (docs/plans/fundamentals-in-strategies-v1.md): in the
    # sessions just after a filing is published, 1.0 when its quarter grew profit and
    # revenue on the same quarter a year earlier, 0.0 when not, NaN otherwise.
    results_growth: Array | None = None
    # multifactor-v1 (docs/plans/multifactor-v1.md): the point-in-time quality rank
    # (profitability, safety, cash conversion, growth; 1 = best) and the multi-factor
    # rank (quality, value, momentum, 52-week high, calm; 1 = best) among the universe.
    quality_rank: Array | None = None
    mf_rank: Array | None = None
    # delivery-v1 (docs/plans/delivery-v1.md): the delivered share of the day's volume
    # (0-1, NaN = not known) and the delivered volume's 20-session average over its
    # 120-session average. None = the delivery position isn't loaded.
    delivery_pct: Array | None = None
    delivery_ratio: Array | None = None
    # The US instance (US6): gross profit over the last four quarters / total assets,
    # point in time from SEC filings, as a percentile of the day's universe on monthly
    # rebalance days (quality-momentum-us-v1). None for India.
    gp_rank: Array | None = None
    # shareholding-v1, point in time (docs/plans/shareholding-v1.md): pledged promoter
    # shares as % of the promoters' holding (pledged or encumbered where the filing doesn't
    # separate them), and the change over a year in promoter % and in FII + DII %, in
    # percentage points. NaN where unknown; None when no shareholding is loaded. No
    # strategy reads them yet.
    pledge_pct: Array | None = None
    promoter_change: Array | None = None
    institution_change: Array | None = None

    @property
    def traded(self) -> Array:
        return ~np.isnan(self.close)

    def regime_is(self, *regimes: Regime) -> Array:
        """Bool per day, shaped (1, days) to broadcast over stocks."""
        return np.array([[r in regimes for r in self.regime]], dtype=bool)

    def day_index(self, day: date) -> int:
        """Index of the first session on or after `day`."""
        return int(np.searchsorted(np.array(self.days, dtype="datetime64[D]"), np.datetime64(day)))


def _aligned(index: dict[date, int], dates: Sequence[date], values: Array, n: int) -> Array:
    out = np.full(n, NAN)
    pos = [index[d] for d in dates]
    out[pos] = values
    return out


def _ffill(values: Array) -> Array:
    out = values.copy()
    last = NAN
    for i, v in enumerate(out):
        if np.isnan(v):
            out[i] = last
        else:
            last = v
    return out


def _index_series(days: Sequence[date], closes: Mapping[date, float]) -> Array:
    return _ffill(np.array([closes.get(d, NAN) for d in days], dtype=float))


def _regimes(nifty500: Array) -> list[Regime]:
    closes = np.nan_to_num(_ffill(nifty500), nan=0.0)
    first = int(np.argmax(closes > 0)) if np.any(closes > 0) else len(closes)
    ema = np.full(len(closes), NAN)
    if len(closes) - first >= 200:
        ema[first:] = np.array(
            [NAN if v is None else v for v in ind.ema(list(closes[first:]), 200)]
        )
    out = []
    for t in range(len(closes)):
        e, c = ema[t], closes[t]
        prior = ema[t - REGIME_SLOPE_SESSIONS] if t >= REGIME_SLOPE_SESSIONS else NAN
        if np.isnan(e) or np.isnan(prior):
            out.append(Regime.SIDEWAYS)
        elif c > e and e > prior:
            out.append(Regime.BULL)
        elif c < e and e < prior:
            out.append(Regime.BEAR)
        else:
            out.append(Regime.SIDEWAYS)
    return out


def _risk_off(nifty50: Array, vix: Array) -> Array:
    """Spec section 3's regime filter: Nifty 50 below its 200-day EMA, or India VIX in
    the top decile of its last five years (at least one year needed)."""
    n = len(nifty50)
    out = np.zeros(n, dtype=bool)
    closes = _ffill(nifty50)
    defined = np.flatnonzero(~np.isnan(closes))
    if len(defined):
        first = defined[0]
        ema = ind.ema(list(closes[first:]), 200)
        for j, e in enumerate(ema):
            if e is not None and closes[first + j] < e:
                out[first + j] = True
    v = _ffill(vix)
    for t in range(n):
        if np.isnan(v[t]):
            continue
        window = v[max(0, t - VIX_LOOKBACK_SESSIONS) : t]
        window = window[~np.isnan(window)]
        if len(window) >= VIX_MIN_SESSIONS and v[t] >= np.quantile(window, 0.9):
            out[t] = True
    return out


def _rolling_nanmedian(values: Array, window: int) -> Array:
    out = np.full(len(values), NAN)
    if len(values) == 0:
        return out
    padded = np.concatenate([np.full(window - 1, NAN), values])
    view = np.lib.stride_tricks.sliding_window_view(padded, window)
    has = ~np.all(np.isnan(view), axis=1)
    out[has] = np.nanmedian(view[has], axis=1)
    return out


def build_market(inputs: MarketInputs, rules: UniverseRules | None = None) -> Market:
    rules = rules or UniverseRules()
    days = list(inputs.days)
    index = {d: i for i, d in enumerate(days)}
    s_count, d_count = len(inputs.stocks), len(days)

    def blank() -> Array:
        return np.full((s_count, d_count), NAN)

    open_, high, low, close, factor, volume = (blank() for _ in range(6))
    avg_vol, med_turn, band, atr = blank(), blank(), blank(), blank()
    ema20, ema50, ema200, rsi14, adx14 = (blank() for _ in range(5))
    plus_di, minus_di, vol_ratio, prior_high, swing_low = (blank() for _ in range(5))
    prior_high_50 = blank()
    base, rs3, rs6 = blank(), blank(), blank()
    dividend = np.zeros((s_count, d_count))
    eligible = np.zeros((s_count, d_count), dtype=bool)
    last_day = np.full(s_count, -1, dtype=int)
    exclusions = {"not_eq_series": 0, "low_price": 0, "low_turnover": 0, "gsm": 0, "asm": 0}
    exclusions["short_history"] = 0
    if inputs.membership is not None:
        exclusions["not_member"] = 0

    nifty500 = _index_series(days, inputs.nifty500)
    n500 = {d: float(v) for d, v in inputs.nifty500.items()}
    sec_days = sorted(inputs.security_list_days)
    sec_idx = (
        np.searchsorted(
            np.array(sec_days, dtype="datetime64[D]"),
            np.array(days, dtype="datetime64[D]"),
            side="right",
        )
        - 1
    )
    list_for_day: list[date | None] = []
    for t, d in enumerate(days):
        j = sec_idx[t]
        listed = sec_days[j] if j >= 0 else None
        if listed is not None and d - listed >= timedelta(days=SECURITY_LIST_MAX_AGE_DAYS):
            listed = None
        list_for_day.append(listed)
    security_list_known = np.array([x is not None for x in list_for_day])

    for s, stock in enumerate(inputs.stocks):
        pos = np.array([index[d] for d in stock.dates], dtype=int)
        if len(pos) == 0:
            continue
        last_day[s] = pos[-1]
        open_[s, pos], high[s, pos], low[s, pos] = stock.open, stock.high, stock.low
        close[s, pos], factor[s, pos], volume[s, pos] = stock.close, stock.factor, stock.volume
        f = stock_features(stock.dates, stock.high, stock.low, stock.close, stock.volume, n500)
        for target, values in (
            (avg_vol, f.avg_volume20),
            (atr, f.atr14),
            (ema20, f.ema20),
            (ema50, f.ema50),
            (ema200, f.ema200),
            (rsi14, f.rsi14),
            (adx14, f.adx14),
            (plus_di, f.plus_di),
            (minus_di, f.minus_di),
            (vol_ratio, f.volume_ratio),
            (prior_high, f.prior_high_52w),
            (prior_high_50, f.prior_high_50),
            (swing_low, f.last_swing_low),
            (base, f.base_points),
            (rs3, f.rs_3m),
            (rs6, f.rs_6m),
        ):
            target[s, pos] = values
        turnover = np.full(d_count, NAN)
        turnover[pos] = stock.turnover
        med_turn[s] = _rolling_nanmedian(turnover, rules.turnover_sessions)
        for ex_date, amount in stock.dividends.items():
            if ex_date in index and not np.isnan(factor[s, index[ex_date]]):
                dividend[s, index[ex_date]] = amount * factor[s, index[ex_date]]

        statuses = inputs.security_status.get(stock.symbol, {})
        gsm = np.zeros(d_count, dtype=bool)
        for t, listed in enumerate(list_for_day):
            if listed is not None:
                st = statuses.get(listed)
                if st is not None:
                    gsm[t] = st.gsm
                    band[s, t] = NAN if st.band_pct is None else st.band_pct
        asm = np.zeros(d_count, dtype=bool)
        for start, end in inputs.asm.get(stock.symbol, []):
            for t, d in enumerate(days):
                if d >= start and (end is None or d < end):
                    asm[t] = True

        traded = np.zeros(d_count, dtype=bool)
        traded[pos] = True
        eq = np.zeros(d_count, dtype=bool)
        eq[pos] = stock.eq_series.astype(bool)
        history = np.zeros(d_count, dtype=int)
        history[pos] = np.arange(1, len(pos) + 1)
        with np.errstate(invalid="ignore"):
            raw_close = close[s] / factor[s]
            price_ok = raw_close >= float(rules.min_price)
            turnover_ok = med_turn[s] >= float(rules.min_median_turnover)
        checks: tuple[tuple[str, Array], ...] = (
            ("not_eq_series", eq),
            ("low_price", price_ok),
            ("low_turnover", turnover_ok),
            ("gsm", ~gsm),
            ("asm", ~asm),
            ("short_history", history >= rules.min_history),
        )
        if inputs.membership is not None:
            member = np.zeros(d_count, dtype=bool)
            for joined, left in inputs.membership.get(stock.symbol, []):
                for t, d in enumerate(days):
                    if (joined is None or d >= joined) and (left is None or d < left):
                        member[t] = True
            checks = (("not_member", member), *checks)
        ok = traded.copy()
        for name, passed in checks:
            exclusions[name] += int(np.sum(ok & ~passed))
            ok &= passed
        eligible[s] = ok

    score = np.full((s_count, d_count), NAN)
    rs6_rank = np.full((s_count, d_count), NAN)
    half = MAX_POINTS["rs_3m"]
    for t in range(d_count):
        members = np.flatnonzero(eligible[:, t])
        if len(members) == 0:
            continue
        p3 = np.nan_to_num(percentile_ranks(rs3[members, t]), nan=0.0)
        ranks6 = percentile_ranks(rs6[members, t])
        rs6_rank[members, t] = ranks6
        p6 = np.nan_to_num(ranks6, nan=0.0)
        score[members, t] = np.round(base[members, t] + half * p3 + MAX_POINTS["rs_6m"] * p6, 1)

    mom_return, mom_rank = momentum_ranks(close, eligible)
    rev_return, rev_rank = reversal_ranks(close, eligible)
    fip_id, fip_rank = fip_ranks(close, eligible, mom_return, mom_rank)
    volatility, vol_rank = volatility_ranks(close, eligible)
    high52_ratio, high52_rank = high52_ranks(close, high, eligible)
    resmom_score, resmom_rank = residual_momentum_ranks(close, eligible, nifty500)
    symbols = [s.symbol for s in inputs.stocks]
    earnings_yield = earnings_yields(days, symbols, inputs.fundamentals, close / factor, close)
    value_rank = None if earnings_yield is None else value_ranks(earnings_yield, eligible)
    reactions = results_reactions(days, symbols, inputs.results, close, vol_ratio, nifty500)
    delivery_pct = delivery_shares(days, symbols, inputs.delivery)
    measures = quality_measures(days, symbols, inputs.fundamentals)
    quality_rank = None if measures is None else quality_ranks(measures, eligible)
    sector_closes = [_index_series(days, inputs.sector_indices.get(n, {})) for n in SECTOR_INDICES]
    held = shareholding_series(days, symbols, inputs.shareholding)
    return Market(
        days=days,
        symbols=symbols,
        sectors=[s.sector for s in inputs.stocks],
        open=open_,
        high=high,
        low=low,
        close=close,
        factor=factor,
        volume=volume,
        avg_volume20=avg_vol,
        median_turnover=med_turn,
        band_pct=band,
        dividend=dividend,
        universe=eligible,
        score=score,
        atr14=atr,
        ema20=ema20,
        ema50=ema50,
        ema200=ema200,
        rsi14=rsi14,
        adx14=adx14,
        plus_di=plus_di,
        minus_di=minus_di,
        volume_ratio=vol_ratio,
        prior_high_52w=prior_high,
        last_swing_low=swing_low,
        last_day=last_day,
        nifty500=nifty500,
        regime=_regimes(nifty500),
        risk_off=_risk_off(_index_series(days, inputs.nifty50), _index_series(days, inputs.vix)),
        quality_fail=np.array([d in inputs.quality_fail_days for d in days]),
        security_list_known=security_list_known,
        exclusions=exclusions,
        rs6_rank=rs6_rank,
        results_blackout=results_blackout(days, symbols, inputs.results),
        results=inputs.results,
        results_updated=inputs.results_updated,
        news_score=news_scores(days, symbols, inputs.news),
        news_labeller=inputs.news_labeller,
        prior_high_50=prior_high_50,
        sector_rank=sector_ranks(close, nifty500, sector_closes),
        results_reaction=None if reactions is None else reactions[0],
        results_volume_ratio=None if reactions is None else reactions[1],
        mom_return=mom_return,
        mom_rank=mom_rank,
        results_session=results_sessions(days, symbols, inputs.results),
        rev_return=rev_return,
        rev_rank=rev_rank,
        fip_id=fip_id,
        fip_rank=fip_rank,
        volatility=volatility,
        vol_rank=vol_rank,
        high52_ratio=high52_ratio,
        high52_rank=high52_rank,
        resmom_score=resmom_score,
        resmom_rank=resmom_rank,
        fund_score=fund_scores(days, symbols, inputs.fundamentals, close / factor),
        earnings_yield=earnings_yield,
        value_rank=value_rank,
        results_growth=results_growth(days, symbols, inputs.fundamentals),
        quality_rank=quality_rank,
        delivery_pct=delivery_pct,
        delivery_ratio=None if delivery_pct is None else delivery_ratios(delivery_pct, volume),
        pledge_pct=None if held is None else held[0],
        promoter_change=None if held is None else held[1],
        institution_change=None if held is None else held[2],
        mf_rank=multifactor_ranks(
            eligible,
            mom_rank,
            quality_rank,
            None if value_rank is None else 1.0 - value_rank,
            high52_rank,
            1.0 - vol_rank,
        ),
    )


def _returns(closes: Array) -> Array:
    """Daily returns along the last axis; NaN where either close is missing, and on the
    first day."""
    out = np.full(closes.shape, NAN)
    with np.errstate(invalid="ignore", divide="ignore"):
        out[..., 1:] = closes[..., 1:] / closes[..., :-1] - 1
    return out


# momentum-v1: skip the latest month, look back a year.
MOMENTUM_SKIP_SESSIONS = 21
MOMENTUM_LOOKBACK_SESSIONS = 252
MOMENTUM_MIN_RETURNS = 200


def momentum_ranks(close: Array, universe: Array) -> tuple[Array, Array]:
    """momentum-v1 (docs/plans/momentum-v1.md), using only data up to each day: the
    12-1 return (close `MOMENTUM_SKIP_SESSIONS` ago over close
    `MOMENTUM_LOOKBACK_SESSIONS` ago, minus 1) and the percentile among the day's
    universe of that return divided by the standard deviation of daily returns over the
    last `MOMENTUM_LOOKBACK_SESSIONS` (at least `MOMENTUM_MIN_RETURNS` of them). The
    rank is NaN outside the universe or where an input is missing."""
    s_count, d_count = close.shape
    n, skip = MOMENTUM_LOOKBACK_SESSIONS, MOMENTUM_SKIP_SESSIONS
    ret = np.full((s_count, d_count), NAN)
    rank = np.full((s_count, d_count), NAN)
    if d_count <= n:
        return ret, rank
    with np.errstate(invalid="ignore", divide="ignore"):
        ret[:, n:] = close[:, n - skip : d_count - skip] / close[:, : d_count - n] - 1

    daily = _returns(close)
    defined = ~np.isnan(daily)
    x = np.where(defined, daily, 0.0)

    def window_sum(a: Array) -> Array:
        c = np.zeros((s_count, d_count + 1))
        np.cumsum(a, axis=1, out=c[:, 1:])
        out = np.full((s_count, d_count), NAN)
        out[:, n - 1 :] = c[:, n:] - c[:, : d_count + 1 - n]
        return out

    count = window_sum(defined.astype(float))
    total, squares = window_sum(x), window_sum(x * x)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = total / count
        var = (squares - count * mean * mean) / (count - 1)
        vol = np.sqrt(np.maximum(var, 0.0))
        score = np.where((count >= MOMENTUM_MIN_RETURNS) & (vol > 0), ret / vol, NAN)
    for t in range(n, d_count):
        members = np.flatnonzero(universe[:, t])
        if len(members):
            rank[members, t] = percentile_ranks(score[members, t])
    return ret, rank


# fip-momentum-v1: the daily returns inside momentum-v1's 12-1 window, and the top fifth.
FIP_WINDOW_RETURNS = MOMENTUM_LOOKBACK_SESSIONS - MOMENTUM_SKIP_SESSIONS  # 231
FIP_MIN_RETURNS = 180
FIP_MOMENTUM_MIN = 0.8


def fip_ranks(
    close: Array, universe: Array, mom_return: Array, mom_rank: Array
) -> tuple[Array, Array]:
    """fip-momentum-v1 (docs/plans/fip-momentum-v1.md), using only data up to each day:
    information discreteness, sign(12-1 return) x (share of negative - share of positive
    daily returns) over the returns from session t - 251 to t - 21 (at least
    `FIP_MIN_RETURNS` defined), and its percentile (0 = most continuous) among the day's
    universe stocks with a momentum rank of at least `FIP_MOMENTUM_MIN`. NaN elsewhere."""
    s_count, d_count = close.shape
    n, skip = FIP_WINDOW_RETURNS, MOMENTUM_SKIP_SESSIONS
    fid = np.full((s_count, d_count), NAN)
    rank = np.full((s_count, d_count), NAN)
    if d_count <= n + skip:
        return fid, rank
    daily = _returns(close)
    defined = ~np.isnan(daily)

    def window_sum(a: Array) -> Array:
        # Sum over the returns at sessions t - skip - n + 1 .. t - skip, for each t.
        c = np.zeros((s_count, d_count + 1))
        np.cumsum(a, axis=1, out=c[:, 1:])
        out = np.full((s_count, d_count), NAN)
        out[:, n + skip - 1 :] = c[:, n : d_count + 1 - skip] - c[:, : d_count + 1 - n - skip]
        return out

    count = window_sum(defined.astype(float))
    pos = window_sum(defined & (np.nan_to_num(daily) > 0))
    neg = window_sum(defined & (np.nan_to_num(daily) < 0))
    with np.errstate(invalid="ignore", divide="ignore"):
        raw = np.sign(mom_return) * (neg - pos) / count
    fid = np.where((count >= FIP_MIN_RETURNS) & ~np.isnan(mom_return), raw, NAN)
    top = universe & (np.nan_to_num(mom_rank, nan=-1.0) >= FIP_MOMENTUM_MIN)
    for t in range(d_count):
        members = np.flatnonzero(top[:, t])
        if len(members):
            rank[members, t] = percentile_ranks(fid[members, t])
    return fid, rank


RESMOM_MIN_RETURNS = 180


def residual_momentum_ranks(close: Array, universe: Array, nifty500: Array) -> tuple[Array, Array]:
    """residual-momentum-v1 (docs/plans/residual-momentum-v1.md), using only data up to
    each day: over the daily returns at sessions t - 251 to t - 21 where both the stock's
    and Nifty 500's are defined (at least `RESMOM_MIN_RETURNS`), beta is the OLS slope of
    the stock on the index, the residual is the stock's return minus beta x the index's
    (intercept left in), and the score is the residuals' sum over their standard
    deviation. The rank is its percentile among the day's universe (1 = strongest).
    NaN outside the universe or with too few returns."""
    s_count, d_count = close.shape
    n, skip = FIP_WINDOW_RETURNS, MOMENTUM_SKIP_SESSIONS
    score = np.full((s_count, d_count), NAN)
    rank = np.full((s_count, d_count), NAN)
    if d_count <= n + skip:
        return score, rank
    stock = _returns(close)
    market = np.broadcast_to(_returns(np.asarray(nifty500, dtype=float)), stock.shape)
    defined = ~np.isnan(stock) & ~np.isnan(market)
    x = np.where(defined, stock, 0.0)
    y = np.where(defined, market, 0.0)

    def window_sum(a: Array) -> Array:
        # Sum over the returns at sessions t - skip - n + 1 .. t - skip, for each t.
        c = np.zeros((s_count, d_count + 1))
        np.cumsum(a, axis=1, out=c[:, 1:])
        out = np.full((s_count, d_count), NAN)
        out[:, n + skip - 1 :] = c[:, n : d_count + 1 - skip] - c[:, : d_count + 1 - n - skip]
        return out

    count = window_sum(defined.astype(float))
    sx, sy = window_sum(x), window_sum(y)
    sxx, syy, sxy = window_sum(x * x), window_sum(y * y), window_sum(x * y)
    with np.errstate(invalid="ignore", divide="ignore"):
        beta = (sxy - sx * sy / count) / (syy - sy * sy / count)
        resid_sum = sx - beta * sy
        resid_sq = sxx - 2 * beta * sxy + beta * beta * syy
        var = (resid_sq - resid_sum * resid_sum / count) / (count - 1)
        sd = np.sqrt(np.maximum(var, 0.0))
        raw = resid_sum / sd
    score = np.where((count >= RESMOM_MIN_RETURNS) & (sd > 0) & np.isfinite(raw), raw, NAN)
    for t in range(n + skip - 1, d_count):
        members = np.flatnonzero(universe[:, t])
        if len(members):
            rank[members, t] = percentile_ranks(score[members, t])
    return score, rank


def volatility_ranks(close: Array, universe: Array) -> tuple[Array, Array]:
    """low-vol-v1 (docs/plans/low-vol-v1.md), using only data up to each day: the
    standard deviation of daily returns over the last `MOMENTUM_LOOKBACK_SESSIONS` (at
    least `MOMENTUM_MIN_RETURNS` defined), the measure momentum-v1 divides by, and its
    percentile among the day's universe (0 = calmest). NaN outside the universe or with
    too little history."""
    s_count, d_count = close.shape
    n = MOMENTUM_LOOKBACK_SESSIONS
    vol = np.full((s_count, d_count), NAN)
    rank = np.full((s_count, d_count), NAN)
    if d_count < n:
        return vol, rank
    daily = _returns(close)
    defined = ~np.isnan(daily)
    x = np.where(defined, daily, 0.0)

    def window_sum(a: Array) -> Array:
        c = np.zeros((s_count, d_count + 1))
        np.cumsum(a, axis=1, out=c[:, 1:])
        out = np.full((s_count, d_count), NAN)
        out[:, n - 1 :] = c[:, n:] - c[:, : d_count + 1 - n]
        return out

    count = window_sum(defined.astype(float))
    total, squares = window_sum(x), window_sum(x * x)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = total / count
        var = (squares - count * mean * mean) / (count - 1)
        sd = np.sqrt(np.maximum(var, 0.0))
    vol = np.where(count >= MOMENTUM_MIN_RETURNS, sd, NAN)
    for t in range(n - 1, d_count):
        members = np.flatnonzero(universe[:, t])
        if len(members):
            rank[members, t] = percentile_ranks(vol[members, t])
    return vol, rank


# high52-v1: nearness to the 52-week high.
HIGH52_SESSIONS = 252
HIGH52_MIN_TRADED = 200


def high52_ranks(close: Array, high: Array, universe: Array) -> tuple[Array, Array]:
    """high52-v1 (docs/plans/high52-v1.md), using only data up to each day: close over
    the highest high of the last `HIGH52_SESSIONS` sessions including the day (at least
    `HIGH52_MIN_TRADED` traded), and its percentile among the day's universe (1 =
    nearest the high). NaN outside the universe or where an input is missing."""
    s_count, d_count = close.shape
    n = HIGH52_SESSIONS
    ratio = np.full((s_count, d_count), NAN)
    rank = np.full((s_count, d_count), NAN)
    if d_count < n:
        return ratio, rank
    traded = ~np.isnan(high)
    c = np.zeros((s_count, d_count + 1))
    np.cumsum(traded, axis=1, out=c[:, 1:])
    count = c[:, n:] - c[:, : d_count + 1 - n]
    windows = np.lib.stride_tricks.sliding_window_view(np.where(traded, high, -np.inf), n, axis=1)
    top = windows.max(axis=2)
    with np.errstate(invalid="ignore", divide="ignore"):
        r = close[:, n - 1 :] / top
    ratio[:, n - 1 :] = np.where((count >= HIGH52_MIN_TRADED) & (top > 0), r, NAN)
    for t in range(n - 1, d_count):
        members = np.flatnonzero(universe[:, t])
        if len(members):
            rank[members, t] = percentile_ranks(ratio[members, t])
    return ratio, rank


# reversal-v1: the week's losers.
REVERSAL_SESSIONS = 5


def reversal_ranks(close: Array, universe: Array) -> tuple[Array, Array]:
    """reversal-v1 (docs/plans/reversal-v1.md), using only data up to each day: the
    return over the last `REVERSAL_SESSIONS` sessions and its percentile among the day's
    universe (0 = fell most). The rank is NaN outside the universe or where a close is
    missing."""
    s_count, d_count = close.shape
    n = REVERSAL_SESSIONS
    ret = np.full((s_count, d_count), NAN)
    rank = np.full((s_count, d_count), NAN)
    if d_count <= n:
        return ret, rank
    with np.errstate(invalid="ignore", divide="ignore"):
        ret[:, n:] = close[:, n:] / close[:, :-n] - 1
    for t in range(n, d_count):
        members = np.flatnonzero(universe[:, t])
        if len(members):
            rank[members, t] = percentile_ranks(ret[members, t])
    return ret, rank


def sector_ranks(close: Array, nifty500: Array, sectors: Sequence[Array]) -> Array:
    """Strategies v3's sector rotation: for each stock and day, the strength rank
    (1 = strongest) of the sector index the stock follows; NaN where it follows none.

    Every `SECTOR_ASSIGN_EVERY` sessions each stock is assigned to the index whose daily
    returns in excess of Nifty 500's correlate most with the stock's own excess returns
    over the last `SECTOR_LOOKBACK_SESSIONS` (at least `SECTOR_MIN_RETURNS` of them, and
    a correlation of at least `SECTOR_MIN_CORRELATION`). Strength is the index's return
    over `SECTOR_STRENGTH_SESSIONS` minus Nifty 500's. Only data up to each day is used."""
    s_count, d_count = close.shape
    out = np.full((s_count, d_count), NAN)
    if not sectors or d_count == 0:
        return out
    index = np.vstack(sectors)  # (sectors, days)
    market = _returns(nifty500)
    stock_excess = _returns(close) - market
    index_excess = _returns(index) - market

    n = SECTOR_STRENGTH_SESSIONS
    strength = np.full(index.shape, NAN)
    with np.errstate(invalid="ignore", divide="ignore"):
        strength[:, n:] = index[:, n:] / index[:, :-n] - (nifty500[n:] / nifty500[:-n])
    # Rank 1 = strongest; NaN strength gets no rank.
    order = np.argsort(np.argsort(-np.nan_to_num(strength, nan=-np.inf), axis=0), axis=0)
    ranks = np.where(np.isnan(strength), NAN, order + 1.0)

    assigned = np.full(s_count, -1)
    for t in range(d_count):
        if (
            t >= SECTOR_LOOKBACK_SESSIONS
            and (t - SECTOR_LOOKBACK_SESSIONS) % SECTOR_ASSIGN_EVERY == 0
        ):
            window = slice(t - SECTOR_LOOKBACK_SESSIONS + 1, t + 1)
            assigned = _assign_sectors(stock_excess[:, window], index_excess[:, window])
        has = assigned >= 0
        out[has, t] = ranks[assigned[has], t]
    return out


def _assign_sectors(stocks: Array, sectors: Array) -> Array:
    """Index of the best-correlated sector per stock (rows of `stocks` against rows of
    `sectors`, over the days both have), or -1."""
    ok = ~np.isnan(stocks)
    x = np.where(ok, stocks, 0.0)
    w = ok.astype(float)
    y = np.nan_to_num(sectors, nan=0.0).T  # (days, sectors)
    n = w.sum(axis=1, keepdims=True)
    sx, sxx = x.sum(axis=1, keepdims=True), (x * x).sum(axis=1, keepdims=True)
    sy, syy, sxy = w @ y, w @ (y * y), x @ y
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = (n * sxy - sx * sy) / np.sqrt((n * sxx - sx * sx) * (n * syy - sy * sy))
    corr = np.where(np.isfinite(corr), corr, -np.inf)
    best = np.argmax(corr, axis=1)
    keep = (n[:, 0] >= SECTOR_MIN_RETURNS) & (
        corr[np.arange(len(best)), best] >= SECTOR_MIN_CORRELATION
    )
    return np.where(keep, best, -1)


def results_reactions(
    days: Sequence[date],
    symbols: Sequence[str],
    results: Mapping[str, Sequence[ResultsDate]] | None,
    close: Array,
    volume_ratio: Array,
    nifty500: Array,
) -> tuple[Array, Array] | None:
    """Strategies v3's post-results drift. For each results meeting, with `m` the first
    session on or after the meeting date and `r = m + 1`: on day `r`, the stock's return
    from the close of `m - 1` to the close of `r` minus Nifty 500's, and the higher of
    the volume ratios on `m` and `r`. NaN elsewhere."""
    if results is None:
        return None
    reaction = np.full(close.shape, NAN)
    volume = np.full(close.shape, NAN)
    ordinals = np.array([d.toordinal() for d in days])
    for k, symbol in enumerate(symbols):
        for meeting in results.get(symbol, ()):
            m = int(np.searchsorted(ordinals, meeting.meeting_date.toordinal()))
            r = m + 1
            if m < 1 or r >= len(days):
                continue
            before, after = close[k, m - 1], close[k, r]
            if np.isnan(before) or np.isnan(after):
                continue
            reaction[k, r] = after / before - nifty500[r] / nifty500[m - 1]
            ratios = volume_ratio[k, m : r + 1]
            if not np.all(np.isnan(ratios)):
                volume[k, r] = np.nanmax(ratios)
    return reaction, volume


def news_scores(
    days: Sequence[date],
    symbols: Sequence[str],
    news: Mapping[str, Sequence[DatedLabel]] | None,
) -> Array | None:
    """`app.news.labels.news_score` for every stock and day, at once."""
    if news is None:
        return None
    ordinals = np.array([d.toordinal() for d in days])
    total = np.zeros((len(symbols), len(days)))
    for k, symbol in enumerate(symbols):
        for label in news.get(symbol, ()):
            if label.sentiment == 0:
                continue
            weight, half_life = SCORE_WEIGHTS[label.event_type]
            day = label.day.toordinal()
            first = int(np.searchsorted(ordinals, day))
            last = int(
                np.searchsorted(ordinals, day + half_life * SCORE_HORIZON_HALF_LIVES, "right")
            )
            ages = ordinals[first:last] - day
            total[k, first:last] += label.sentiment * weight * np.power(0.5, ages / half_life)
    return np.clip(50.0 + SCORE_SCALE * total, 0.0, 100.0)


def results_sessions(
    days: Sequence[date],
    symbols: Sequence[str],
    results: Mapping[str, Sequence[ResultsDate]] | None,
) -> Array | None:
    """bool (stocks, days): the first session on or after each results meeting."""
    if results is None:
        return None
    out = np.zeros((len(symbols), len(days)), dtype=bool)
    ordinals = np.array([d.toordinal() for d in days])
    for k, symbol in enumerate(symbols):
        for meeting in results.get(symbol, ()):
            m = int(np.searchsorted(ordinals, meeting.meeting_date.toordinal()))
            if m < len(days):
                out[k, m] = True
    return out


# The momentum-crash guard (docs/plans/review-v1.md), fixed before any run: Nifty 500
# up at least 8% over 20 sessions while it was below its 200-day EMA at some point in
# the last 60 sessions, i.e. a violent rebound off a bear market, when beaten-down
# stocks snap back and leaders lag (Daniel and Moskowitz, "Momentum crashes", 2016).
CRASH_GUARD_RETURN = 0.08
CRASH_GUARD_RETURN_SESSIONS = 20
CRASH_GUARD_BELOW_SESSIONS = 60


def crash_guard_days(nifty500: Array) -> Array:
    """bool per day: the momentum-crash guard is on (no new entries)."""
    closes = _ffill(nifty500)
    n = len(closes)
    out = np.zeros(n, dtype=bool)
    defined = np.flatnonzero(~np.isnan(closes))
    if len(defined) == 0:
        return out
    first = int(defined[0])
    ema = np.full(n, NAN)
    if n - first >= 200:
        ema[first:] = [NAN if v is None else v for v in ind.ema(list(closes[first:]), 200)]
    below = closes < ema  # False where the EMA isn't defined yet
    for t in range(CRASH_GUARD_RETURN_SESSIONS, n):
        before = closes[t - CRASH_GUARD_RETURN_SESSIONS]
        if np.isnan(before) or np.isnan(closes[t]) or before <= 0:
            continue
        if closes[t] / before - 1 < CRASH_GUARD_RETURN:
            continue
        if below[max(0, t - CRASH_GUARD_BELOW_SESSIONS) : t + 1].any():
            out[t] = True
    return out


def results_blackout(
    days: Sequence[date],
    symbols: Sequence[str],
    results: Mapping[str, Sequence[ResultsDate]] | None,
) -> Array | None:
    if results is None:
        return None
    blocked = np.zeros((len(symbols), len(days)), dtype=bool)
    for k, symbol in enumerate(symbols):
        for t in blackout_signal_days(days, results.get(symbol, ())):
            blocked[k, t] = True
    return blocked


@dataclass(frozen=True)
class MarketState:
    """The market regime on a day, as the backtests and paper trading see it."""

    day: date
    regime: Regime
    # Spec section 3's regime filter is on: risk per trade is halved.
    risk_off: bool


def market_state(
    days: Sequence[date],
    nifty500: Mapping[date, float],
    nifty50: Mapping[date, float],
    vix: Mapping[date, float],
) -> MarketState | None:
    """The regime on the last of `days` (oldest first), from index closes."""
    if not days:
        return None
    regime = _regimes(_index_series(days, nifty500))[-1]
    risk_off = _risk_off(_index_series(days, nifty50), _index_series(days, vix))[-1]
    return MarketState(days[-1], regime, bool(risk_off))


_IST = ZoneInfo("Asia/Kolkata")


def fund_scores(
    days: Sequence[date],
    symbols: Sequence[str],
    fundamentals: Mapping[str, Sequence[Quarter]] | None,
    raw_close: Array,
) -> Array | None:
    """fund-v1 per stock and day, point in time (docs/plans/sections-v1.md): scored on
    each day a filing was published, from the filings published up to that day and the
    raw close of that day, and used from the next session until the next filing. NaN
    before the first score, when there is too little data, and once the newest quarter
    ended more than `STALE_DAYS` ago; a hard reject (qualified audit opinion) scores 0."""
    if fundamentals is None:
        return None
    out = np.full((len(symbols), len(days)), NAN)
    for s, symbol in enumerate(symbols):
        rows = fundamentals.get(symbol)
        if not rows:
            continue
        traded = [int(t) for t in np.flatnonzero(~np.isnan(raw_close[s]))]
        traded_days = [days[t] for t in traded]
        published = sorted({q.disseminated_at.date() for q in rows})
        for k, filed in enumerate(published):
            quarters = known_quarters(
                rows, datetime.combine(filed + timedelta(days=1), time(0), _IST)
            )
            first = bisect_right(days, filed)  # the next session
            last = bisect_right(days, published[k + 1]) if k + 1 < len(published) else len(days)
            if first >= last or not quarters:
                continue
            dates = {q.disseminated_at.date() for q in quarters[-20:]} | {filed}
            closes: dict[date, float] = {}
            for d in dates:
                # The raw close on or before the day.
                i = bisect_right(traded_days, d) - 1
                if i >= 0:
                    closes[d] = float(raw_close[s, traded[i]])
            scored = score_with_history(quarters, filed, closes)
            value = 0.0 if scored.rejected else scored.score
            if value is None:
                continue
            stale_from = quarters[-1].period_end + timedelta(days=STALE_DAYS + 1)
            for t in range(first, last):
                if days[t] >= stale_from:
                    break
                out[s, t] = value
    return out


def earnings_yields(
    days: Sequence[date],
    symbols: Sequence[str],
    fundamentals: Mapping[str, Sequence[Quarter]] | None,
    raw_close: Array,
    close: Array,
) -> Array | None:
    """value-trend-v1 (docs/plans/value-trend-v1.md): trailing-four-quarter profit per
    share over the price, point in time. The inverse of `pe_ratio` at the raw close on
    the day a filing is published, used from the next session and carried forward by the
    adjusted price change (so a split between filings does not distort it). NaN when the
    trailing profit is not positive or can't be known, and once the newest quarter ended
    more than `STALE_DAYS` ago."""
    if fundamentals is None:
        return None
    out = np.full((len(symbols), len(days)), NAN)
    for s, symbol in enumerate(symbols):
        rows = fundamentals.get(symbol)
        if not rows:
            continue
        traded = [int(t) for t in np.flatnonzero(~np.isnan(raw_close[s]))]
        traded_days = [days[t] for t in traded]
        published = sorted({q.disseminated_at.date() for q in rows})
        for k, filed in enumerate(published):
            quarters = known_quarters(
                rows, datetime.combine(filed + timedelta(days=1), time(0), _IST)
            )
            first = bisect_right(days, filed)  # the next session
            last = bisect_right(days, published[k + 1]) if k + 1 < len(published) else len(days)
            i = bisect_right(traded_days, filed) - 1  # the raw close on or before the day
            if first >= last or not quarters or i < 0:
                continue
            at = traded[i]
            pe = pe_ratio(quarters, float(raw_close[s, at]))
            base = close[s, at]
            if pe is None or pe <= 0 or np.isnan(base):
                continue
            stale_from = quarters[-1].period_end + timedelta(days=STALE_DAYS + 1)
            for t in range(first, last):
                if days[t] >= stale_from:
                    break
                if not np.isnan(close[s, t]) and close[s, t] > 0:
                    out[s, t] = base / close[s, t] / pe
    return out


def value_ranks(earnings_yield: Array, universe: Array) -> Array:
    """Each day's percentile of the earnings yield among the universe stocks that have
    one, 0 = cheapest (highest yield). NaN outside the universe or with no yield."""
    rank = np.full(earnings_yield.shape, NAN)
    for t in range(earnings_yield.shape[1]):
        members = np.flatnonzero(universe[:, t])
        if len(members):
            rank[members, t] = percentile_ranks(-earnings_yield[members, t])
    return rank


# fundamentals-in-strategies-v1: a filing counts as this season's results for this many
# calendar days after it is published, and the year-earlier quarter ended 350 to 380 days
# before the newest one.
RESULTS_FRESH_DAYS = 10
_YEAR_BEFORE = (350, 380)


def year_on_year_growth(quarters: Sequence[Quarter]) -> float | None:
    """1.0 when the newest of `quarters` (as `known_quarters` gives them) had net profit
    above 0 and above the same quarter a year earlier, and revenue above it too; 0.0
    when that quarter is known and the test fails; None when it can't be judged."""
    if not quarters:
        return None
    newest = quarters[-1]
    earlier = [
        q
        for q in quarters[:-1]
        if _YEAR_BEFORE[0] <= (newest.period_end - q.period_end).days <= _YEAR_BEFORE[1]
    ]
    if not earlier:
        return None
    before = earlier[-1]
    values = (newest.net_profit, before.net_profit, newest.revenue, before.revenue)
    if any(v is None for v in values) or units_mismatch(newest) or units_mismatch(before):
        return None
    profit, profit_before, sales, sales_before = (float(v) for v in values)  # type: ignore[arg-type]
    return float(profit > 0 and profit > profit_before and sales > sales_before)


def results_growth(
    days: Sequence[date],
    symbols: Sequence[str],
    fundamentals: Mapping[str, Sequence[Quarter]] | None,
) -> Array | None:
    """`year_on_year_growth` of the newest quarter known, point in time like `fund_scores`:
    a filing published on day `d` is used from the first session after `d`, and only on
    sessions up to `RESULTS_FRESH_DAYS` calendar days after `d` (this season's results).
    NaN elsewhere. None = no results loaded."""
    if fundamentals is None:
        return None
    out = np.full((len(symbols), len(days)), NAN)
    for s, symbol in enumerate(symbols):
        rows = fundamentals.get(symbol)
        if not rows:
            continue
        published = sorted({q.disseminated_at.date() for q in rows})
        for k, filed in enumerate(published):
            quarters = known_quarters(
                rows, datetime.combine(filed + timedelta(days=1), time(0), _IST)
            )
            # Only a filing of the newest quarter is this season's results (not a late
            # revision of an older one).
            if not quarters or quarters[-1].disseminated_at.date() != filed:
                continue
            value = year_on_year_growth(quarters)
            if value is None:
                continue
            first = bisect_right(days, filed)  # the next session
            last = bisect_right(days, published[k + 1]) if k + 1 < len(published) else len(days)
            fresh_until = filed + timedelta(days=RESULTS_FRESH_DAYS)
            for t in range(first, last):
                if days[t] > fresh_until:
                    break
                out[s, t] = value
    return out


# multifactor-v1 (docs/plans/multifactor-v1.md). Quality measures, clipped so a filing in
# odd units can't dominate a rank.
QUALITY_CLIP = (-1.0, 2.0)
QUALITY_MEASURES = ("profitability", "safety", "cash_conversion", "growth")


def _clip(value: float | None) -> float:
    if value is None:
        return NAN
    return float(min(max(value, QUALITY_CLIP[0]), QUALITY_CLIP[1]))


def quality_facts(quarters: Sequence[Quarter], as_of: date) -> tuple[float, float, float, float]:
    """(profitability, safety, cash conversion, growth) from the quarters known on
    `as_of`, NaN where a measure can't be had: ROCE (ROE for a bank or NBFC), minus
    debt/equity, the latest financial year's operating cash flow over its profit, and
    trailing profit growth on a year earlier. Banks and NBFCs have only profitability and
    growth (borrowing is their business)."""
    h = health(quarters, as_of, None)
    financial = bool(quarters) and quarters[-1].financial
    profitability = h.roe if financial else h.roce
    safety = None if financial or h.debt_equity is None else -h.debt_equity
    cash = None
    if not financial and h.cash_flow:
        year = h.cash_flow[0]
        if year.profit and year.profit > 0 and (as_of - year.year_end).days <= 400:
            cash = year.operating_cash_flow / year.profit
    growth_ = None
    if not any(units_mismatch(q) for q in quarters[-8:]):
        now, before = ttm(quarters, "net_profit"), ttm(quarters, "net_profit", 4)
        if now is not None and before is not None and before > 0:
            growth_ = now / before - 1
    return (
        NAN if profitability is None else float(profitability),
        _clip(safety),
        _clip(cash),
        _clip(growth_),
    )


def quality_measures(
    days: Sequence[date],
    symbols: Sequence[str],
    fundamentals: Mapping[str, Sequence[Quarter]] | None,
) -> Array | None:
    """(measure, stocks, days) of `quality_facts`, point in time like `fund_scores`:
    scored on each day a filing is published from the filings published up to that day,
    used from the next session until the next filing, NaN once the newest quarter ended
    more than `STALE_DAYS` ago. None = no results loaded."""
    if fundamentals is None:
        return None
    out = np.full((len(QUALITY_MEASURES), len(symbols), len(days)), NAN)
    for s, symbol in enumerate(symbols):
        rows = fundamentals.get(symbol)
        if not rows:
            continue
        published = sorted({q.disseminated_at.date() for q in rows})
        for k, filed in enumerate(published):
            quarters = known_quarters(
                rows, datetime.combine(filed + timedelta(days=1), time(0), _IST)
            )
            first = bisect_right(days, filed)  # the next session
            last = bisect_right(days, published[k + 1]) if k + 1 < len(published) else len(days)
            if first >= last or not quarters:
                continue
            facts = quality_facts(quarters, filed)
            if all(np.isnan(f) for f in facts):
                continue
            stale_from = quarters[-1].period_end + timedelta(days=STALE_DAYS + 1)
            end = first
            while end < last and days[end] < stale_from:
                end += 1
            for i, f in enumerate(facts):
                out[i, s, first:end] = f
    return out


def _mean_of_ranks(ranks: Sequence[Array], required: Sequence[int], at_least: int) -> Array:
    """Mean of the defined ranks per stock and day, NaN unless the `required` ranks are
    defined and at least `at_least` in all."""
    stack = np.stack(ranks)
    defined = ~np.isnan(stack)
    count = defined.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(defined, stack, 0.0).sum(axis=0) / count
    ok = count >= at_least
    for i in required:
        ok &= defined[i]
    return np.where(ok, mean, NAN)


def _rank_within(values: Array, universe: Array) -> Array:
    rank = np.full(values.shape, NAN)
    for t in range(values.shape[1]):
        members = np.flatnonzero(universe[:, t])
        if len(members):
            rank[members, t] = percentile_ranks(values[members, t])
    return rank


def quality_ranks(measures: Array, universe: Array) -> Array:
    """The quality rank (1 = best): each measure ranked among the day's universe stocks
    that have it, averaged (profitability and at least one other needed), and that
    average ranked again. NaN outside the universe."""
    ranks = [_rank_within(measures[i], universe) for i in range(len(QUALITY_MEASURES))]
    return _rank_within(_mean_of_ranks(ranks, required=(0,), at_least=2), universe)


def multifactor_ranks(
    universe: Array,
    momentum: Array,
    quality: Array | None,
    cheapness: Array | None,
    high52: Array,
    calm: Array,
) -> Array | None:
    """The multi-factor rank (1 = best): the mean of the stock's momentum, quality,
    cheapness (1 - value rank), 52-week-high and calm (1 - volatility rank) ranks it has,
    momentum and quality required, ranked among the day's universe. None without
    results loaded."""
    if quality is None:
        return None
    parts = [momentum, quality, high52, calm]
    if cheapness is not None:
        parts.append(cheapness)
    return _rank_within(_mean_of_ranks(parts, required=(0, 1), at_least=2), universe)


# delivery-v1 (docs/plans/delivery-v1.md): the delivered volume's recent average against
# its longer average, each needing most of its sessions known.
DELIVERY_SHORT = 20
DELIVERY_LONG = 120
DELIVERY_MIN_SHARE = 0.75


def delivery_shares(
    days: Sequence[date],
    symbols: Sequence[str],
    delivery: Mapping[str, Mapping[date, float]] | None,
) -> Array | None:
    """The delivered share of each stock's volume per day (0-1), NaN where NSE's file
    has no row. None = no delivery position loaded."""
    if delivery is None:
        return None
    index = {d: i for i, d in enumerate(days)}
    out = np.full((len(symbols), len(days)), NAN)
    for s, symbol in enumerate(symbols):
        for d, share in delivery.get(symbol, {}).items():
            t = index.get(d)
            if t is not None and 0.0 <= share <= 1.0:
                out[s, t] = share
    return out


def _trailing_mean(values: Array, n: int) -> Array:
    """Mean of the defined values over the last `n` sessions including the day, NaN
    unless at least `DELIVERY_MIN_SHARE` of them are defined."""
    s_count, d_count = values.shape
    out = np.full((s_count, d_count), NAN)
    if d_count < n:
        return out
    defined = ~np.isnan(values)
    total, count = np.zeros((s_count, d_count + 1)), np.zeros((s_count, d_count + 1))
    np.cumsum(np.where(defined, values, 0.0), axis=1, out=total[:, 1:])
    np.cumsum(defined, axis=1, out=count[:, 1:])
    window_total = total[:, n:] - total[:, :-n]
    window_count = count[:, n:] - count[:, :-n]
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = window_total / window_count
    out[:, n - 1 :] = np.where(window_count >= DELIVERY_MIN_SHARE * n, mean, NAN)
    return out


def delivery_ratios(delivery_pct: Array, volume: Array) -> Array:
    """The delivered volume (share x the day's adjusted volume, so a split does not
    distort it) averaged over the last `DELIVERY_SHORT` sessions, over its average over
    the last `DELIVERY_LONG`. Only data up to each day. NaN when either is unknown or the
    longer average is 0."""
    delivered = delivery_pct * volume
    short = _trailing_mean(delivered, DELIVERY_SHORT)
    long = _trailing_mean(delivered, DELIVERY_LONG)
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = short / long
    return np.where(np.isfinite(ratio), ratio, NAN)


def shareholding_series(
    days: Sequence[date],
    symbols: Sequence[str],
    shareholding: Mapping[str, Sequence[Holding]] | None,
) -> tuple[Array, Array, Array] | None:
    """shareholding-v1, point in time: per stock and day the pledge (% of the promoters'
    holding) and the year's change in promoter % and in FII + DII % (percentage points),
    from the filings broadcast up to the day before. A filing broadcast on day F counts
    from the first session after F, as `fund_scores` treats results filings. NaN where
    unknown."""
    if shareholding is None:
        return None
    shape = (len(symbols), len(days))
    pledge, promoter, institutions = np.full(shape, NAN), np.full(shape, NAN), np.full(shape, NAN)
    for s, symbol in enumerate(symbols):
        rows = shareholding.get(symbol)
        if not rows:
            continue
        published = sorted({h.broadcast_at.astimezone(_IST).date() for h in rows})
        for k, filed in enumerate(published):
            first = bisect_right(days, filed)  # the next session
            last = bisect_right(days, published[k + 1]) if k + 1 < len(published) else len(days)
            if first >= last:
                continue
            t = trend(
                known_holdings(rows, datetime.combine(filed + timedelta(days=1), time(0), _IST))
            )
            if t.latest is None:
                continue
            for out, value in (
                (pledge, t.latest.pledge_pct),
                (promoter, t.promoter_change),
                (institutions, t.institution_change),
            ):
                if value is not None:
                    out[s, first:last] = value
    return pledge, promoter, institutions

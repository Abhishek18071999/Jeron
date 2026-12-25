"""Turn an engine order into a spec section 4 signal.

The engine decides (entry condition, stop, sizing, every risk rule); this module
writes the decision down in the signal schema, with the reasons, targets and the
strategy's backtest record. Pure module: the paper job supplies the inputs.
"""

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from app.backtest.costs import CostModel
from app.backtest.engine import Order, PortfolioRules
from app.backtest.market import Market
from app.backtest.strategies import TIERS, Params, Strategy, Tier, params_label
from app.data.events import event_risk
from app.signals.schema import BacktestStats, Signal

IST = ZoneInfo("Asia/Kolkata")
MARKET_CLOSE = time(15, 30)
# Expected holding per tier, in sessions (spec section 1: swing 3-15 trading days,
# positional 1-6 months, investing 6-12+ months).
HOLDING = {Tier.SWING: (3, 15), Tier.POSITIONAL: (21, 126), Tier.INVEST: (126, 252)}
# Conviction 1-5 from the technical score: below 60, 60s, 70s, 80s, 90 and above.
CONVICTION_STEPS = (60.0, 70.0, 80.0, 90.0)


def _d(value: float, places: str = "0.01") -> Decimal:
    return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _rs(value: float) -> str:
    return f"₹{value:,.2f}"


def conviction(score: float) -> int:
    return 1 + sum(score >= step for step in CONVICTION_STEPS)


def backtest_stats(summary: dict[str, Any]) -> BacktestStats:
    """The out-of-sample record of a stored backtest run (`BacktestRun.summary`)."""
    oos = summary["out_of_sample"]
    trades, curve = oos["trades"], oos["curve"]
    pf = trades["profit_factor"]
    first, last = summary["periods"]["out_of_sample"]
    return BacktestStats(
        trades=trades["trades"],
        win_rate=_d(trades["win_rate"], "0.0001"),
        avg_R=_d(trades["avg_r"], "0.0001"),
        expectancy_R=_d(trades["expectancy_r"], "0.0001"),
        profit_factor=None if pf in (None, "inf") else _d(pf, "0.0001"),
        max_drawdown_pct=_d(curve["max_drawdown_pct"]),
        period=f"{first} to {last} (out of sample, after costs)",
    )


@dataclass(frozen=True)
class SignalContext:
    strategy: Strategy
    params: Params
    rules: PortfolioRules
    costs: CostModel
    backtest: BacktestStats
    research_only: bool
    created_at: datetime
    next_session: date  # the entry zone is valid for this session only
    notes: list[str] = field(default_factory=list)
    # The market's money and clock (decision 0021): India's by default; the US
    # instance's paper job passes "$", New York time and 16:00.
    currency_symbol: str = "₹"
    timezone: ZoneInfo = IST
    market_close: time = MARKET_CLOSE
    # India's stocks can lock at a circuit; US stocks have no daily price band.
    price_bands: bool = True


def _value(a: Any, s: int, t: int) -> float:
    return float(a[s, t])


def reasons(m: Market, s: int, t: int, strategy: Strategy, params: Params) -> list[str]:
    """3-5 plain-language reasons: the strategy's condition first, then the trend and
    the technical score."""
    c, f = _value(m.close, s, t), _value(m.factor, s, t)
    raw = c / f
    out: list[str] = []
    if strategy.key == "breakout-52w":
        out.append(
            f"Closed at {_rs(raw)}, above the previous 52-week high of "
            f"{_rs(_value(m.prior_high_52w, s, t) / f)}"
        )
        out.append(
            f"Volume {_value(m.volume_ratio, s, t):.1f}x its 20-day average "
            f"(needs {params['volume_x']:g}x)"
        )
    elif strategy.key == "score-swing":
        prev = float(m.score[s, t - 1]) if t > 0 else math.nan
        before = "" if math.isnan(prev) else f" from {prev:.1f}"
        out.append(
            f"Technical score rose to {_value(m.score, s, t):.1f}{before}, crossing "
            f"{params['min_score']:g}"
        )
    elif strategy.key == "pullback-trend":
        out.append(
            f"RSI(14) turned back up to {_value(m.rsi14, s, t):.1f} after dipping below "
            f"{params['rsi_level']:g}"
        )
        out.append(f"Trend is strong: ADX(14) {_value(m.adx14, s, t):.1f}")
    elif strategy.key == "quality-trend" and m.fund_score is not None:
        out.append(
            f"Fundamental score (fund-v1) {_value(m.fund_score, s, t):.1f} of 100 from its "
            f"latest results (needs {params['min_fund']:g})"
        )
        out.append("Long-term uptrend: close above the 50-day EMA, the 50-day above the 200-day")
    elif strategy.key == "momentum" and m.mom_rank is not None and m.mom_return is not None:
        out.append(
            f"Momentum leader: rank {_value(m.mom_rank, s, t):.2f} in the universe "
            f"(needs {params['min_rank']:g}), checked on the first session of the month"
        )
        out.append(f"Rose {_value(m.mom_return, s, t) * 100:.0f}% from a year ago to a month ago")
    elif strategy.key == "fip-momentum" and m.mom_rank is not None and m.fip_id is not None:
        out.append(
            f"Momentum leader: rank {_value(m.mom_rank, s, t):.2f} in the universe "
            f"(needs {params['min_rank']:g}), checked on the first session of the month"
        )
        out.append(
            f"Rose smoothly: information discreteness {_value(m.fip_id, s, t):.2f}, in the "
            "most continuous third of the momentum leaders"
        )
    elif strategy.key == "low-vol" and m.vol_rank is not None and m.volatility is not None:
        out.append(
            f"Among the calmest stocks: volatility rank {_value(m.vol_rank, s, t):.2f} in the "
            "universe (needs 0.10 or less), checked on the first session of the month"
        )
        out.append(
            f"Daily moves of {_value(m.volatility, s, t) * 100:.2f}% on average (standard "
            "deviation over a year)"
        )
    elif strategy.key == "high52" and m.high52_rank is not None and m.high52_ratio is not None:
        out.append(
            f"Near its 52-week high: close {_value(m.high52_ratio, s, t) * 100:.1f}% of the "
            f"high, rank {_value(m.high52_rank, s, t):.2f} in the universe (needs "
            f"{params['min_rank']:g}), checked on the first session of the month"
        )
    elif (
        strategy.key == "value-trend" and m.value_rank is not None and m.earnings_yield is not None
    ):
        out.append(
            "Cheap against its earnings: earnings yield "
            f"{_value(m.earnings_yield, s, t) * 100:.1f}%, value rank "
            f"{_value(m.value_rank, s, t):.2f} in the universe (needs 0.20 or "
            "less), checked on the first session of the month"
        )
        if m.mom_return is not None:
            out.append(f"Rising: 12-1 return {_value(m.mom_return, s, t) * 100:+.0f}%")
    elif (
        strategy.key == "residual-momentum"
        and m.resmom_rank is not None
        and m.resmom_score is not None
    ):
        out.append(
            f"Residual momentum leader: rank {_value(m.resmom_rank, s, t):.2f} in the "
            f"universe (needs {params['min_rank']:g}), checked on the first session of the month"
        )
        out.append(
            f"Rose on its own, beyond what Nifty 500 explains: residual score "
            f"{_value(m.resmom_score, s, t):.1f} over the 12-1 window"
        )
    elif (
        strategy.key == "momentum-quality"
        and m.mom_rank is not None
        and m.mom_return is not None
        and m.fund_score is not None
    ):
        out.append(
            f"Momentum leader: rank {_value(m.mom_rank, s, t):.2f} in the universe "
            f"(needs {params['min_rank']:g}), checked on the first session of the month"
        )
        out.append(f"Rose {_value(m.mom_return, s, t) * 100:.0f}% from a year ago to a month ago")
        out.append(
            f"Backed by results: fundamental score (fund-v1) {_value(m.fund_score, s, t):.1f} "
            f"of 100 (needs {params['min_fund']:g})"
        )
    elif strategy.key == "accumulation" and m.delivery_ratio is not None:
        if m.prior_high_50 is not None:
            out.append(
                f"Closed at {_rs(raw)}, above the previous 10-week high of "
                f"{_rs(_value(m.prior_high_50, s, t) / f)}"
            )
        out.append(
            f"Delivered volume {_value(m.delivery_ratio, s, t):.1f}x its six-month average "
            f"(needs {params['min_ratio']:g}x)"
        )
        if m.delivery_pct is not None:
            out.append(f"{_value(m.delivery_pct, s, t) * 100:.0f}% of the day's volume delivered")
    elif strategy.key == "multifactor" and m.mf_rank is not None:
        out.append(
            f"Multi-factor leader: rank {_value(m.mf_rank, s, t):.2f} in the universe "
            f"(needs {params['min_rank']:g}), checked on the first session of the month"
        )
        if m.quality_rank is not None:
            out.append(
                f"Quality rank {_value(m.quality_rank, s, t):.2f} (return on capital, debt, "
                "cash flow and profit growth from its published results)"
            )
        if m.mom_rank is not None:
            out.append(f"Momentum rank {_value(m.mom_rank, s, t):.2f}")
    elif strategy.key == "earnings-drift" and m.results_reaction is not None:
        out.append(
            f"Beat Nifty 500 by {_value(m.results_reaction, s, t) * 100:.1f}% on its results "
            f"(needs {params['min_jump'] * 100:g}%)"
        )
        out.append("The quarter's profit and revenue both grew on the same quarter a year earlier")
    elif strategy.key == "reversal" and m.rev_rank is not None and m.rev_return is not None:
        out.append(
            f"Fell {-_value(m.rev_return, s, t) * 100:.1f}% in 5 sessions: rank "
            f"{_value(m.rev_rank, s, t):.2f} in the universe (needs {params['max_rank']:g} "
            "or less)"
        )
        out.append("No results in the last 5 sessions and no recent bad news behind the fall")
    ema200 = _value(m.ema200, s, t)
    if not math.isnan(ema200) and c > ema200:
        out.append(f"Above its 200-day EMA ({_rs(ema200 / f)}): long-term uptrend")
    ema20, ema50 = _value(m.ema20, s, t), _value(m.ema50, s, t)
    if not math.isnan(ema20) and not math.isnan(ema50) and ema20 > ema50 and len(out) < 4:
        out.append("20-day EMA above the 50-day EMA: medium-term uptrend")
    out.append(f"Technical score (tech-v1) {_value(m.score, s, t):.1f} of 100")
    atr = _value(m.atr14, s, t)
    if len(out) < 3:
        out.append(f"Daily range (ATR 14) is {atr / c * 100:.1f}% of the price")
    return out[:5]


def build_signal(
    m: Market, order: Order, ctx: SignalContext, signal_id: UUID | None = None
) -> Signal:
    """The signal for an order the engine placed at the close of `order.signal_day`.
    Raises `pydantic.ValidationError` if the result breaks the schema."""
    s, t = order.s, order.signal_day
    strategy, costs = ctx.strategy, ctx.costs

    def money(value: float) -> str:
        return f"{ctx.currency_symbol}{value:,.2f}"

    tier = TIERS[strategy.tier]
    rules = tier.apply(ctx.rules)
    f = _value(m.factor, s, t)
    close = _value(m.close, s, t) / f
    atr = _value(m.atr14, s, t) / f
    stop = order.stop / f
    zone_high = order.zone_high / f
    # engine-v2 accounts buy at the top of the zone if the day trades down to it.
    zone_miss = (
        f"stays above {money(zone_high)} all day"
        if rules.zone_touch_fill
        else f"opens above {money(zone_high)}"
    )
    risk = close - stop
    t1, t2 = close + rules.t1_r * risk, close + rules.t2_r * risk
    shares = order.raw_shares
    slip = order.slippage_pct / 100

    def reward_risk(target: float) -> float:
        # As the engine checks it: from the signal close, after estimated charges and
        # slippage on both sides.
        round_trip = (
            costs.charges(close * shares, "buy").total
            + costs.charges(target * shares, "sell").total
            + 2 * slip * close * shares
        )
        return ((target - close) * shares - round_trip) / (risk * shares + round_trip)

    day = m.days[t]
    time_stop = tier.time_stop_sessions
    one_r = close + rules.breakeven_r * risk
    return Signal(
        signal_id=signal_id or uuid4(),
        created_at=ctx.created_at,
        data_as_of=datetime.combine(day, ctx.market_close, ctx.timezone),
        ticker=m.symbols[s],
        setup_name=strategy.name,
        strategy_version=f"{strategy.version} ({params_label(ctx.params)})",
        tier=strategy.tier.value,
        direction="long",
        why=reasons(m, s, t, strategy, ctx.params),
        entry_zone={
            "low": _d(close),
            "high": _d(zone_high),
            "valid_until": ctx.next_session,
        },
        stop={
            "price": _d(stop),
            "type": "ATR",
            "reason": (
                f"{ctx.params['stop_atr']:g} x ATR(14) ({money(atr)}) below the signal close "
                f"{money(close)}"
            ),
        },
        targets={
            "t1": _d(t1),
            "t2": _d(t2),
            "basis": (
                f"+{rules.t1_r:g}R and +{rules.t2_r:g}R from the signal close, R = "
                f"{money(risk)}; after a fill, T1 is +{rules.t1_r:g}R from the fill price"
            ),
        },
        risk_reward_t1=_d(reward_risk(t1)),
        risk_reward_t2=_d(reward_risk(t2)),
        expected_holding={
            "min_days": HOLDING[strategy.tier][0],
            "max_days": HOLDING[strategy.tier][1],
        },
        shares=shares,
        capital_at_risk=_d((zone_high - stop) * shares),
        exit_plan=(
            f"Stop to breakeven once a close is at or above +{rules.breakeven_r:g}R "
            f"({money(one_r)}); book 50% at T1; trail the rest by {rules.trail_atr:g} x ATR(14) "
            "on closing basis, selling at the next open"
            + (f". {strategy.exit_rule.rstrip('.')}" if strategy.exit_rule else "")
        ),
        time_stop_days=time_stop,
        invalidation=(
            f"Don't buy on {ctx.next_session} if it opens at or below the stop "
            f"({money(stop)}), {zone_miss}"
            + (", or is locked at the upper circuit" if ctx.price_bands else "")
            + ". After entry, a trade at or below the stop ends the idea; "
            f"exit at the next open if it hasn't closed at +{rules.breakeven_r:g}R within "
            f"{time_stop} sessions."
        ),
        event_risk=event_risk(
            None if m.results is None else m.results.get(m.symbols[s], ()),
            m.days[t],
            m.results_updated,
        ),
        conviction=conviction(order.score),
        brains_breakdown={
            "technical": _d(order.score, "0.1"),
            "fundamental": (
                None
                if m.fund_score is None or math.isnan(float(m.fund_score[s, t]))
                else _d(float(m.fund_score[s, t]), "0.1")
            ),
            "news": None if m.news_score is None else _d(float(m.news_score[s, t]), "0.1"),
            "combined": _d(order.score, "0.1"),
        },
        backtest_stats=ctx.backtest,
        research_only=ctx.research_only,
        notes=list(ctx.notes),
    )

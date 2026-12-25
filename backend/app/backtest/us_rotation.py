"""A monthly fund-rotation simulator for the US instance's first study
(docs/plans/us-strategies-v1.md, `sector-trend-us-v1`). Pure: no database, no network.

Research only, never saved as a run: the engine (`app/backtest/engine.py`) judges
strategies, with stops and risk sizing; this simulates the pre-registered portfolio
rules plainly, so the idea can be read before the US engine exists (US3).

How an account moves, session by session:
1. At the open: Indian tax due (paid at the end of each financial year) is taken from
   cash, selling holdings pro rata when cash is short; then the orders decided at the
   last rebalance fill, sells first, at the open less slippage (buys: plus), in whole
   shares, with US costs (`UsCostModel`).
2. Ex-dividend days credit the dividend of each share held at the last close, less
   the 25% US tax withheld.
3. Cash earns the 13-week T-bill rate for the calendar days since the last session.
4. At the close of a rebalance day (the first session of a month) the rule picks the
   target weights the next open trades to.

Shares are kept in lots (first in, first out) so every sale's gain and holding period
feed the Indian tax estimate (`costs_us.estimate_us_share_tax`). Gains are in dollars:
Indian law taxes rupee gains, which a falling rupee makes larger; that is left out.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import numpy.typing as npt

from app.backtest.costs import financial_year
from app.backtest.costs_us import (
    UsCostModel,
    UsSale,
    UsShareTaxRules,
    dividend_withheld,
    estimate_us_share_tax,
    long_term_from,
)

Array = npt.NDArray[np.float64]


@dataclass(frozen=True)
class Prices:
    """Daily data on one calendar (`days`), one row per fund (`symbols`). Prices are
    split-adjusted and not dividend-adjusted; NaN before a fund is listed. `dividend` is
    per share on ex-dates, else 0. `cash_rate` is the T-bill rate, % a year."""

    days: list[date]
    symbols: list[str]
    open: Array
    close: Array
    dividend: Array
    cash_rate: Array

    def total_return_index(self) -> Array:
        """Each fund's close with dividends reinvested, 1.0 on its first day."""
        tr = np.full_like(self.close, np.nan)
        for s in range(len(self.symbols)):
            level = np.nan
            for t in range(len(self.days)):
                c = self.close[s, t]
                if np.isnan(c):
                    continue
                if np.isnan(level):
                    level = 1.0
                else:
                    prev = self.close[s, t - 1]
                    if not np.isnan(prev) and prev > 0:
                        level *= (c + self.dividend[s, t]) / prev
                tr[s, t] = level
        return tr


# The target weights (fund index -> weight) a rule picks at the close of day t.
Rule = Callable[[Prices, int], dict[int, float]]


def first_sessions_of_month(days: list[date]) -> list[bool]:
    return [t == 0 or d.month != days[t - 1].month for t, d in enumerate(days)]


@dataclass
class Lot:
    bought: date
    shares: int
    cost: float  # dollars, buy charges included


@dataclass
class Trade:
    day: date
    symbol: str
    side: str
    shares: int
    price: float
    charges: float


@dataclass
class Result:
    days: list[date]
    equity: Array  # each session's close, holdings at the close plus cash
    invested: Array  # share of equity in funds at each close
    trades: list[Trade] = field(default_factory=list)
    sales: list[UsSale] = field(default_factory=list)
    dividends_gross: list[tuple[date, float]] = field(default_factory=list)
    interest: list[tuple[date, float]] = field(default_factory=list)
    withheld: float = 0.0
    tax_paid: float = 0.0
    costs: float = 0.0
    # Selling everything at the last close and paying the remaining Indian tax.
    liquidation_value: float = 0.0
    final_tax: float = 0.0

    @property
    def after_tax_wealth(self) -> float:
        return self.liquidation_value - self.final_tax


@dataclass(frozen=True)
class StudySettings:
    capital: float = 10_000.0
    slippage_pct: float = 0.05
    # A kept fund trades back to its target only when this far (weight) from it.
    band: float = 0.05
    # False: only buys (buy and hold; dividends and cash go to funds below target).
    allow_sells: bool = True
    pay_indian_tax: bool = True
    costs: UsCostModel = field(default_factory=UsCostModel)
    tax: UsShareTaxRules = field(default_factory=UsShareTaxRules)


class _Account:
    def __init__(self, prices: Prices, settings: StudySettings, result: Result) -> None:
        self.p, self.s, self.r = prices, settings, result
        self.cash = settings.capital
        self.lots: dict[int, list[Lot]] = {i: [] for i in range(len(prices.symbols))}

    def shares(self, i: int) -> int:
        return sum(lot.shares for lot in self.lots[i])

    def value(self, prices: Array, t: int) -> float:
        total = 0.0
        for i in self.lots:
            n = self.shares(i)
            if n:
                total += n * float(prices[i, t])
        return total

    def buy(self, i: int, n: int, t: int) -> None:
        if n <= 0:
            return
        price = float(self.p.open[i, t]) * (1 + self.s.slippage_pct / 100)
        day = self.p.days[t]
        while n > 0:
            charges = self.s.costs.charges(n * price, "buy", shares=n, day=day).total
            if n * price + charges <= self.cash:
                break
            n -= 1
        if n <= 0:
            return
        self.cash -= n * price + charges
        self.lots[i].append(Lot(day, n, n * price + charges))
        self.r.costs += charges + n * price * self.s.slippage_pct / 100
        self.r.trades.append(Trade(day, self.p.symbols[i], "buy", n, price, charges))

    def sell(self, i: int, n: int, t: int, price: float | None = None) -> None:
        n = min(n, self.shares(i))
        if n <= 0:
            return
        base = float(self.p.open[i, t]) if price is None else price
        fill = base * (1 - self.s.slippage_pct / 100)
        day = self.p.days[t]
        charges = self.s.costs.charges(n * fill, "sell", shares=n, day=day).total
        self.cash += n * fill - charges
        self.r.costs += charges + n * base * self.s.slippage_pct / 100
        self.r.trades.append(Trade(day, self.p.symbols[i], "sell", n, fill, charges))
        left = n
        while left > 0:
            lot = self.lots[i][0]
            take = min(left, lot.shares)
            cost = lot.cost * take / lot.shares
            proceeds = (n * fill - charges) * take / n
            self.r.sales.append(
                UsSale(day, proceeds - cost, long_term=day >= long_term_from(lot.bought))
            )
            lot.cost -= cost
            lot.shares -= take
            left -= take
            if lot.shares == 0:
                self.lots[i].pop(0)

    def raise_cash(self, amount: float, t: int) -> None:
        """Sells holdings pro rata until cash covers `amount` (tax due)."""
        need = amount - self.cash
        held = self.value(self.p.open, t)
        if need <= 0 or held <= 0:
            return
        fraction = min(1.0, need * 1.01 / held)
        for i in list(self.lots):
            n = self.shares(i)
            if n:
                self.sell(i, min(n, int(np.ceil(n * fraction))), t)

    def tax_due(self, fy: int) -> float:
        est = estimate_us_share_tax(
            self.r.sales, self.r.dividends_gross, self.r.interest, self.s.tax
        )
        return sum(y.tax for y in est.years if y.year == fy)


def simulate(
    prices: Prices, rule: Rule, start: int, settings: StudySettings | None = None
) -> Result:
    """Runs `rule` from the close of session `start` (its first rebalance must be on or
    after it) to the last session."""
    settings = settings or StudySettings()
    n_days = len(prices.days)
    result = Result(prices.days[start:], np.zeros(n_days - start), np.zeros(n_days - start))
    acct = _Account(prices, settings, result)
    rebalance = first_sessions_of_month(prices.days)
    targets: dict[int, float] | None = rule(prices, start)
    tax_owed = 0.0
    for t in range(start + 1, n_days):
        day, prev = prices.days[t], prices.days[t - 1]
        # Dividends go to the shares held at last close (a buy on the ex-date gets none).
        held_at_close = {i: acct.shares(i) for i in acct.lots}
        # Interest on last night's cash.
        rate = prices.cash_rate[t - 1]
        if acct.cash > 0 and not np.isnan(rate):
            earned = acct.cash * rate / 100 * (day - prev).days / 365
            acct.cash += earned
            result.interest.append((day, earned))
        # Indian tax of the year that ended.
        if settings.pay_indian_tax and financial_year(day) != financial_year(prev):
            tax_owed += acct.tax_due(financial_year(prev))
        if tax_owed > 0:
            acct.raise_cash(tax_owed, t)
            paid = min(tax_owed, max(acct.cash, 0.0))
            acct.cash -= paid
            result.tax_paid += paid
            tax_owed -= paid
        if targets is not None:
            _trade_to(acct, targets, t)
            targets = None
        for i, n in held_at_close.items():
            d = prices.dividend[i, t]
            if d > 0 and n:
                gross = n * float(d)
                withheld = dividend_withheld(gross, settings.tax)
                acct.cash += gross - withheld
                result.withheld += withheld
                result.dividends_gross.append((day, gross))
        held = acct.value(prices.close, t)
        equity = held + acct.cash
        result.equity[t - start] = equity
        result.invested[t - start] = held / equity if equity > 0 else 0.0
        if rebalance[t] and t < n_days - 1:
            targets = rule(prices, t)
    result.equity[0] = settings.capital
    # Sell everything at the last close; the rest of the tax (this year's and any
    # unpaid) is due on it.
    last = n_days - 1
    for i in list(acct.lots):
        acct.sell(i, acct.shares(i), last, price=float(prices.close[i, last]))
    result.liquidation_value = acct.cash
    if settings.pay_indian_tax:
        result.final_tax = tax_owed + acct.tax_due(financial_year(prices.days[last]))
    return result


def _trade_to(acct: _Account, targets: dict[int, float], t: int) -> None:
    p, s = acct.p, acct.s
    equity = acct.cash + acct.value(p.open, t)
    plan: dict[int, int] = {}
    for i in acct.lots:
        price = float(p.open[i, t])
        if np.isnan(price) or price <= 0:
            continue
        n = acct.shares(i)
        target = targets.get(i, 0.0)
        weight = n * price / equity if equity > 0 else 0.0
        if n and target > 0 and abs(weight - target) <= s.band:
            continue
        want = int(target * equity // price)
        if want != n:
            plan[i] = want - n
    if s.allow_sells:
        for i, delta in plan.items():
            if delta < 0:
                acct.sell(i, -delta, t)
    for i, delta in plan.items():
        if delta > 0:
            acct.buy(i, delta, t)


# --- The rules ------------------------------------------------------------------------

LOOKBACKS = (63, 126, 252)
TREND_SMA = 200
TOP = 4
WEIGHT = 0.25


def sector_trend_rule(symbols: list[str]) -> Callable[[Prices], Rule]:
    """sector-trend-us-v1: the average of the 63-, 126- and 252-session total returns;
    the best `TOP` funds, each only above its 200-session average close, `WEIGHT` each.
    Only `symbols` are candidates (not SPY)."""

    def make(prices: Prices) -> Rule:
        tr = prices.total_return_index()
        candidates = [prices.symbols.index(s) for s in symbols if s in prices.symbols]

        def rule(p: Prices, t: int) -> dict[int, float]:
            scored: list[tuple[float, int]] = []
            for i in candidates:
                if t < max(LOOKBACKS) or np.isnan(tr[i, t - max(LOOKBACKS)]):
                    continue
                score = float(np.mean([tr[i, t] / tr[i, t - k] - 1 for k in LOOKBACKS]))
                scored.append((score, i))
            scored.sort(reverse=True)
            out: dict[int, float] = {}
            for _, i in scored[:TOP]:
                window = p.close[i, t - TREND_SMA + 1 : t + 1]
                if not np.isnan(window).any() and p.close[i, t] > window.mean():
                    out[i] = WEIGHT
            return out

        return rule

    return make


def hold_rule(weights: dict[str, float]) -> Callable[[Prices], Rule]:
    """Buy and hold at these weights (with `allow_sells=False`: new cash tops up
    whichever fund is below its weight)."""

    def make(prices: Prices) -> Rule:
        fixed = {prices.symbols.index(s): w for s, w in weights.items()}
        return lambda p, t: dict(fixed)

    return make


# --- Statistics -----------------------------------------------------------------------


@dataclass(frozen=True)
class Stats:
    cagr: float
    max_drawdown: float
    sharpe: float
    worst_year: tuple[int, float]
    invested: float
    turnover: float  # one-way, a year, share of average equity
    trades: int
    short_term_share: float  # of sales' gains and losses, by count
    final_equity: float
    after_tax_wealth: float
    after_tax_cagr: float


def stats(result: Result, cash_rate: Array, capital: float) -> Stats:
    eq = result.equity
    years = (result.days[-1] - result.days[0]).days / 365.25
    cagr = (eq[-1] / eq[0]) ** (1 / years) - 1
    peak = np.maximum.accumulate(eq)
    max_dd = float(((eq - peak) / peak).min())
    rets = eq[1:] / eq[:-1] - 1
    rf = np.nan_to_num(cash_rate[-len(rets) :]) / 100 / 252
    excess = rets - rf
    sharpe = float(excess.mean() / excess.std() * np.sqrt(252)) if excess.std() > 0 else 0.0
    by_year: dict[int, tuple[float, float]] = {}
    for d, v in zip(result.days, eq, strict=True):
        first, _ = by_year.get(d.year, (v, v))
        by_year[d.year] = (first, v)
    # A year's return runs from the previous year's last close.
    yearly: dict[int, float] = {}
    prev_end = eq[0]
    for y in sorted(by_year):
        yearly[y] = by_year[y][1] / prev_end - 1
        prev_end = by_year[y][1]
    worst = min(yearly.items(), key=lambda kv: kv[1])
    traded = sum(tr.shares * tr.price for tr in result.trades)
    turnover = traded / 2 / float(eq.mean()) / years
    short = sum(1 for s in result.sales if not s.long_term)
    after = result.after_tax_wealth
    return Stats(
        cagr=cagr,
        max_drawdown=max_dd,
        sharpe=sharpe,
        worst_year=worst,
        invested=float(result.invested[1:].mean()),
        turnover=turnover,
        trades=len(result.trades),
        short_term_share=short / len(result.sales) if result.sales else 0.0,
        final_equity=float(eq[-1]),
        after_tax_wealth=after,
        after_tax_cagr=(after / capital) ** (1 / years) - 1 if after > 0 else -1.0,
    )


def period_return(result: Result, start: date, end: date) -> float | None:
    """The account's return from the last close before `start` (or the run's first
    close, if `start` is not after it) to the last close on or before `end`; None when
    the period is outside the run."""
    before = [t for t, d in enumerate(result.days) if d < start]
    base = before[-1] if before else 0
    upto = [t for t, d in enumerate(result.days) if d <= end]
    if not upto or upto[-1] <= base or end < result.days[0]:
        return None
    return float(result.equity[upto[-1]] / result.equity[base] - 1)

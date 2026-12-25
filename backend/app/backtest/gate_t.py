"""Gate T for the US instance (docs/plans/us-strategies-v1.md): a strategy's equity
after Indian tax over a window of an engine run. Pure.

The engine's trades give the sales (each exit fill, with its share of the entry
charges, long-term when sold more than 24 months after the buy). Dividends are credited
by the engine net of the US tax withheld, so the gross is restored for the tax
estimate's credit. What is still held at the window's end is taxed as if sold then,
counted as short-term (the conservative choice). Tax is charged once, at the end,
which slightly favours the strategy over paying it yearly.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from app.backtest.costs_us import UsSale, UsShareTaxRules, estimate_us_share_tax, long_term_from
from app.backtest.engine import SimResult, Trade


@dataclass(frozen=True)
class AfterTax:
    equity_end: float
    tax: float
    short_term_sales: int
    long_term_sales: int

    @property
    def after_tax(self) -> float:
        return self.equity_end - self.tax


def realised_sales(days: Sequence[date], trades: Sequence[Trade], last: int) -> list[UsSale]:
    out = []
    for t in trades:
        if t.entry_day > last:
            continue
        for f in t.exits:
            if f.day > last:
                continue
            share = f.shares / t.shares if t.shares else 0.0
            gain = (f.price - t.entry) * f.shares - f.charges - t.entry_charges * share
            out.append(UsSale(days[f.day], gain, days[f.day] >= long_term_from(days[t.entry_day])))
    return out


def after_tax_equity(
    days: Sequence[date],
    sim: SimResult,
    first: int,
    last: int,
    capital: float,
    rules: UsShareTaxRules | None = None,
) -> AfterTax:
    """The account's equity at the close of session `last` and the Indian tax on the
    window [first, last], for an engine run started at `first` with `capital`."""
    rules = rules or UsShareTaxRules()
    keep = 1 - rules.us_dividend_withholding_pct / 100
    equity_end = float(sim.equity[last - sim.start])
    realised = realised_sales(days, sim.trades, last)
    net_dividends = [(days[d], a) for d, a in sim.dividends if first <= d <= last]
    dividends = [(day, a / keep) for day, a in net_dividends]
    interest = [(days[d], a) for d, a in sim.interest if first <= d <= last]
    residual = (
        equity_end
        - capital
        - sum(s.gain for s in realised)
        - sum(a for _, a in net_dividends)
        - sum(a for _, a in interest)
    )
    sales = [*realised, UsSale(days[last], residual, long_term=False)]
    tax = estimate_us_share_tax(sales, dividends, interest, rules).total
    return AfterTax(
        equity_end,
        tax,
        sum(1 for s in realised if not s.long_term),
        sum(1 for s in realised if s.long_term),
    )

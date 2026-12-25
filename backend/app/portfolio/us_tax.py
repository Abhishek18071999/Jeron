"""The Indian-resident tax view of real US holdings (US7, docs/plans/US7.md; decision
0021). Pure. Estimates under today's rules, not tax advice; the rules and their sources
are in `app/backtest/costs_us.py`.

Per lot (first in, first out):
- long-term from the day after the 24-month mark (`costs_us.long_term_from`);
- tax if sold now (30% slab assumed short-term) against after the mark (12.5%), in
  dollars, and what waiting would save;
- a note when the mark is within 60 days and the lot is in profit.

For the account, reminders whose thresholds are dated assumptions to check:
- LRS: an Indian resident may send at most US$250,000 abroad a financial year (April to
  March). The journal's buys this year stand in for remittances;
- TCS: tax collected at source on remittances above ₹10 lakh a year (20% for
  investments; claimable against income tax);
- Schedule FA: foreign holdings are reported in the return for the calendar year
  (January to December), even with no sale;
- US estate tax: a non-US person's US assets above US$60,000 can be taxed on death.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from app.backtest.costs import financial_year
from app.backtest.costs_us import UsShareTaxRules, long_term_from

LRS_LIMIT_USD = 250_000.0
ESTATE_THRESHOLD_USD = 60_000.0
SOON_DAYS = 60


@dataclass(frozen=True)
class UsLot:
    symbol: str
    bought: date
    shares: int
    price: float  # dollars a share, before charges


@dataclass(frozen=True)
class LotTax:
    symbol: str
    bought: date
    shares: int
    gain: float
    long_term_on: date
    days_left: int  # 0 once long-term
    tax_now: float
    tax_after: float

    @property
    def saving(self) -> float:
        return self.tax_now - self.tax_after


def lot_taxes(
    lots: Sequence[UsLot],
    closes: dict[str, float],
    as_of: date,
    rules: UsShareTaxRules | None = None,
) -> list[LotTax]:
    rules = rules or UsShareTaxRules()
    out = []
    for lot in lots:
        close = closes.get(lot.symbol)
        if close is None:
            continue
        gain = (close - lot.price) * lot.shares
        turns = long_term_from(lot.bought, rules.long_term_months)
        long_term = as_of >= turns
        st_rate, lt_rate = rules.slab_pct / 100, rules.ltcg_pct / 100
        tax_now = max(gain, 0.0) * (lt_rate if long_term else st_rate)
        tax_after = max(gain, 0.0) * lt_rate
        out.append(
            LotTax(
                lot.symbol,
                lot.bought,
                lot.shares,
                round(gain, 2),
                turns,
                0 if long_term else (turns - as_of).days,
                round(tax_now, 2),
                round(tax_after, 2),
            )
        )
    return out


def lot_notes(taxes: Sequence[LotTax]) -> list[str]:
    notes = []
    for t in taxes:
        if t.gain > 0 and 0 < t.days_left <= SOON_DAYS:
            notes.append(
                f"{t.symbol}: {t.shares} shares bought {t.bought:%d %b %Y} become long-term on "
                f"{t.long_term_on:%d %b %Y} (in {t.days_left} days). On the ${t.gain:,.0f} gain, "
                f"selling now costs about ${t.tax_now:,.0f} in Indian tax, after that about "
                f"${t.tax_after:,.0f}: ${t.saving:,.0f} less. Follow the exit plan if the stop "
                "is hit first."
            )
    return notes


def account_notes(
    buys: Sequence[tuple[date, float]], holdings_value: float, as_of: date
) -> list[str]:
    """`buys`: (date, dollars) of every buy in the journal."""
    fy = financial_year(as_of)
    bought = sum(v for d, v in buys if financial_year(d) == fy)
    notes = [
        f"LRS: about ${bought:,.0f} bought this financial year (FY{fy}-{(fy + 1) % 100:02d}) "
        f"of the ${LRS_LIMIT_USD:,.0f} a resident may send abroad a year; your bank's "
        "remittance record is the exact figure.",
        "TCS: remittances above ₹10 lakh a year carry tax collected at source (20% for "
        "investments); it is credited against your income tax. Check the current rule.",
        f"Schedule FA: report these holdings in your income-tax return for calendar year "
        f"{as_of.year} (held at any time from 1 January to 31 December), even without a sale.",
    ]
    if holdings_value > ESTATE_THRESHOLD_USD:
        notes.append(
            f"US estate tax: these US holdings (${holdings_value:,.0f}) are above the "
            f"${ESTATE_THRESHOLD_USD:,.0f} a non-US person can leave free of US estate tax. "
            "Funds domiciled outside the US (an Irish S&P 500 fund, say) are not US assets; "
            "ask a tax adviser."
        )
    return notes

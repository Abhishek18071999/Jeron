"""US trading costs, and the Indian tax an Indian resident pays on US shares (the US
instance, decision 0021; docs/plans/us-strategies-v1.md). Pure: no database.

**Costs.** The assumed broker is Interactive Brokers' fixed plan (to confirm with
Abhishek): $0.005 a share, at least $1.00 and at most 1% of the trade's value. The plan
includes exchange and most regulatory fees, but passes through two fees on sales:

- SEC Section 31 fee: $ per million of sale value (`SEC_FEE`; SEC fee rate advisories);
- FINRA Trading Activity Fee: $ per share sold, capped per trade (`FINRA_TAF`; FINRA's
  By-Laws, Schedule A, Section 1).

Rates change, so each is a dated table: the rate in force on a trade's date applies.
Dates before the first entry use the earliest rate (`in_force` says when it is
assumed). These fees are a few thousandths of a percent of a sale, so the
assumption cannot move a result.

Slippage is a percentage of the price per side, by the stock's 20-day median dollar
volume (thinner stocks cost more to trade).

**Indian tax on US shares** (estimate under today's rules; not tax advice):

- a gain on shares held 24 months or less: the income slab, 30% assumed (short-term;
  not section 111A, which needs STT);
- a gain on shares held more than 24 months: 12.5%, no indexation (section 112, sales
  from 23 July 2024);
- no ₹1.25 lakh long-term exemption (section 112A is for STT-paid Indian shares);
- dividends: the slab (30%), less the 25% US tax withheld (India-US treaty, article 10;
  the credit is claimed with Form 67);
- interest (T-bills, cash): the slab (30%).

Losses: short-term losses offset any gain, long-term losses only long-term gains, and
net losses carry forward (eight years in law; here, until used). Surcharge and cess are
left out.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.backtest.costs import CostModel, financial_year

MILLION = 1_000_000.0

# (in force from, US$ per million of sale value), by charge (trade) date. From the SEC's
# fee rate advisories: $8.00 (the FY2023 rate, still in force at the start of FY2024),
# $27.80 from 22 May 2024, $0.00 from 14 May 2025 (FY2025 mid-year), $20.60 from
# 4 April 2026 (advisory 2026-2).
SEC_FEE: tuple[tuple[date, float], ...] = (
    (date(2023, 10, 1), 8.00),
    (date(2024, 5, 22), 27.80),
    (date(2025, 5, 14), 0.00),
    (date(2026, 4, 4), 20.60),
)

# (in force from, US$ per share sold, US$ cap per trade). FINRA's TAF on covered equity
# sales: $0.000166 / $8.30 (the last step of SR-FINRA-2020-032), then $0.000195 / $9.79
# from 2025 (SR-FINRA-2024-019). A proposed pause for October-December 2026
# (SR-FINRA-2026-021) is not applied: its approval is not confirmed.
FINRA_TAF: tuple[tuple[date, float, float], ...] = (
    (date(2024, 1, 1), 0.000166, 8.30),
    (date(2025, 1, 1), 0.000195, 9.79),
)


def in_force(starts: list[date], day: date) -> tuple[int, bool]:
    """The index of the entry in force on `day` (entries sorted by start), and whether
    it is assumed: a day before the first entry uses the first."""
    index = 0
    for i, start in enumerate(starts):
        if start <= day:
            index = i
    return index, day < starts[0]


@dataclass(frozen=True)
class UsCharges:
    commission: float
    sec_fee: float
    taf: float

    @property
    def total(self) -> float:
        return self.commission + self.sec_fee + self.taf


@dataclass(frozen=True)
class UsCostModel:
    name: str = "ibkr-fixed-2026"
    per_share: float = 0.005
    min_per_order: float = 1.00
    max_pct_of_value: float = 1.0
    sec_fee: tuple[tuple[date, float], ...] = SEC_FEE
    finra_taf: tuple[tuple[date, float, float], ...] = FINRA_TAF
    # (minimum 20-day median dollar volume, slippage % per side), highest first.
    slippage_buckets: tuple[tuple[float, float], ...] = (
        (500 * MILLION, 0.02),
        (100 * MILLION, 0.05),
        (20 * MILLION, 0.10),
        (0.0, 0.25),
    )

    def slippage_pct(self, median_dollar_volume: float) -> float:
        for floor, pct in self.slippage_buckets:
            if median_dollar_volume >= floor:
                return pct
        return self.slippage_buckets[-1][1]

    def commission(self, value: float, shares: float) -> float:
        if shares <= 0 or value <= 0:
            return 0.0
        fee = max(shares * self.per_share, self.min_per_order)
        return min(fee, value * self.max_pct_of_value / 100)

    def charges(self, value: float, side: str, *, shares: float, day: date) -> UsCharges:
        """Charges for one order of `shares` worth `value` dollars on `day`. side is
        "buy" or "sell"; the SEC fee and FINRA's TAF are on sales only."""
        commission = self.commission(value, shares)
        if side != "sell" or shares <= 0:
            return UsCharges(commission, 0.0, 0.0)
        i, _ = in_force([start for start, _ in self.sec_fee], day)
        per_million = self.sec_fee[i][1]
        j, _ = in_force([start for start, _, _ in self.finra_taf], day)
        _, per_share, cap = self.finra_taf[j]
        return UsCharges(commission, value * per_million / MILLION, min(shares * per_share, cap))


# --- Indian tax on US shares -----------------------------------------------------------


@dataclass(frozen=True)
class UsShareTaxRules:
    """Today's rules (from 23 July 2024), applied to every year of a study: the question
    is what a strategy would leave after tax if run from now on."""

    slab_pct: float = 30.0
    ltcg_pct: float = 12.5
    long_term_months: int = 24
    us_dividend_withholding_pct: float = 25.0


def long_term_from(bought: date, months: int = 24) -> date:
    """The first sale date on which foreign shares bought on `bought` are long-term:
    held for more than `months` months, so the day after the anniversary. A 29 February
    buy's anniversary is taken as 1 March, so a sale is never called long-term early."""
    year = bought.year + (bought.month - 1 + months) // 12
    month = (bought.month - 1 + months) % 12 + 1
    try:
        anniversary = bought.replace(year=year, month=month)
    except ValueError:  # 29-31 of a month the anniversary lacks: the 1st of the next
        anniversary = date(year + month // 12, month % 12 + 1, 1)
    return anniversary + timedelta(days=1)


@dataclass(frozen=True)
class UsSale:
    sell_date: date
    gain: float  # US$ after costs
    long_term: bool


@dataclass
class UsTaxYear:
    year: int
    short_term: float = 0.0
    long_term: float = 0.0
    dividends: float = 0.0  # gross, before the US tax withheld
    interest: float = 0.0
    tax: float = 0.0  # Indian tax due, after the credit for the US tax withheld
    loss_carried: float = 0.0


@dataclass
class UsTaxEstimate:
    years: list[UsTaxYear] = field(default_factory=list)

    @property
    def total(self) -> float:
        return sum(y.tax for y in self.years)


def dividend_withheld(gross: float, rules: UsShareTaxRules | None = None) -> float:
    rules = rules or UsShareTaxRules()
    return max(gross, 0.0) * rules.us_dividend_withholding_pct / 100


def estimate_us_share_tax(
    sales: Iterable[UsSale],
    dividends: Iterable[tuple[date, float]] = (),
    interest: Iterable[tuple[date, float]] = (),
    rules: UsShareTaxRules | None = None,
) -> UsTaxEstimate:
    """Indian tax by financial year (April to March) on US-share gains, dividends
    (gross) and interest, after the credit for the US tax withheld on dividends (at
    most the Indian tax on them)."""
    rules = rules or UsShareTaxRules()
    by_year: dict[int, UsTaxYear] = {}
    for s in sales:
        y = by_year.setdefault(financial_year(s.sell_date), UsTaxYear(financial_year(s.sell_date)))
        if s.long_term:
            y.long_term += s.gain
        else:
            y.short_term += s.gain
    for day, amount in dividends:
        fy = financial_year(day)
        by_year.setdefault(fy, UsTaxYear(fy)).dividends += amount
    for day, amount in interest:
        fy = financial_year(day)
        by_year.setdefault(fy, UsTaxYear(fy)).interest += amount
    carried: dict[str, float] = defaultdict(float)
    for fy in sorted(by_year):
        y = by_year[fy]
        st_loss = carried["st"] + max(-y.short_term, 0.0)
        st = max(y.short_term, 0.0)
        used = min(st_loss, st)
        st, st_loss = st - used, st_loss - used
        lt_loss = carried["lt"] + max(-y.long_term, 0.0)
        lt = max(y.long_term, 0.0)
        used = min(st_loss, lt)
        lt, st_loss = lt - used, st_loss - used
        used = min(lt_loss, lt)
        lt, lt_loss = lt - used, lt_loss - used
        carried["st"], carried["lt"] = st_loss, lt_loss
        dividend_tax = max(y.dividends, 0.0) * rules.slab_pct / 100
        credit = min(dividend_withheld(y.dividends, rules), dividend_tax)
        y.tax = (
            st * rules.slab_pct / 100
            + lt * rules.ltcg_pct / 100
            + dividend_tax
            - credit
            + max(y.interest, 0.0) * rules.slab_pct / 100
        )
        y.loss_carried = st_loss + lt_loss
    return UsTaxEstimate([by_year[fy] for fy in sorted(by_year)])


# --- For the engine --------------------------------------------------------------------

# The engine's `CostModel` has percentage fields, not per-share ones, so the US costs
# are approximated for it (docs/plans/us-strategies-v1.md, amendment 1): IBKR's $0.005 a
# share is 0.01% at a $50 price, with the $1.00 minimum; the SEC fee and FINRA's TAF on
# sales (about 0.002% of a sale, recently) are spread as 0.0012% a side; slippage by the
# 20-day median dollar volume. No STT, stamp duty, GST or DP charge.
US_ENGINE_COSTS = CostModel(
    name="us-ibkr-fixed-approx-2026",
    brokerage_pct=0.01,
    brokerage_min=1.00,
    stt_pct=0.0,
    exchange_pct=0.0012,
    sebi_per_crore=0.0,
    stamp_buy_pct=0.0,
    gst_pct=0.0,
    dp_per_sale=0.0,
    slippage_buckets=UsCostModel().slippage_buckets,
)

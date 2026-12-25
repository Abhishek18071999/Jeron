"""SEC EDGAR, parsed (US6, docs/plans/US6.md; decision 0021). Pure: no network, no
database. Free and official; every request must declare a contact in its User-Agent
(`JERON_US_SEC_USER_AGENT`), which is why the job that fetches these stays off until
Abhishek sets one.

- `company_tickers.json`: ticker -> CIK (share classes with a dash: BRK-B).
- `submissions/CIK##########.json`: each filing's form, dates, acceptance time and,
  for 8-Ks, the item numbers (2.02 = results of operations, 5.02 = officers...).
- `api/xbrl/companyfacts/CIK##########.json`: every XBRL fact a company filed, each
  with the filing date, so a figure is known only from the day it was filed (point in
  time), and the first-reported value is kept when a later filing restates it.

`acceptanceDateTime` carries a "Z", but EDGAR accepts filings 06:00-22:00 Eastern
time and the field is widely reported to be that Eastern wall clock. It is read as
New York time; `implausible_acceptances` lists any that fall outside 06:00-22:00,
which would mean the reading is wrong.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from app.calendar.nse import TradingCalendar

ET = ZoneInfo("America/New_York")
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
FORMS = ("8-K", "10-Q", "10-K")
RESULTS_ITEM = "2.02"
MARKET_CLOSE = time(16, 0)
# The us-gaap concepts kept: enough for gross profitability (quality-momentum-us-v1)
# and the stock page's basics. The first of each list that a company reports is used.
CONCEPTS = {
    "revenue": (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
    ),
    "gross_profit": ("GrossProfit",),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss",),
    "assets": ("Assets",),
    "equity": ("StockholdersEquity",),
}


@dataclass(frozen=True)
class Filing:
    symbol: str
    accession: str
    form: str
    filed: date
    accepted_at: datetime  # New York time
    items: tuple[str, ...]
    document: str

    @property
    def results(self) -> bool:
        return self.form == "8-K" and RESULTS_ITEM in self.items


@dataclass(frozen=True)
class Fact:
    symbol: str
    name: str  # a key of CONCEPTS
    concept: str  # the us-gaap concept it came from
    start: date | None  # None for a balance-sheet (instant) value
    end: date
    value: float
    filed: date
    form: str
    accession: str


def edgar_ticker(symbol: str) -> str:
    """Wikipedia and the listings write BRK.B; EDGAR writes BRK-B."""
    return symbol.replace(".", "-").upper()


def parse_tickers(payload: dict[str, Any]) -> dict[str, int]:
    return {
        str(row["ticker"]).upper(): int(row["cik_str"])
        for row in payload.values()
        if isinstance(row, dict) and "ticker" in row and "cik_str" in row
    }


def _accepted(text: str) -> datetime:
    """EDGAR's acceptance time, read as the New York wall clock it is."""
    naive = datetime.fromisoformat(text.replace("Z", "").split(".")[0])
    return naive.replace(tzinfo=ET)


def parse_submissions(symbol: str, payload: dict[str, Any]) -> list[Filing]:
    recent = (payload.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    out = []
    for i, form in enumerate(forms):
        if form not in FORMS:
            continue
        accepted = (recent.get("acceptanceDateTime") or [""] * len(forms))[i]
        filed = (recent.get("filingDate") or [""] * len(forms))[i]
        if not accepted or not filed:
            continue
        items = (recent.get("items") or [""] * len(forms))[i] or ""
        out.append(
            Filing(
                symbol=symbol,
                accession=recent["accessionNumber"][i],
                form=form,
                filed=date.fromisoformat(filed),
                accepted_at=_accepted(accepted),
                items=tuple(x.strip() for x in items.split(",") if x.strip()),
                document=(recent.get("primaryDocument") or [""] * len(forms))[i] or "",
            )
        )
    return out


def implausible_acceptances(filings: list[Filing]) -> list[Filing]:
    """Filings whose acceptance, read as New York time, is outside EDGAR's 06:00-22:00
    hours: a sign the time zone reading is wrong."""
    return [f for f in filings if not time(6, 0) <= f.accepted_at.time() <= time(22, 0)]


def parse_facts(symbol: str, payload: dict[str, Any]) -> list[Fact]:
    """The kept concepts' USD facts from 10-Qs and 10-Ks, first-reported values only:
    for each (name, start, end), the earliest filing."""
    gaap = (payload.get("facts") or {}).get("us-gaap") or {}
    first: dict[tuple[str, date | None, date], Fact] = {}
    for name, concepts in CONCEPTS.items():
        for concept in concepts:
            units = (gaap.get(concept) or {}).get("units") or {}
            rows = units.get("USD") or []
            if not rows:
                continue
            for r in rows:
                if r.get("form") not in ("10-Q", "10-K") or "end" not in r or "filed" not in r:
                    continue
                start = date.fromisoformat(r["start"]) if r.get("start") else None
                end = date.fromisoformat(r["end"])
                fact = Fact(
                    symbol,
                    name,
                    concept,
                    start,
                    end,
                    float(r["val"]),
                    date.fromisoformat(r["filed"]),
                    r["form"],
                    r.get("accn", ""),
                )
                key = (name, start, end)
                if key not in first or fact.filed < first[key].filed:
                    first[key] = fact
            break  # the first concept the company reports is the one used
    return sorted(first.values(), key=lambda f: (f.name, f.end, f.start or f.end))


def reaction_day(accepted_at: datetime, calendar: TradingCalendar) -> date:
    """The session that first trades on a filing: its own day if accepted before the
    16:00 close on a trading day, else the next session (us-strategies-v1, #4)."""
    local = accepted_at.astimezone(ET)
    day = local.date()
    if calendar.is_trading_day(day) and local.time() < MARKET_CLOSE:
        return day
    return calendar.next_trading_day(day)


def quarterly(facts: list[Fact], name: str, as_of: date) -> list[Fact]:
    """`name`'s three-month values known on `as_of` (filed by then), oldest first."""
    out = [
        f
        for f in facts
        if f.name == name
        and f.start is not None
        and f.filed <= as_of
        and 80 <= (f.end - f.start).days <= 100
    ]
    return sorted(out, key=lambda f: f.end)


def gross_profitability(facts: list[Fact], as_of: date) -> float | None:
    """Gross profit over the last four quarters divided by total assets, as known on
    `as_of` (quality-momentum-us-v1, #5). None without four quarters or assets."""
    quarters = quarterly(facts, "gross_profit", as_of)[-4:]
    if len(quarters) < 4 or (quarters[-1].end - quarters[0].end).days > 290:
        return None
    assets = [f for f in facts if f.name == "assets" and f.start is None and f.filed <= as_of]
    if not assets:
        return None
    total_assets = max(assets, key=lambda f: f.end).value
    return sum(q.value for q in quarters) / total_assets if total_assets > 0 else None

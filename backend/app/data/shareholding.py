"""NSE's quarterly shareholding-pattern filings (shareholding-v1,
docs/plans/shareholding-v1.md). Pure: no database.

- The list (`read_list`): NSE's `corporate-share-holdings-master` JSON. One row per
  company and quarter: the quarter end, the time NSE broadcast the filing (the
  point-in-time key), the promoter and public percentages, and the link to the filing's
  XBRL. A revised filing replaces the original in the list and carries the revision's
  broadcast time, so a quarter read only from the list is known from its revision:
  late, never early.
- The filing (`parse_xbrl`): SEBI's shareholding-pattern XBRL (`in-bse-shp`), from the
  June 2018 quarter. The format changed over the years:
  - contexts are named after the holder category, `XxxI` until 2025 and `Xxx_ContextI`
    after;
  - until 2022 institutions are one category, with foreign portfolio investors inside it;
    later filings split them into domestic and foreign institutions;
  - older filings give only "pledged or otherwise encumbered" shares; newer ones (seen
    from 2025) add the shares under pledge alone;
  - percentages are percent in older filings (62.96) and fractions in newer ones
    (0.6296).
  So every percentage here is worked out from share counts, on SEBI's base "(A+B+C2)":
  all shares except those underlying depository receipts (a custodian's GDRs). The filed
  percentages only check them, and tags are matched by local name, whatever the
  taxonomy's namespace.
- `check`: the filing against the list, and against itself. A filing with a problem is
  stored with it and kept out of scores, never guessed at.
"""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
LIST_URL = "https://www.nseindia.com/api/corporate-share-holdings-master"
# The XBRL begins with the June 2018 quarter; earlier rows carry the list's figures only.
XBRL_FROM = date(2018, 6, 30)
# Promoter % in the filing against the list's (both to two places), percentage points.
LIST_TOLERANCE = Decimal("0.011")
# Promoter, public and employee-trust holdings should add to 100% of SEBI's base.
SUM_TOLERANCE = Decimal("0.05")


class ShareholdingFormatError(ValueError):
    """Not NSE's shareholding list, or not a shareholding-pattern XBRL."""


def _decimal(text: object) -> Decimal | None:
    if text is None:
        return None
    raw = str(text).strip().replace(",", "")
    if raw in ("", "-", "NA", "null"):
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


@dataclass(frozen=True)
class ShpRef:
    """One row of NSE's shareholding list."""

    record_id: str
    symbol: str
    isin: str | None
    name: str
    quarter_end: date
    broadcast_at: datetime  # when NSE published it (IST): known from then
    submitted_on: date | None  # the company's first submission (a revision keeps it)
    revised: bool
    promoter_pct: Decimal | None  # the list's own figures, percent
    public_pct: Decimal | None
    xbrl_url: str | None  # None before XBRL filings began


def _list_date(text: str) -> date:
    return datetime.strptime(text.strip()[:11], "%d-%b-%Y").date()


def _broadcast(text: str) -> datetime:
    return datetime.strptime(text.strip(), "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)


def read_list(content: bytes) -> list[ShpRef]:
    """The rows of one page of NSE's shareholding list, as NSE ordered them."""
    try:
        data = json.loads(content)
    except ValueError as exc:
        raise ShareholdingFormatError(f"not JSON: {exc}") from exc
    rows = data.get("data") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ShareholdingFormatError("not NSE's shareholding list (no rows)")
    out = []
    for row in rows:
        if not isinstance(row, dict) or not {"symbol", "date", "broadcastDate"} <= set(row):
            raise ShareholdingFormatError("not NSE's shareholding list (unknown row)")
        if not row.get("broadcastDate") or not row.get("date"):
            continue
        url = str(row.get("xbrl") or "").strip()
        submitted = str(row.get("submissionDate") or "").strip()
        out.append(
            ShpRef(
                record_id=str(row.get("recordId") or ""),
                symbol=str(row["symbol"]).strip().upper(),
                isin=(str(row.get("isin") or "").strip() or None),
                name=str(row.get("name") or "").strip(),
                quarter_end=_list_date(str(row["date"])),
                broadcast_at=_broadcast(str(row["broadcastDate"])),
                submitted_on=_list_date(submitted)
                if re.match(r"\d{2}-[A-Z]{3}-\d{4}", submitted, re.I)
                else None,
                revised=str(row.get("revisedStatus") or "").strip().lower() == "revised",
                promoter_pct=_decimal(row.get("pr_and_prgrp")),
                public_pct=_decimal(row.get("public_val")),
                xbrl_url=None if not url or url.endswith("/-") else url,
            )
        )
    return out


@dataclass(frozen=True)
class ShpFigures:
    """One filing's figures. Shares are counts (`total_shares`: every share, depository
    receipts' included); holding percentages are percent of SEBI's base (A+B+C2), worked
    out from the counts. None where the filing doesn't say."""

    total_shares: int | None
    promoter_shares: int | None
    # Promoter shares under pledge only: in newer filings (seen from 2025); None in older
    # ones (unknown, not zero).
    pledged_shares: int | None
    # Promoter shares pledged or otherwise encumbered (pledge, non-disposal undertakings
    # and other encumbrances): filed in every year. 0 when the filing says none.
    encumbered_shares: int | None
    promoter_pct: Decimal | None
    public_pct: Decimal | None
    fii_pct: Decimal | None  # foreign institutions (FPIs, foreign venture capital...)
    dii_pct: Decimal | None  # domestic institutions (mutual funds, insurers, banks...)
    mf_pct: Decimal | None  # mutual funds, within domestic institutions
    retail_pct: Decimal | None  # resident individuals up to ₹2 lakh of share capital
    format: str  # "2018": one institutions category; "2022": domestic and foreign
    # Filed percentages kept to check the worked-out ones: category -> percent.
    filed_pct: dict[str, Decimal]
    # Employee trusts (non-promoter non-public, without depository receipts), percent.
    trusts_pct: Decimal | None = None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _category(context_id: str) -> str:
    """The holder category a context is about: "ShareholdingPattern_ContextI" and
    "ShareholdingPatternI" are both "ShareholdingPattern"."""
    return re.sub(r"(_ContextI|I)$", "", context_id)


_TRUE = {"true", "yes", "y"}


def parse_xbrl(content: bytes) -> ShpFigures:
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ShareholdingFormatError(f"not XML: {exc}") from exc
    shares: dict[str, int] = {}
    filed: dict[str, Decimal] = {}
    pledged: int | None = None
    encumbered: int | None = None
    encumbered_flags: list[bool] = []
    for el in root:
        tag = _local(el.tag)
        category = _category(el.get("contextRef") or "")
        value = _decimal(el.text)
        if tag == "NumberOfShares" and value is not None:
            shares[category] = int(value)
        elif tag == "ShareholdingAsAPercentageOfTotalNumberOfShares" and value is not None:
            filed[category] = value
        elif category == "ShareholdingOfPromoterAndPromoterGroup" and value is not None:
            if tag == "NumberOfSharesEncumberedUnderPledged":
                pledged = int(value)
            elif tag in ("NumberOfSharesEncumbered", "PledgedOrEncumberedNumberOfShares"):
                encumbered = int(value)
        elif (
            tag.startswith("WhetherAnySharesHeldByPromotersAre")
            and "Public" not in tag
            and "NonPromoter" not in tag
        ):
            encumbered_flags.append((el.text or "").strip().lower() in _TRUE)
    if "ShareholdingPattern" not in shares and "ShareholdingPattern" not in filed:
        raise ShareholdingFormatError("not a shareholding-pattern XBRL (no total)")
    total = shares.get("ShareholdingPattern")
    # SEBI's format gives holdings "as a % of (A+B+C2)": promoters, public and employee
    # trusts, without the shares underlying depository receipts (C1, a custodian's GDRs).
    receipts = shares.get("CustodianOrDRHolder", 0)
    base = total - receipts if total else None
    # Percent in older filings, fractions in newer: the total says which.
    scale = (
        Decimal(100)
        if filed.get("ShareholdingPattern", Decimal(100)) <= Decimal("1.5")
        else Decimal(1)
    )
    filed = {k: v * scale for k, v in filed.items()}

    def pct(*categories: str) -> Decimal | None:
        found = [c for c in categories if c in shares]
        if found and base:
            return (Decimal(sum(shares[c] for c in found)) * 100 / base).quantize(Decimal("0.0001"))
        found = [c for c in categories if c in filed]
        return (
            sum((filed[c] for c in found), Decimal(0)).quantize(Decimal("0.0001"))
            if found
            else None
        )

    if "InstitutionsDomestic" in shares or "InstitutionsForeign" in shares:
        layout = "2022"
        fii = pct("InstitutionsForeign")
        dii = pct("InstitutionsDomestic")
    else:
        layout = "2018"
        # The public institutions' foreign investors: FPIs (the promoters' own FPI line
        # is "ForeignPortfolioInvestor", without "Institutions") and foreign venture
        # capital, which only the public institutions category has.
        fii = pct("InstitutionsForeignPortfolioInvestor", "ForeignVentureCapitalInvestors")
        institutions = pct("Institutions")
        dii = None if institutions is None or fii is None else institutions - fii
    promoter = shares.get("ShareholdingOfPromoterAndPromoterGroup")
    if encumbered is None and pledged is not None:
        encumbered = pledged
    if encumbered is None and encumbered_flags and not any(encumbered_flags):
        encumbered = 0  # the filing says no promoter share is encumbered
    if pledged is None and encumbered == 0:
        pledged = 0
    return ShpFigures(
        total_shares=total,
        promoter_shares=promoter,
        pledged_shares=pledged,
        encumbered_shares=encumbered,
        promoter_pct=pct("ShareholdingOfPromoterAndPromoterGroup"),
        public_pct=pct("PublicShareholding"),
        fii_pct=fii,
        dii_pct=dii,
        mf_pct=pct("MutualFundsOrUTI", "MutualFundsOrUti"),
        retail_pct=pct(
            "ResidentIndividualShareholdersHoldingNominalShareCapitalUpToRsTwoLakh",
            "IndividualShareholdersHoldingNominalShareCapitalUpToRsTwoLakh",
        ),
        format=layout,
        filed_pct=filed,
        trusts_pct=(
            None
            if "SharesHeldByNonPromoterNonPublicShareholders" not in shares or not base
            else (
                Decimal(shares["SharesHeldByNonPromoterNonPublicShareholders"] - receipts)
                * 100
                / base
            ).quantize(Decimal("0.0001"))
        ),
    )


def check(ref: ShpRef, f: ShpFigures) -> list[str]:
    """What is wrong with a filing, in words; empty when nothing is."""
    problems = []
    if (
        f.promoter_pct is not None
        and ref.promoter_pct is not None
        and abs(f.promoter_pct.quantize(Decimal("0.01")) - ref.promoter_pct) > LIST_TOLERANCE
    ):
        problems.append(
            f"Promoter holding {f.promoter_pct:.2f}% in the filing, {ref.promoter_pct}% in "
            "NSE's list."
        )
    if f.promoter_pct is None:
        problems.append("No promoter holding in the filing.")
    if f.promoter_pct is not None and f.public_pct is not None:
        added = f.promoter_pct + f.public_pct + (f.trusts_pct or Decimal(0))
        if abs(added - 100) > SUM_TOLERANCE:
            problems.append(
                f"Promoter, public and employee-trust holdings add to {added:.2f}%, not 100%."
            )
    if f.promoter_shares is not None:
        for label, count in (("pledged", f.pledged_shares), ("encumbered", f.encumbered_shares)):
            if count is not None and count > f.promoter_shares:
                problems.append(f"More shares {label} ({count:,}) than promoters hold.")
    return problems

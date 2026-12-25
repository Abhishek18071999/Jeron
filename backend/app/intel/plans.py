"""What companies said they will do, and the dates ahead (company-intel-v1). Pure.

Plans come from NSE's own announcement subjects (the same ones the news brain's
`SUBJECT_RULES` read), grouped into five kinds. Dates ahead come from board meetings
(NSE's `bm` file: purpose and date) and corporate actions with an ex-date to come (the
PR bundle's `bc` file).
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.data.events import BoardMeeting, is_results
from app.data.provider import CorporateActionRecord
from app.enums import CorporateActionType


class PlanGroup(StrEnum):
    GROWTH = "growth"
    ORDERS = "orders"
    DEALS = "deals"
    CAPITAL = "capital"
    OUTLOOK = "outlook"


GROUP_NAMES = {
    PlanGroup.GROWTH: "Growth: capacity, production, products",
    PlanGroup.ORDERS: "Orders and partners",
    PlanGroup.DEALS: "Acquisitions, mergers and sales",
    PlanGroup.CAPITAL: "Capital: fund raising, buybacks, payouts",
    PlanGroup.OUTLOOK: "Outlook: presentations and business updates",
}

G = PlanGroup
# NSE subject (lower case, as in news.labels.SUBJECT_RULES) -> plan group.
PLAN_SUBJECTS: dict[str, PlanGroup] = {
    "capacity addition": G.GROWTH,
    "commencement of commercial production/operations": G.GROWTH,
    "product launch": G.GROWTH,
    "bagging/receiving of orders/contracts": G.ORDERS,
    "awarding of order(s)/contract(s)": G.ORDERS,
    "agreements": G.ORDERS,
    "memorandum of understanding/agreements": G.ORDERS,
    "arrangements for strategic, technical, manufacturing, or marketing tie up": G.ORDERS,
    "acquisition": G.DEALS,
    "amalgamation/merger": G.DEALS,
    "scheme of arrangement": G.DEALS,
    "restructuring": G.DEALS,
    "diversification/disinvestment": G.DEALS,
    "joint venture": G.DEALS,
    "sale or disposal": G.DEALS,
    "raising of funds": G.CAPITAL,
    "qualified institutional placement": G.CAPITAL,
    "preferential issue": G.CAPITAL,
    "issue of securities": G.CAPITAL,
    "buy back": G.CAPITAL,
    "buyback": G.CAPITAL,
    "public announcement - buyback of shares": G.CAPITAL,
    "bonus": G.CAPITAL,
    "stock split": G.CAPITAL,
    "dividend": G.CAPITAL,
    "investor presentation": G.OUTLOOK,
    "monthly business updates": G.OUTLOOK,
}
# Since 2023 NSE starts some texts with the subject instead (news.labels.TEXT_PREFIX_RULES).
PLAN_TEXT_PREFIXES: list[tuple[str, PlanGroup]] = [
    ("amalgamation or merger", G.DEALS),
    ("sale or disposal", G.DEALS),
]


def plan_group(subject: str | None, text: str = "") -> PlanGroup | None:
    """The plan group of an announcement, or None when it is not about a plan."""
    if subject and subject.strip():
        return PLAN_SUBJECTS.get(" ".join(subject.lower().split()))
    start = " ".join(text.lower().split())
    for prefix, group in PLAN_TEXT_PREFIXES:
        if start.startswith(prefix):
            return group
    return None


# --- Dates ahead -------------------------------------------------------------------------

TAG_NAMES = {
    "results": "Results",
    "dividend": "Dividend",
    "fund_raising": "Fund raising",
    "buyback": "Buyback",
    "bonus": "Bonus",
    "split": "Split",
    "rights": "Rights",
    "other": "Other",
}
_MEETING_TAGS: list[tuple[str, re.Pattern[str]]] = [
    ("dividend", re.compile(r"dividend", re.I)),
    (
        "fund_raising",
        re.compile(
            r"fund|raising|qip|qualified institutional|preferential|warrant|debenture|ncd"
            r"|rights issue|issue of securities",
            re.I,
        ),
    ),
    ("buyback", re.compile(r"buy[\s-]?back", re.I)),
    ("bonus", re.compile(r"bonus", re.I)),
    ("split", re.compile(r"split|sub-?division", re.I)),
]


def meeting_tags(purpose: str, description: str = "") -> tuple[str, ...]:
    """What a board meeting is for, from its purpose: results, dividend, fund raising,
    buyback, bonus, split; "other" when none of these."""
    text = f"{purpose} {description}"
    tags = ["results"] if is_results(purpose, description) else []
    tags += [tag for tag, pattern in _MEETING_TAGS if pattern.search(text)]
    return tuple(tags) or ("other",)


@dataclass(frozen=True)
class DateAhead:
    day: date
    symbol: str
    kind: str  # "board meeting" / "ex-date"
    what: str  # plain words
    tags: tuple[str, ...]


def _number(value: Decimal) -> str:
    return f"{value.normalize():f}"


def action_text(a: CorporateActionRecord) -> tuple[str, tuple[str, ...]]:
    raw = " ".join((a.raw_text or "").split())
    if a.action_type == CorporateActionType.DIVIDEND:
        amount = f" ₹{_number(a.amount)} a share" if a.amount else ""
        return f"Ex-dividend{amount}", ("dividend",)
    if a.action_type == CorporateActionType.SPLIT and a.ratio_new and a.ratio_old:
        return f"Ex-split: each share becomes {_number(a.ratio_new / a.ratio_old)}", ("split",)
    if a.action_type == CorporateActionType.BONUS and a.ratio_new and a.ratio_old:
        extra = a.ratio_new - a.ratio_old
        return f"Ex-bonus: {_number(extra)} new for every {_number(a.ratio_old)}", ("bonus",)
    if a.action_type == CorporateActionType.RIGHTS:
        return f"Ex-rights{': ' + raw if raw else ''}", ("rights",)
    return f"Ex-date{': ' + raw if raw else ''}", ("other",)


def dates_ahead(
    meetings: Iterable[BoardMeeting],
    actions: Iterable[CorporateActionRecord],
    start: date,
    end: date,
) -> list[DateAhead]:
    """Board meetings and ex-dates from `start` to `end`, by day then symbol. A meeting
    listed more than once (several purposes, or two sources) is one line."""
    merged: dict[tuple[str, date], list[BoardMeeting]] = defaultdict(list)
    for m in meetings:
        if start <= m.meeting_date <= end:
            merged[(m.symbol, m.meeting_date)].append(m)
    out = []
    for (symbol, day), found in merged.items():
        tags: list[str] = []
        purposes: list[str] = []
        for m in found:
            tags += [t for t in meeting_tags(m.purpose, m.description) if t not in tags]
            purpose = " ".join(m.purpose.split())
            if purpose and purpose.lower() not in (p.lower() for p in purposes):
                purposes.append(purpose)
        if len(tags) > 1 and "other" in tags:
            tags.remove("other")
        what = ", ".join(TAG_NAMES[t] for t in tags if t != "other") or "; ".join(purposes)
        out.append(DateAhead(day, symbol, "board meeting", what or "Board meeting", tuple(tags)))
    seen: set[tuple[str, date, str]] = set()
    for a in actions:
        if not start <= a.ex_date <= end:
            continue
        key = (a.symbol, a.ex_date, a.action_type.value)
        if key in seen:
            continue
        seen.add(key)
        what, tags_ = action_text(a)
        out.append(DateAhead(a.ex_date, a.symbol, "ex-date", what, tags_))
    return sorted(out, key=lambda d: (d.day, d.symbol, d.kind))

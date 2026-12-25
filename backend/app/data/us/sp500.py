"""S&P 500 membership by day, rebuilt from Wikipedia (pure: no network, no database).

Two pages are read as wikitext: "List of S&P 500 companies" (today's members) and
"Historical components of the S&P 500" (the table of changes: effective date, ticker
added, ticker removed). Walking the changes backwards from today's list gives each
ticker's membership intervals. A change effective on day d adds a member from d and
removes one from d (the removed ticker's last day as a member is the session before).

Free and public, but not official: the change table is incomplete before 2011, so
membership is only rebuilt from a `since` date the caller chooses
(docs/plans/us-strategies-v1.md, amendment 1). `checks` reports what did not add up.
"""

import csv
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

RENAMES_FILE = Path(__file__).with_name("ticker_renames.csv")

_REF = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", re.DOTALL)
# {{NyseSymbol|MMM}}, {{NasdaqSymbol|AAPL}}, {{BZX link|CBOE}}.
_SYMBOL = re.compile(r"\{\{\s*[A-Za-z ]*?(?:[Ss]ymbol|link)\s*\|\s*([^|}]+?)\s*(?:\|[^}]*)?\}\}")
_LINK = re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]")
_TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
_TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


@dataclass(frozen=True)
class Constituent:
    symbol: str
    name: str
    sector: str
    added: date | None


@dataclass(frozen=True)
class Change:
    day: date
    added: str | None
    removed: str | None


@dataclass
class Membership:
    # Per ticker: [start, end) intervals; start None = a member on `since`, end None =
    # a member today.
    intervals: dict[str, list[tuple[date | None, date | None]]]
    since: date
    checks: list[str] = field(default_factory=list)

    def members_on(self, day: date) -> set[str]:
        return {
            s
            for s, spans in self.intervals.items()
            for start, end in spans
            if (start is None or start <= day) and (end is None or day < end)
        }


def _split_top(text: str, sep: str) -> list[str]:
    """Splits on `sep` outside [[...]] and {{...}}."""
    parts, depth, buf, i = [], 0, "", 0
    while i < len(text):
        two = text[i : i + 2]
        if two in ("[[", "{{"):
            depth += 1
            buf += two
            i += 2
            continue
        if two in ("]]", "}}"):
            depth = max(0, depth - 1)
            buf += two
            i += 2
            continue
        if depth == 0 and text.startswith(sep, i):
            parts.append(buf)
            buf = ""
            i += len(sep)
            continue
        buf += text[i]
        i += 1
    parts.append(buf)
    return parts


def _clean(cell: str) -> str:
    cell = _REF.sub("", cell)
    # "style=... | text": the attributes go.
    pieces = _split_top(cell, "|")
    if len(pieces) > 1 and "=" in pieces[0]:
        cell = pieces[-1]
    cell = _SYMBOL.sub(r"\1", cell)
    cell = _LINK.sub(r"\1", cell)
    while _TEMPLATE.search(cell):
        cell = _TEMPLATE.sub("", cell)
    return " ".join(cell.split())


def table_rows(wikitext: str, table_id: str) -> list[list[str]]:
    """The data rows (cleaned cells) of the table with this id."""
    start = wikitext.find(f'id="{table_id}"')
    if start < 0:
        raise ValueError(f"no table {table_id!r} on the page")
    body = wikitext[wikitext.rfind("{|", 0, start) :]
    rows: list[list[str]] = []
    cells: list[str] | None = None
    for line in body.splitlines()[1:]:
        if line.startswith("|}"):
            break
        if line.startswith("|-"):
            if cells:
                rows.append(cells)
            cells = []
            continue
        if line.startswith("!") or cells is None:
            continue
        if line.startswith("|"):
            content = line[2:] if line.startswith("||") else line[1:]
            cells.extend(_split_top(content, "||"))
        elif cells:
            cells[-1] += "\n" + line
    if cells:
        rows.append(cells)
    return [[_clean(c) for c in row] for row in rows]


def _day(text: str) -> date | None:
    for fmt in ("%B %d, %Y", "%d %B %Y", "%Y-%m-%d", "%b %d, %Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _ticker(text: str) -> str | None:
    t = text.strip().upper()
    return t if _TICKER.match(t) else None


def parse_current(wikitext: str) -> list[Constituent]:
    out = []
    for row in table_rows(wikitext, "constituents"):
        if len(row) < 6 or _ticker(row[0]) is None:
            continue
        out.append(Constituent(_ticker(row[0]) or "", row[1], row[2], _day(row[5])))
    return out


def parse_changes(wikitext: str) -> tuple[list[Change], int]:
    """The changes, and how many rows could not be read (no date or no ticker)."""
    out, unread = [], 0
    for row in table_rows(wikitext, "changes"):
        day = _day(row[0]) if row else None
        added = _ticker(row[1]) if len(row) > 1 else None
        removed = _ticker(row[3]) if len(row) > 3 else None
        if day is None or (added is None and removed is None):
            unread += 1
            continue
        out.append(Change(day, added, removed))
    return out, unread


def load_renames(path: Path = RENAMES_FILE) -> dict[str, str]:
    with path.open(newline="") as f:
        rows = csv.DictReader(line for line in f if not line.startswith("#"))
        return {r["old"]: r["new"] for r in rows}


def _latest(ticker: str | None, renames: dict[str, str]) -> str | None:
    seen = set()
    while ticker in renames and ticker not in seen:
        seen.add(ticker)
        ticker = renames[ticker]
    return ticker


def rebuild(
    current: set[str],
    changes: list[Change],
    since: date,
    renames: dict[str, str] | None = None,
) -> Membership:
    """Membership intervals from `since` to today, walking `changes` back from the
    `current` members. Changes on or before `since` are not used. A renamed ticker is
    followed to the company's later one (`renames`), so a company keeps one name."""
    renames = renames or {}
    changes = [
        Change(c.day, _latest(c.added, renames), _latest(c.removed, renames)) for c in changes
    ]
    open_end: dict[str, date | None] = {s: None for s in current}
    intervals: dict[str, list[tuple[date | None, date | None]]] = defaultdict(list)
    checks: list[str] = []
    for ch in sorted(changes, key=lambda c: c.day, reverse=True):
        if ch.day <= since:
            break
        if ch.added:
            if ch.added in open_end:
                intervals[ch.added].append((ch.day, open_end.pop(ch.added)))
            else:
                checks.append(f"{ch.day}: {ch.added} added but not a member after it")
        if ch.removed:
            if ch.removed in open_end:
                checks.append(f"{ch.day}: {ch.removed} removed but already a member before")
            else:
                open_end[ch.removed] = ch.day
    for symbol, end in open_end.items():
        intervals[symbol].append((None, end))
    for spans in intervals.values():
        spans.sort(key=lambda s: s[0] or date.min)
    return Membership(dict(intervals), since, checks)


def yahoo_symbol(ticker: str) -> str:
    """Wikipedia writes share classes with a dot (BRK.B); Yahoo with a dash."""
    return ticker.replace(".", "-")

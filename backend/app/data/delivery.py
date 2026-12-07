"""NSE's security-wise delivery position: for each stock and day, how many of the shares
traded were delivered (taken into or out of demat) rather than squared off the same day.
docs/plans/delivery-v1.md.

Two dated files on NSE's archive carry it:
- `MTO_DDMMYYYY.DAT` (archives/equities/mto), published for many years: a title line,
  a header record ("10,MTO,..."), a "Trade Date <06-DEC-2024>,..." line, a column line,
  then one record per security: `20,<sr no>,<symbol>,<series>,<quantity traded>,
  <deliverable quantity>,<% deliverable>`.
- `sec_bhavdata_full_DDMMYYYY.csv` (products/content): the bhavcopy with delivery
  columns (`TTL_TRD_QNTY`, `DELIV_QTY`, `DELIV_PER`, '-' where there is none). Used
  when a day's MTO file is missing.

Pure module: no database.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime

from app.data.nse import ARCHIVE, EQUITY_SERIES


class DeliveryFormatError(ValueError):
    pass


@dataclass(frozen=True)
class DeliveryRecord:
    symbol: str
    series: str
    traded: int  # shares traded that day
    deliverable: int  # of which delivered


def mto_url(day: date) -> str:
    return f"{ARCHIVE}/archives/equities/mto/MTO_{day:%d%m%Y}.DAT"


def full_bhavcopy_url(day: date) -> str:
    return f"{ARCHIVE}/products/content/sec_bhavdata_full_{day:%d%m%Y}.csv"


_TRADE_DATE = re.compile(r"Trade Date\s*<\s*(\d{1,2}-[A-Za-z]{3}-\d{4})\s*>")


def _int(value: str) -> int | None:
    value = value.strip().replace(",", "")
    if value in ("", "-"):
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _keep(
    out: list[DeliveryRecord], symbol: str, series: str, traded: int | None, deliv: int | None
) -> None:
    if series not in EQUITY_SERIES or traded is None or deliv is None or traded <= 0:
        return
    if deliv < 0 or deliv > traded:
        return  # not a possible delivery: a broken row
    out.append(DeliveryRecord(symbol, series, traded, deliv))


def parse_mto(text: str, expected: date) -> list[DeliveryRecord]:
    found = _TRADE_DATE.search(text)
    if found is None:
        raise DeliveryFormatError("no 'Trade Date <...>' line: not an MTO file")
    day = datetime.strptime(found.group(1).title(), "%d-%b-%Y").date()
    if day != expected:
        raise DeliveryFormatError(f"the file is for {day}, expected {expected}")
    out: list[DeliveryRecord] = []
    for fields in csv.reader(io.StringIO(text)):
        if len(fields) < 7 or fields[0].strip() != "20":
            continue
        _keep(out, fields[2].strip(), fields[3].strip(), _int(fields[4]), _int(fields[5]))
    return out


def parse_full_bhavcopy(text: str, expected: date) -> list[DeliveryRecord]:
    reader = csv.DictReader(io.StringIO(text))
    names = {(n or "").strip(): n for n in reader.fieldnames or []}
    needed = ("SYMBOL", "SERIES", "DATE1", "TTL_TRD_QNTY", "DELIV_QTY")
    if any(n not in names for n in needed):
        raise DeliveryFormatError(f"missing columns in sec_bhavdata_full: {sorted(names)}")
    out: list[DeliveryRecord] = []
    for row in reader:
        get = {k: (row.get(v) or "").strip() for k, v in names.items()}
        try:
            day = datetime.strptime(get["DATE1"].title(), "%d-%b-%Y").date()
        except ValueError:
            continue
        if day != expected:
            raise DeliveryFormatError(f"the file is for {day}, expected {expected}")
        _keep(out, get["SYMBOL"], get["SERIES"], _int(get["TTL_TRD_QNTY"]), _int(get["DELIV_QTY"]))
    return out


def parse_delivery(content: bytes, expected: date) -> list[DeliveryRecord]:
    """Either file, recognised by its content."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    head = text.lstrip()[:200].upper()
    if head.startswith("SYMBOL"):
        return parse_full_bhavcopy(text, expected)
    return parse_mto(text, expected)


@dataclass(frozen=True)
class DeliverySummary:
    """The stock page's delivery card: the newest day's delivered share and the 20 and
    120-session averages (share of the volume, 0-1; None without enough days)."""

    latest_day: date | None
    latest: float | None
    avg20: float | None
    avg120: float | None
    days: list[tuple[date, float]]  # (day, delivered share), oldest first


def summarize(rows: list[tuple[date, int, int]], keep: int = 60) -> DeliverySummary:
    """`rows` are (day, traded, deliverable), any order. Averages are of the daily
    shares, so a split in the window does not distort them."""
    shares = sorted((d, deliv / traded) for d, traded, deliv in rows if traded > 0)
    values = [v for _, v in shares]

    def mean(n: int) -> float | None:
        window = values[-n:]
        return sum(window) / len(window) if len(window) >= 0.75 * n else None

    return DeliverySummary(
        latest_day=shares[-1][0] if shares else None,
        latest=values[-1] if values else None,
        avg20=mean(20),
        avg120=mean(120),
        days=shares[-keep:],
    )

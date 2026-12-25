"""NSE trading calendar, and the calendar class every market's calendar uses.

Trading days are weekdays that are not exchange holidays, plus special weekend
sessions (e.g. Union Budget day). Years not present in the holiday file raise
UnknownCalendarYearError instead of silently treating every weekday as a trading day.
Early closes (the US's 13:00 ET days, `app/calendar/nyse.py`) are trading days whose
session ends early; NSE has none.
"""

import csv
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

DEFAULT_HOLIDAY_FILE = Path(__file__).with_name("nse_holidays.csv")


# NSE publishes next year's holidays in December; from this month on, a missing year
# gets a warning (on /setup and in the pre-open check).
WARN_FROM_MONTH = 11


class UnknownCalendarYearError(LookupError):
    pass


@dataclass(frozen=True)
class CalendarEntry:
    day: date
    kind: str
    description: str
    verified: bool


def load_entries(path: Path = DEFAULT_HOLIDAY_FILE) -> list[CalendarEntry]:
    with path.open(newline="") as f:
        rows = csv.DictReader(line for line in f if not line.startswith("#"))
        return [
            CalendarEntry(
                day=date.fromisoformat(r["date"]),
                kind=r["kind"],
                description=r["description"],
                verified=r["verified"].strip().lower() == "yes",
            )
            for r in rows
        ]


# How NSE publishes its list, for the coverage warning.
NSE_PUBLISH_NOTE = "NSE publishes the {year} list in December; add it (with the Muhurat session)"


class TradingCalendar:
    def __init__(
        self,
        entries: Iterable[CalendarEntry],
        *,
        exchange: str = "NSE",
        file_name: str = DEFAULT_HOLIDAY_FILE.name,
        publish_note: str = NSE_PUBLISH_NOTE,
        source_note: str = "the files NSE publishes",
    ) -> None:
        entries = list(entries)
        self.holidays = {e.day for e in entries if e.kind == "holiday"}
        self.special_sessions = {e.day for e in entries if e.kind == "special_session"}
        self.early_closes = {e.day for e in entries if e.kind == "early_close"}
        self.years = {e.day.year for e in entries}
        self.exchange = exchange
        self.file_name = file_name
        self.publish_note = publish_note
        self.source_note = source_note

    @classmethod
    def default(cls) -> "TradingCalendar":
        return cls(load_entries())

    def _check_year(self, day: date) -> None:
        if day.year not in self.years:
            raise UnknownCalendarYearError(
                f"No {self.exchange} holiday data for {day.year}; add it to {self.file_name}"
            )

    def is_trading_day(self, day: date) -> bool:
        self._check_year(day)
        if day in self.special_sessions:
            return True
        return day.weekday() < 5 and day not in self.holidays

    def is_early_close(self, day: date) -> bool:
        """A trading day whose session ends early (the US's 13:00 ET days)."""
        return day in self.early_closes and self.is_trading_day(day)

    def trading_days(self, start: date, end: date) -> Iterator[date]:
        """Trading days from start to end, both inclusive."""
        day = start
        while day <= end:
            if self.is_trading_day(day):
                yield day
            day += timedelta(days=1)

    def next_trading_day(self, day: date) -> date:
        day += timedelta(days=1)
        while not self.is_trading_day(day):
            day += timedelta(days=1)
        return day

    def previous_trading_day(self, day: date) -> date:
        day -= timedelta(days=1)
        while not self.is_trading_day(day):
            day -= timedelta(days=1)
        return day

    def coverage_warning(self, today: date) -> str | None:
        """A warning when the holiday file lacks this year, or (from November) next
        year; None when both are there."""
        if today.year not in self.years:
            return (
                f"The {self.exchange} holiday calendar has no {today.year} rows: Jeron "
                f"guesses trading days from weekdays and {self.source_note}, so a holiday "
                f"can look like missing data. Add {self.exchange}'s list to "
                f"backend/app/calendar/{self.file_name}."
            )
        nxt = today.year + 1
        if today.month >= WARN_FROM_MONTH and nxt not in self.years:
            return (
                f"The {self.exchange} holiday calendar has no {nxt} rows yet. "
                f"{self.publish_note.format(year=nxt)} to "
                f"backend/app/calendar/{self.file_name} before 1 Jan {nxt}; without it "
                "Jeron has to guess which weekdays are holidays."
            )
        return None

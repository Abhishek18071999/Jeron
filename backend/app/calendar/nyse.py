"""NYSE trading calendar, for the US instance (decision 0021).

The same `TradingCalendar` as NSE's, read from `nyse_holidays.csv`: holidays and the
13:00 ET early closes. NYSE publishes its calendar about three years ahead, so the
yearly warning from November only fires if the file falls behind.
"""

from pathlib import Path

from app.calendar.nse import TradingCalendar, load_entries

NYSE_HOLIDAY_FILE = Path(__file__).with_name("nyse_holidays.csv")


def nyse_calendar(path: Path = NYSE_HOLIDAY_FILE) -> TradingCalendar:
    return TradingCalendar(
        load_entries(path),
        exchange="NYSE",
        file_name=path.name,
        publish_note="NYSE publishes its holidays years ahead; add the {year} rows",
        source_note="the price files",
    )

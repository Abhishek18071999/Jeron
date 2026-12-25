"""US0 (decision 0021): the market profiles, the NYSE calendar, and the US instance's
command gate. No database."""

from datetime import date, time

import pytest

from app import cli
from app.calendar.nse import TradingCalendar, load_entries
from app.calendar.nyse import NYSE_HOLIDAY_FILE, nyse_calendar
from app.config import Settings, get_settings
from app.markets import Market, profile_for
from app.markets.us import US_COMMANDS


def test_india_is_the_default_market(monkeypatch):
    monkeypatch.delenv("JERON_MARKET", raising=False)
    assert Settings().market == Market.IN
    assert Settings().profile.name == "India"


def test_market_setting_picks_the_profile(monkeypatch):
    monkeypatch.setenv("JERON_MARKET", "us")
    profile = Settings().profile
    assert profile.market == Market.US
    assert profile.currency == "USD" and profile.timezone == "America/New_York"


def test_unknown_market_is_refused(monkeypatch):
    monkeypatch.setenv("JERON_MARKET", "uk")
    with pytest.raises(ValueError):
        Settings()


def test_india_profile_matches_what_india_runs_today():
    india = profile_for("in")
    assert india.currency == "INR" and india.timezone == "Asia/Kolkata"
    assert (india.session_open, india.session_close) == (time(9, 15), time(15, 30))
    assert india.benchmark_index == "NIFTY 500" and india.has_price_bands
    # India's calendar is the NSE file, unchanged.
    assert india.calendar().holidays == TradingCalendar.default().holidays
    # Every India command still runs.
    assert india.allows("daily") and india.allows("backfill") and india.allows("market")


def test_us_profile():
    us = profile_for(Market.US)
    assert us.currency_symbol == "$" and us.settlement_days == 1
    assert (us.session_open, us.session_close, us.early_close) == (
        time(9, 30),
        time(16, 0),
        time(13, 0),
    )
    assert not us.has_price_bands and us.benchmark_index == "S&P 500"


@pytest.mark.parametrize(
    "command",
    [
        "preopen",
        "weekly",
        "fundamentals-fetch",
        "news-label",
        "deals",
        "crosscheck",
        "asm-import",
    ],
)
def test_us_never_runs_india_jobs(command):
    assert not profile_for(Market.US).allows(command)


def test_us_commands():
    assert {
        "auth-setup",
        "api-token",
        "stop-all",
        "resume",
        "market",
        "lists",
        "backfill",
        "quality",
        "daily",
        "scan",
        "backtest",
        "paper",
        "alerts",
        "edgar",
        "tradebook",
        "watchdog",
    } == US_COMMANDS


def test_cli_refuses_an_india_job_on_the_us_instance(monkeypatch, capsys):
    monkeypatch.setenv("JERON_MARKET", "us")
    get_settings.cache_clear()
    try:
        assert cli.main(["preopen"]) == 2
    finally:
        get_settings.cache_clear()
    err = capsys.readouterr().err
    assert "not built for the USA market yet" in err and "market" in err


# The NYSE calendar.


def test_nyse_file_is_valid():
    entries = load_entries(NYSE_HOLIDAY_FILE)
    assert {e.kind for e in entries} == {"holiday", "early_close"}
    for e in entries:
        assert e.day.weekday() < 5, f"{e.day} falls on a weekend"
    days = [e.day for e in entries]
    assert len(days) == len(set(days))


def test_nyse_holidays_and_early_closes():
    cal = nyse_calendar()
    assert not cal.is_trading_day(date(2026, 11, 26))  # Thanksgiving
    assert cal.is_trading_day(date(2026, 11, 27)) and cal.is_early_close(date(2026, 11, 27))
    assert cal.is_early_close(date(2026, 12, 24))
    assert not cal.is_early_close(date(2026, 12, 23))
    assert not cal.is_trading_day(date(2027, 7, 5))  # 4 July on a Sunday, observed Monday
    assert not cal.is_trading_day(date(2027, 12, 24))  # Christmas on a Saturday
    assert cal.next_trading_day(date(2026, 4, 2)) == date(2026, 4, 6)  # Good Friday
    # India's holidays are not the US's.
    assert cal.is_trading_day(date(2026, 10, 20))


def test_nyse_unknown_year_names_its_own_file():
    cal = nyse_calendar()
    with pytest.raises(LookupError, match="No NYSE holiday data for 2031; add it to nyse_"):
        cal.is_trading_day(date(2031, 1, 2))


def test_nyse_coverage_warning():
    cal = nyse_calendar()
    assert cal.coverage_warning(date(2026, 12, 1)) is None
    note = cal.coverage_warning(date(2027, 11, 2))
    assert note is not None and "NYSE holiday calendar has no 2028 rows yet" in note
    assert "nyse_holidays.csv" in note


def test_nyse_file_covers_this_year():
    """Fails from 1 January of a year missing from nyse_holidays.csv."""
    assert date.today().year in nyse_calendar().years


def test_instance_route_says_which_market(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.delenv("JERON_API_TOKEN", raising=False)
    monkeypatch.setenv("JERON_MARKET", "us")
    get_settings.cache_clear()
    try:
        body = TestClient(app).get("/instance").json()
    finally:
        get_settings.cache_clear()
    assert body["market"] == "us" and body["currency_symbol"] == "$"
    assert body["timezone"] == "America/New_York" and body["session_close"] == "16:00"

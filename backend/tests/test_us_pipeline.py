"""US1's pure parts (docs/plans/US1.md): listings, the quality report, the session a
run is for, the reused-ticker check, and the US scheduler's jobs. No database."""

from datetime import date, datetime

from app import us_scheduler
from app.calendar.nyse import nyse_calendar
from app.data.us import quality
from app.data.us.listings import parse_listings
from app.data.us.pipeline import ET, data_covers, session_for, unchanged_run
from app.enums import Exchange, QualityStatus

NASDAQ = (
    (
        "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|"
        "NextShares\n"
    )
    + """AAPL|Apple Inc. - Common Stock|Q|N|N|100|N|N
QQQ|Invesco QQQ Trust|G|N|N|100|Y|N
ZZZT|Test issue|Q|Y|N|100|N|N
File Creation Time: 1224202618:01|||||||
"""
)
OTHER = """ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
BRK.B|Berkshire Hathaway Inc. Class B|N|BRK.B|N|100|N|BRK.B
CBOE|Cboe Global Markets, Inc.|Z|CBOE|N|100|N|CBOE
IEXX|On IEX only|V|IEXX|N|100|N|IEXX
File Creation Time: 1224202618:01|||||||
"""


def test_listings_by_exchange_without_test_issues():
    listings = parse_listings(NASDAQ, OTHER)
    assert set(listings) == {"AAPL", "QQQ", "BRK.B", "CBOE"}
    assert listings["AAPL"].exchange == Exchange.NASDAQ
    assert listings["BRK.B"].exchange == Exchange.NYSE
    assert listings["CBOE"].exchange == Exchange.CBOE_BZX
    assert listings["QQQ"].etf and not listings["AAPL"].etf


def _bar(close=100.0, volume=1000, prev=100.0, split=False, unchanged=1):
    return quality.DayBar(close, volume, prev, split, unchanged)


INDICES = {"S&P 500": 5000.0, "VIX": 15.0}
DAY = date(2026, 6, 1)


def test_a_clean_day_passes():
    members = {f"S{i}" for i in range(100)}
    status, details = quality.report(DAY, members, {s: _bar() for s in members}, INDICES)
    assert status == QualityStatus.PASS
    assert details["coverage"] == 1.0 and details["second_source"].startswith("none")


def test_coverage_warns_below_99_and_fails_below_95():
    members = {f"S{i}" for i in range(100)}
    some = {s: _bar() for s in sorted(members)[:98]}
    assert quality.report(DAY, members, some, INDICES)[0] == QualityStatus.WARN
    few = {s: _bar() for s in sorted(members)[:94]}
    status, details = quality.report(DAY, members, few, INDICES)
    assert status == QualityStatus.FAIL and "94.0%" in details["problems"][0]


def test_a_missing_index_fails():
    members = {"A"}
    status, details = quality.report(DAY, members, {"A": _bar()}, {"S&P 500": 5000.0})
    assert status == QualityStatus.FAIL and details["problems"] == ["no close for VIX"]


def test_big_moves_without_a_split_zero_volume_and_stale_closes_warn():
    members = {"A", "B", "C", "D"}
    bars = {
        "A": _bar(close=70.0, prev=100.0),  # -30%, no split
        "B": _bar(close=50.0, prev=100.0, split=True),  # a 2-for-1 split: fine
        "C": _bar(volume=0),
        "D": _bar(unchanged=5),
    }
    status, details = quality.report(DAY, members, bars, INDICES)
    assert status == QualityStatus.WARN
    assert details["big_moves"] == {"A": -0.3}
    assert details["zero_volume"] == ["C"] and details["stale"] == ["D"]


def test_unchanged_run():
    assert unchanged_run([1.0, 2.0, 2.0, 2.0]) == 3
    assert unchanged_run([2.0]) == 1


def test_the_session_a_run_is_for():
    cal = nyse_calendar()
    # Before 18:00 ET: the session before. After: today's.
    assert session_for(datetime(2026, 6, 2, 17, 0, tzinfo=ET), cal) == date(2026, 6, 1)
    assert session_for(datetime(2026, 6, 2, 18, 30, tzinfo=ET), cal) == date(2026, 6, 2)
    # A holiday (Thanksgiving) and the weekend: the last session.
    assert session_for(datetime(2026, 11, 26, 20, 0, tzinfo=ET), cal) == date(2026, 11, 25)
    assert session_for(datetime(2026, 6, 6, 12, 0, tzinfo=ET), cal) == date(2026, 6, 5)
    # 04:00 IST on Tuesday is still Monday evening in New York.
    ist = datetime.fromisoformat("2026-06-02T04:00:00+05:30")
    assert session_for(ist, cal) == date(2026, 6, 1)


def test_a_reused_ticker_does_not_cover_the_old_membership():
    old = [(None, date(2016, 1, 4))]
    # Data from a company that listed in 2020 under the old ticker.
    why = data_covers(date(2020, 3, 2), date(2025, 1, 2), old, date(2010, 1, 1), date(2025, 1, 2))
    assert why == "data starts 2020-03-02, membership 2011-01-01"
    # Data covering the membership is fine; a range starting later is measured from it.
    assert (
        data_covers(date(2010, 1, 4), date(2016, 1, 1), old, date(2010, 1, 1), date(2025, 1, 2))
        is None
    )
    assert (
        data_covers(date(2015, 2, 23), date(2016, 1, 1), old, date(2015, 2, 23), date(2025, 1, 2))
        is None
    )
    # Data that stops long before the member left.
    why = data_covers(date(2010, 1, 4), date(2014, 1, 2), old, date(2010, 1, 1), date(2025, 1, 2))
    assert why is not None and why.startswith("data ends")


# --- The US scheduler -----------------------------------------------------------------


def _recorder():
    calls: list[list[str]] = []

    def run(argv: list[str]) -> int:
        calls.append(argv)
        return 0

    return calls, run


def test_daily_job_runs_after_the_us_close_on_trading_days_only():
    calls, run = _recorder()
    us_scheduler.daily_job(run, lambda: datetime(2026, 6, 2, 18, 30, tzinfo=ET))
    assert calls == [["daily", "--date", "2026-06-02"]]
    assert us_scheduler.daily_job(run, lambda: datetime(2026, 7, 3, 18, 30, tzinfo=ET)) is None
    assert len(calls) == 1  # 3 July 2026: Independence Day observed


def test_retry_only_when_the_day_has_no_good_report():
    calls, run = _recorder()
    at = lambda: datetime(2026, 6, 2, 22, 0, tzinfo=ET)  # noqa: E731
    us_scheduler.retry_job(run, at, lambda d: QualityStatus.WARN)
    assert calls == []
    us_scheduler.retry_job(run, at, lambda d: QualityStatus.FAIL)
    us_scheduler.retry_job(run, at, lambda d: None)
    assert calls == [["daily", "--date", "2026-06-02"]] * 2


def test_catch_up_backfills_an_empty_database_then_runs_daily_and_the_first_backtest():
    calls, run = _recorder()
    at = lambda: datetime(2026, 6, 3, 9, 0, tzinfo=ET)  # noqa: E731
    ran = us_scheduler.catch_up(run, at, lambda: False, lambda d: None, lambda: False)
    assert ran == ["backfill", "daily", "backtest"]
    assert calls == [
        ["backfill", "--start", "2010-01-01"],
        ["daily", "--date", "2026-06-02"],
        ["backtest"],
    ]
    calls.clear()
    done = us_scheduler.catch_up(run, at, lambda: True, lambda d: QualityStatus.PASS, lambda: True)
    assert done == [] and calls == []


def test_watchdog_job_on_trading_days():
    calls, run = _recorder()
    us_scheduler.watchdog_job(run, lambda: datetime(2026, 6, 2, 23, 30, tzinfo=ET))
    us_scheduler.watchdog_job(run, lambda: datetime(2026, 6, 6, 23, 30, tzinfo=ET))
    assert calls == [["watchdog"]]


def test_alerts_job_runs_on_trading_days():
    calls, run = _recorder()
    us_scheduler.alerts_job(run, lambda: datetime(2026, 6, 2, 21, 30, tzinfo=ET))
    us_scheduler.alerts_job(run, lambda: datetime(2026, 6, 6, 21, 30, tzinfo=ET))  # Saturday
    assert calls == [["alerts"]]


def test_us_summary_text():
    from app.alerts.us_format import FOOTER, summary_text

    assert summary_text({"data": None}).endswith(FOOTER)
    o = {
        "data": {
            "date": "2026-06-02",
            "status": "warn",
            "members": 503,
            "with_bar": 493,
            "problems": [],
            "warnings": ["98.0% of the 503 members have a bar"],
        },
        "scan": {
            "date": "2026-06-02",
            "status": "ok",
            "universe_size": 490,
            "rows": [{"symbol": "AAPL", "score": 88.6}, {"symbol": "GM", "score": 89.1}],
        },
        "signals": {"date": "2026-06-02", "rows": [{"ticker": "AAPL"}, {"ticker": "KO"}]},
        "paper": [
            {
                "strategy_version": "momentum-us-v1",
                "equity": 102345.6,
                "return_pct": 2.3,
                "open_positions": 4,
            }
        ],
    }
    text = summary_text(o)
    assert "2026-06-02 (New York close): data WARN, 493/503" in text
    assert "Scan: 490 stocks; top: AAPL 89, GM 89" in text
    assert "Research signals (2): AAPL, KO" in text
    assert "Paper momentum-us-v1: $102,346 (+2.3%), 4 open" in text
    assert "₹" not in text and "research only" in text
    # My real positions (US7): one below its stop, one lot near its long-term date.
    o["positions"] = [
        {"symbol": "NVDA", "last_close": 170.5, "stop": 172.0, "action": "sell at the next open"},
        {"symbol": "AAPL", "last_close": 278.85, "stop": 250.0, "action": "hold"},
    ]
    o["tax_soon"] = ["AAPL: 10 shares bought 01 Feb 2024 become long-term on 02 Feb 2026"]
    text = summary_text(o)
    assert "⚠ NVDA: closed at $170.50, below the stop $172.00: sell at the next open." in text
    assert "AAPL: closed" not in text
    assert "Tax: AAPL: 10 shares bought 01 Feb 2024 become long-term" in text


def test_edgar_job_waits_for_a_contact(monkeypatch):
    from app.config import get_settings

    calls, run = _recorder()
    monkeypatch.delenv("JERON_US_SEC_USER_AGENT", raising=False)
    get_settings.cache_clear()
    assert us_scheduler.edgar_job(run) is None and calls == []
    monkeypatch.setenv("JERON_US_SEC_USER_AGENT", "Jeron research test@example.com")
    get_settings.cache_clear()
    us_scheduler.edgar_job(run)
    get_settings.cache_clear()
    assert calls == [["edgar"]]

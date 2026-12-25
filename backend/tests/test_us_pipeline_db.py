"""US1's jobs on a real database with a fake network (docs/plans/US1.md): lists,
backfill, daily and quality, and the CLI dispatching them in the US instance only."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import cli
from app.config import get_settings
from app.data.us import pipeline
from app.data.us.listings import NASDAQ_LISTED, OTHER_LISTED
from app.db import get_engine
from app.enums import CorporateActionType, Exchange, QualityStatus
from app.markets import Market
from app.markets.guard import check_database
from app.models import (
    CorporateAction,
    DailyBar,
    DataQualityReport,
    IndexBar,
    IndexMembership,
    Instrument,
)
from tests.conftest import TEST_DATABASE_URL, requires_db, reset_database
from tests.test_migrations import BACKEND_DIR

pytestmark = requires_db

CURRENT = """{| class="wikitable sortable" id="constituents"
|-
! Symbol !! Security !! Sector !! Sub-Industry !! HQ !! Date added !! CIK !! Founded
|-
|| {{NyseSymbol|AAA}}
|| [[Alpha Corp]]
|| Industrials
|| Machinery
|| Ohio
|| 2005-01-03
|| 1
|| 1950
|-
|| {{NasdaqSymbol|BBB}}
|| [[Beta Inc]]
|| Information Technology
|| Software
|| California
|| 2015-03-02
|| 2
|| 1990
|}
"""
CHANGES = """{| class="wikitable sortable" id="changes"
|-
! Effective Date !! Added !! !! Removed !! !! Reason !! Refs
|-
|| March 2, 2015
|| BBB
|| [[Beta Inc]]
|| CCC
|| [[Gamma Co]]
|| Acquired.
||
|-
|| March 2, 2015
||
||
|| OLD
|| [[Old Co]]
|| Market cap.
||
|}
"""
NASDAQ = (
    "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|"
    "NextShares\nBBB|Beta Inc - Common Stock|Q|N|N|100|N|N\n"
)
OTHER = (
    "ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol"
    "\nAAA|Alpha Corp Common Stock|N|AAA|N|100|N|AAA\n"
)


def _weekdays(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _chart(days, closes, splits=(), dividends=()):
    ts = [int(datetime(d.year, d.month, d.day, 14, 30, tzinfo=UTC).timestamp()) for d in days]
    stamp = {d: t for d, t in zip(days, ts, strict=True)}
    return {
        "chart": {
            "result": [
                {
                    "meta": {"gmtoffset": -18000},
                    "timestamp": ts,
                    "indicators": {
                        "quote": [
                            {
                                "open": closes,
                                "high": [c * 1.01 for c in closes],
                                "low": [c * 0.99 for c in closes],
                                "close": closes,
                                "volume": [1000] * len(days),
                            }
                        ]
                    },
                    "events": {
                        "splits": {
                            str(i): {"date": stamp[d], "numerator": n, "denominator": m}
                            for i, (d, n, m) in enumerate(splits)
                        },
                        "dividends": {
                            str(i): {"date": stamp[d], "amount": a}
                            for i, (d, a) in enumerate(dividends)
                        },
                    },
                }
            ]
        }
    }


DAYS = _weekdays(date(2015, 2, 23), date(2015, 3, 6))
SPLIT_DAY = date(2015, 3, 3)
CHARTS = {
    # A 2-for-1 split on 3 March: Yahoo shows 50 before it (raw 100), 51 after.
    "AAA": _chart(
        DAYS,
        [50.0 if d < SPLIT_DAY else 51.0 for d in DAYS],
        splits=[(SPLIT_DAY, 2, 1)],
        dividends=[(date(2015, 2, 25), 0.25)],
    ),
    "BBB": _chart(DAYS, [20.0 + i for i in range(len(DAYS))]),
    "CCC": _chart([d for d in DAYS if d < date(2015, 3, 2)], [30.0] * 5),
    # The ticker OLD now belongs to a company that listed on 4 March: not the old member.
    "OLD": _chart([d for d in DAYS if d >= date(2015, 3, 4)], [9.0] * 3),
    "^GSPC": _chart(DAYS, [2100.0] * len(DAYS)),
    "^SP500TR": _chart(DAYS, [4000.0] * len(DAYS)),
    "^VIX": _chart(DAYS, [14.0] * len(DAYS)),
}


class FakeNet:
    """Serves the canned pages; anything else (NSE, say) fails the test."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    def get(self, url: str, params: dict[str, str] | None = None) -> bytes:
        self.urls.append(url)
        pages = {
            pipeline.WIKI_CURRENT: CURRENT,
            pipeline.WIKI_CHANGES: CHANGES,
            NASDAQ_LISTED: NASDAQ,
            OTHER_LISTED: OTHER,
        }
        if url in pages:
            return pages[url].encode()
        prefix = pipeline.CHART.format(ticker="")
        if url.startswith(prefix):
            ticker = url[len(prefix) :]
            if ticker in CHARTS:
                return json.dumps(CHARTS[ticker]).encode()
            from app.data.http import NotPublishedError

            raise NotPublishedError(url)
        raise AssertionError(f"unexpected request: {url}")


@pytest.fixture
def session(monkeypatch):
    monkeypatch.setenv("JERON_DATABASE_URL", TEST_DATABASE_URL or "")
    monkeypatch.setenv("JERON_MARKET", "us")
    get_settings.cache_clear()
    get_engine.cache_clear()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    reset_database(config)
    with Session(get_engine()) as s:
        check_database(s, Market.US)
        yield s
    # Leave the test database unmarked: other tests (the migrations) run as India.
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM market_marker"))
    get_engine().dispose()
    get_settings.cache_clear()
    get_engine.cache_clear()


def _log(lines):
    return lines.append


def test_lists_store_us_instruments_and_point_in_time_membership(session):
    lines: list[str] = []
    net = FakeNet()
    pipeline.refresh_lists(session, net.get, date(2015, 3, 6), _log(lines))
    inst = {i.symbol: i for i in session.scalars(select(Instrument))}
    assert inst["AAA"].exchange == Exchange.NYSE and inst["AAA"].name == "Alpha Corp"
    assert (
        inst["BBB"].exchange == Exchange.NASDAQ and inst["BBB"].sector == "Information Technology"
    )
    # Tickers no longer listed: exchange not known.
    assert inst["CCC"].exchange == Exchange.US and inst["OLD"].exchange == Exchange.US
    rows = {
        (inst_by_id.symbol, m.start_date, m.end_date)
        for m in session.scalars(select(IndexMembership))
        for inst_by_id in [session.get(Instrument, m.instrument_id)]
    }
    assert rows == {
        ("AAA", date(2011, 1, 1), None),
        ("BBB", date(2015, 3, 2), None),
        ("CCC", date(2011, 1, 1), date(2015, 3, 2)),
        ("OLD", date(2011, 1, 1), date(2015, 3, 2)),
    }
    assert pipeline.members_on(session, date(2015, 3, 1)) == {"AAA", "CCC", "OLD"}
    assert pipeline.members_on(session, date(2015, 3, 2)) == {"AAA", "BBB"}
    # A second refresh adds nothing.
    pipeline.refresh_lists(session, net.get, date(2015, 3, 6), _log(lines))
    assert len(session.scalars(select(IndexMembership)).all()) == 4


def test_backfill_stores_raw_prices_actions_and_indices_and_skips_a_reused_ticker(session):
    lines: list[str] = []
    out = pipeline.backfill(
        session, FakeNet().get, DAYS[0], DAYS[-1], date(2015, 3, 6), _log(lines)
    )
    assert out["skipped"] == {"OLD": "data starts 2015-03-04, membership 2015-02-23"}
    aaa = session.scalar(select(Instrument.id).where(Instrument.symbol == "AAA"))
    closes = dict(
        session.execute(
            select(DailyBar.trade_date, DailyBar.close).where(
                DailyBar.instrument_id == aaa, DailyBar.source == "yahoo"
            )
        ).all()
    )
    # Stored raw: 100 before the split (Yahoo showed 50), 51 after.
    assert closes[date(2015, 3, 2)] == Decimal("100.00")
    assert closes[SPLIT_DAY] == Decimal("51.00")
    actions = session.scalars(select(CorporateAction).where(CorporateAction.instrument_id == aaa))
    kinds = {(a.action_type, a.ex_date) for a in actions}
    assert (CorporateActionType.SPLIT, SPLIT_DAY) in kinds
    assert (CorporateActionType.DIVIDEND, date(2015, 2, 25)) in kinds
    assert session.scalar(
        select(IndexBar.close).where(IndexBar.index_name == "VIX", IndexBar.trade_date == SPLIT_DAY)
    ) == Decimal("14.0000")
    old = session.scalar(select(Instrument.id).where(Instrument.symbol == "OLD"))
    assert session.scalars(select(DailyBar).where(DailyBar.instrument_id == old)).first() is None
    # A second backfill adds no row.
    before = len(session.scalars(select(DailyBar)).all())
    pipeline.backfill(session, FakeNet().get, DAYS[0], DAYS[-1], date(2015, 3, 6), _log(lines))
    assert len(session.scalars(select(DailyBar)).all()) == before


def test_daily_stores_the_day_and_its_quality_report(session):
    lines: list[str] = []
    net = FakeNet()
    pipeline.refresh_lists(session, net.get, date(2015, 3, 4), _log(lines))
    status = pipeline.daily(session, net.get, date(2015, 3, 4), date(2015, 3, 4), _log(lines))
    assert status == QualityStatus.PASS
    report = session.scalar(
        select(DataQualityReport).where(DataQualityReport.trade_date == date(2015, 3, 4))
    )
    assert report is not None and report.details["members"] == 2
    # The split day is not a big move: the split explains it.
    status, details = pipeline.build_quality(session, SPLIT_DAY)
    assert details["big_moves"] == {} and status == QualityStatus.PASS
    # A day when a member has no bar and VIX is missing fails.
    session.execute(IndexBar.__table__.delete().where(IndexBar.index_name == "VIX"))
    session.commit()
    status, details = pipeline.build_quality(session, date(2015, 3, 4))
    assert status == QualityStatus.FAIL and "no close for VIX" in details["problems"]
    assert not any("nseindia" in u or "nsearchives" in u for u in net.urls)


def test_the_us_cli_runs_the_us_pipeline(session, monkeypatch, capsys):
    net = FakeNet()

    class FakeFetcher:
        def __init__(self, *a, **k) -> None:
            self.get = net.get

    monkeypatch.setattr(cli, "Fetcher", FakeFetcher)
    assert cli.main(["lists"]) == 0
    assert cli.main(["daily", "--date", "2015-03-04"]) == 0
    assert cli.main(["quality", "--start", "2015-03-03", "--end", "2015-03-04"]) == 0
    # Over the whole range: `daily` fetched only 4 March's members, so the February days
    # (when CCC and OLD were members too) fail for missing bars, and 2 March warns
    # (AAA's close unchanged for 6 sessions).
    assert cli.main(["quality", "--start", "2015-02-23", "--end", "2015-03-06"]) == 1
    out = capsys.readouterr().out
    assert "S&P 500: 2 members today" in out and "2015-03-04: PASS" in out
    assert "2015-02-23: FAIL (1/3)" in out and "2015-03-02: WARN (2/2)" in out
    assert all("nse" not in u for u in net.urls)
    # India's jobs still refuse to run here.
    assert cli.main(["preopen"]) == 2
    # The kill switch works in the US instance, in its own database.
    assert cli.main(["stop-all", "--reason", "testing the US switch"]) == 0
    assert cli.main(["resume"]) == 0


def test_the_us_scan_scores_the_members_and_blocks_a_bad_day(session, monkeypatch):
    from app.models import ScanResult, ScanRun
    from app.scan import us_job

    lines: list[str] = []
    net = FakeNet()
    pipeline.refresh_lists(session, net.get, date(2015, 3, 4), _log(lines))
    pipeline.daily(session, net.get, date(2015, 3, 4), date(2015, 3, 4), _log(lines))
    # The test data is 10 sessions and thin: let the universe rules pass it.
    monkeypatch.setattr(us_job, "MIN_HISTORY", 3)
    monkeypatch.setattr(us_job, "MIN_MEDIAN_DOLLAR_VOLUME", Decimal(0))
    out = us_job.run_us_scan(session, date(2015, 3, 4), log=_log(lines))
    assert out.status == "ok" and out.universe_size == 2
    run = session.get(ScanRun, out.run_id)
    assert run is not None and run.score_version == "tech-us-v1"
    assert run.details["benchmark"] == "S&P 500 TR"
    rows = session.scalars(select(ScanResult).where(ScanResult.run_id == out.run_id)).all()
    assert {r.symbol for r in rows} == {"AAA", "BBB"} and sorted(r.rank for r in rows) == [1, 2]
    # A day with no quality report is stored as blocked, saying why.
    blocked = us_job.run_us_scan(session, date(2015, 3, 5))
    assert blocked.status == "blocked" and "no data-quality report" in blocked.reasons[0]


def test_us_backtests_need_enough_history(session):
    from app.backtest.us_job import load_us_market, run_us_backtests

    lines: list[str] = []
    net = FakeNet()
    pipeline.backfill(session, net.get, DAYS[0], DAYS[-1], date(2015, 3, 6), _log(lines))
    market = load_us_market(session, DAYS[0], DAYS[-1])
    assert set(market.symbols) >= {"AAA", "BBB"} and len(market.days) == len(DAYS)
    assert run_us_backtests(session, DAYS[0], DAYS[-1], 100_000.0, log=_log(lines)) == []
    assert any("No US backtest" in line for line in lines)


def test_us_backtests_are_saved_labelled_and_never_live_eligible(session):
    from app.backtest.market import build_market
    from app.backtest.us_job import run_us_backtests
    from app.models import BacktestRun
    from tests.test_backtest_walkforward import synthetic_inputs

    market = build_market(synthetic_inputs(n_days=1300, n_stocks=30))
    runs = run_us_backtests(session, market.days[0], market.days[-1], 100_000.0, market=market)
    assert [r.strategy_version for r in runs] == ["momentum-us-v1", "low-vol-us-v1"]
    for run in session.scalars(select(BacktestRun)):
        assert run.summary["market"] == "us" and "research only" in run.summary["label"]
        assert run.live_eligible is False and run.summary["live_eligible"] is False
        gate = run.summary["gate_t"]
        assert gate["passed"] is None and "no SPY" in gate["note"]  # no SPY stored here
        assert gate["strategy_after_tax"] <= gate["strategy_pre_tax"] + 1e-6


def test_us_paper_accounts_trade_in_dollars_and_research_only(session):
    from app.backtest.market import build_market
    from app.backtest.us_job import run_us_backtests
    from app.models import PaperAccount, ScanRun, SignalRecord
    from app.paper.us_job import run_us_paper
    from tests.test_backtest_walkforward import synthetic_inputs

    market = build_market(synthetic_inputs(n_days=1300, n_stocks=30))
    day = market.days[-1]
    # No US scan for the day: blocked.
    assert run_us_paper(session, day, market=market).status == "blocked"
    run_us_backtests(session, market.days[0], day, 100_000.0, market=market)
    first = market.days[-260]
    for d in (first, day):
        session.add(ScanRun(trade_date=d, score_version="tech-us-v1", status="ok", details={}))
    session.commit()
    out = run_us_paper(session, first, market=market)
    assert out.status == "ok"
    opened = {a.strategy_key for a in out.accounts if a.status == "ok"}
    assert opened == {"momentum-us", "low-vol-us"}
    # The two that need SEC EDGAR have no backtest without it.
    waiting = {a.strategy_key for a in out.accounts if a.status == "no_backtest"}
    assert waiting == {"earnings-drift-us", "quality-momentum-us"}
    accounts = session.scalars(select(PaperAccount)).all()
    assert len(accounts) == 2 and not any(a.live_eligible for a in accounts)
    later = run_us_paper(session, day, market=market)
    assert later.status == "ok"
    signals = session.scalars(select(SignalRecord)).all()
    assert signals, "the replay should issue signals over 260 sessions"
    for s in signals:
        assert s.research_only
        assert "$" in s.payload["stop"]["reason"] and "₹" not in json.dumps(s.payload)
        assert "upper circuit" not in s.payload["invalidation"]
        assert s.payload["data_as_of"].endswith("16:00:00-05:00") or s.payload[
            "data_as_of"
        ].endswith("16:00:00-04:00")


def test_us_overview_api_and_summary(session, monkeypatch, capsys):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.scan import us_job

    lines: list[str] = []
    net = FakeNet()
    pipeline.refresh_lists(session, net.get, date(2015, 3, 4), _log(lines))
    pipeline.daily(session, net.get, date(2015, 3, 4), date(2015, 3, 4), _log(lines))
    monkeypatch.setattr(us_job, "MIN_HISTORY", 3)
    monkeypatch.setattr(us_job, "MIN_MEDIAN_DOLLAR_VOLUME", Decimal(0))
    us_job.run_us_scan(session, date(2015, 3, 4))
    monkeypatch.delenv("JERON_API_TOKEN", raising=False)
    client = TestClient(app)
    body = client.get("/us/overview").json()
    assert body["market"] == "us" and body["instance"]["currency"] == "USD"
    assert body["data"]["date"] == "2015-03-04" and body["data"]["status"] == "pass"
    assert [r["symbol"] for r in body["scan"]["rows"]] and body["scan"]["universe_size"] == 2
    assert "S&P 500 fund" in body["baseline"]
    assert client.get("/us/scan").json()["date"] == "2015-03-04"
    # No alert channel set up: the summary is printed, not sent.
    assert cli.main(["alerts"]) == 0
    assert "Jeron USA" in capsys.readouterr().out
    # India's API never answers the US views.
    monkeypatch.setenv("JERON_MARKET", "in")
    get_settings.cache_clear()
    assert client.get("/us/overview").status_code == 404


def test_edgar_is_off_without_a_contact_and_loads_once_with_one(session, monkeypatch, capsys):
    from app.data.us import edgar
    from app.data.us.edgar_job import load_edgar
    from app.models import UsFact, UsFiling
    from tests.test_us_edgar import FACTS, SUBMISSIONS, TICKERS

    monkeypatch.delenv("JERON_US_SEC_USER_AGENT", raising=False)
    get_settings.cache_clear()
    assert cli.main(["edgar"]) == 2
    assert "JERON_US_SEC_USER_AGENT" in capsys.readouterr().out

    pages = {
        edgar.TICKERS_URL: TICKERS,
        edgar.SUBMISSIONS_URL.format(cik=320193): SUBMISSIONS,
        edgar.FACTS_URL.format(cik=320193): FACTS,
    }

    def get(url, params=None):
        from app.data.http import NotPublishedError

        if url not in pages:
            raise NotPublishedError(url)
        return json.dumps(pages[url]).encode()

    lines: list[str] = []
    out = load_edgar(session, get, ["AAPL", "ZZZZ"], lines.append)
    assert out["filings"] == 2 and out["unknown"] == ["ZZZZ"] and not out["implausible"]
    load_edgar(session, get, ["AAPL"], lines.append)  # again: nothing new
    assert len(session.scalars(select(UsFiling)).all()) == 2
    facts = session.scalars(select(UsFact).where(UsFact.name == "gross_profit")).all()
    q3 = [f for f in facts if f.end == date(2025, 9, 30)]
    assert len(q3) == 1 and q3[0].value == Decimal("100.00")


def test_ibkr_import_and_the_us_portfolio_through_a_split(session):
    from app.journal.importer import import_ibkr
    from app.models import JournalEntry
    from app.portfolio.us_service import us_portfolio

    lines: list[str] = []
    net = FakeNet()
    pipeline.backfill(session, net.get, DAYS[0], DAYS[-1], date(2015, 3, 6), _log(lines))
    flex = (
        '"AssetClass","CurrencyPrimary","Symbol","TradeID","TradeDate","Buy/Sell","Quantity",'
        '"TradePrice","IBCommission"\n'
        '"STK","USD","AAA","7001","20150226","BUY","10","100","-1"\n'
    )
    first = import_ibkr(session, flex)
    assert (first.added, first.new_entries, first.problems) == (1, 1, [])
    assert import_ibkr(session, flex).already == 1  # the same file again adds nothing
    # Bought 10 at 100 before the 2-for-1 split of 3 March: 20 shares at 50 today.
    view = us_portfolio(session, date(2015, 3, 6))
    (pos,) = view["positions"]
    assert pos["shares"] == 20 and pos["avg_entry"] == pytest.approx(50.0)
    assert pos["last_close"] == pytest.approx(51.0) and pos["action"] == "hold"
    assert view["lots"][0]["shares"] == 20 and view["lots"][0]["days_left"] > 600
    assert any("Schedule FA" in n for n in view["notes"])
    entry = session.scalars(select(JournalEntry)).one()
    entry.stop = Decimal("52")
    session.commit()
    (pos,) = us_portfolio(session, date(2015, 3, 6))["positions"]
    assert pos["action"].startswith("sell at the next open")


def test_us_watchdog_says_when_the_day_has_no_report(session, monkeypatch, capsys):
    from datetime import datetime as dt

    from app.enums import QualityStatus as Q
    from app.models import DataQualityReport

    class Frozen(dt):
        @classmethod
        def now(cls, tz=None):  # 2026-06-02 23:30 New York, a Tuesday
            return dt(2026, 6, 2, 23, 30, tzinfo=pipeline.ET).astimezone(tz)

    monkeypatch.setattr(cli, "datetime", Frozen)
    assert cli.main(["watchdog"]) == 1
    assert "no data report for 2026-06-02" in capsys.readouterr().out
    session.add(DataQualityReport(trade_date=date(2026, 6, 2), status=Q.PASS, details={}))
    session.commit()
    assert cli.main(["watchdog"]) == 0

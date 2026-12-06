"""The data pipeline and API end to end, on a real Postgres with fake sources."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calendar.nse import TradingCalendar
from app.config import get_settings
from app.data import pipeline, store
from app.data.http import FetchError, NotPublishedError
from app.data.provider import CorporateActionRecord
from app.data.yahoo import YahooHistory
from app.db import get_engine
from app.enums import CorporateActionType, QualityStatus
from app.main import app
from app.models import DataQualityReport
from tests.conftest import TEST_DATABASE_URL, requires_db, reset_database
from tests.helpers import bar, pr_zip, udiff_row, udiff_zip

BACKEND_DIR = Path(__file__).resolve().parents[1]
DAYS = [
    date(2024, 10, 21),
    date(2024, 10, 22),
    date(2024, 10, 24),
    date(2024, 10, 25),
    date(2024, 10, 28),
    date(2024, 10, 29),
]
HOLIDAY = date(2024, 10, 23)  # pretend NSE was shut
TODAY = date(2024, 11, 10)

# RELIANCE: raw closes with the 1:1 bonus on 10-28 (prices halve).
RELIANCE = {
    DAYS[0]: (2740, 2750, 2710, 2738.40),
    DAYS[1]: (2738, 2752, 2680, 2686.70),
    DAYS[2]: (2670, 2690, 2646, 2679.60),
    DAYS[3]: (2687, 2688.70, 2644, 2655.70),
    DAYS[4]: (1337, 1353, 1322.10, 1334.35),
    DAYS[5]: (1328.10, 1343.20, 1320.30, 1340.00),
}
# JUMP: an illiquid stock that rises 30% on the last day with no corporate action.
JUMP = {d: (100 + i, 102 + i, 99 + i, 100 + i) for i, d in enumerate(DAYS[:-1])}
JUMP[DAYS[5]] = (130, 135, 125, 134.0)


def _prev(prices, day):
    earlier = [d for d in DAYS if d < day and d in prices]
    return prices[earlier[-1]][3] if earlier else prices[day][3]


class FakeArchive:
    settle_days = 3

    def __init__(self):
        self.calls = 0

    def bhavcopy(self, day, today):
        self.calls += 1
        if day not in DAYS:
            return None
        rows = [
            udiff_row(day, "RELIANCE", *RELIANCE[day], _prev(RELIANCE, day), 1_000_000),
            udiff_row(day, "JUMP", *JUMP[day], _prev(JUMP, day), 10),
        ]
        return udiff_zip(day, rows)

    def pr_bundle(self, day, today):
        if day not in DAYS:
            return None
        return pr_zip(
            day,
            ["EQ,RELIANCE,Reliance Industries Ltd,28/10/2024, , ,28/10/2024, , ,BONUS 1:1"],
        )

    def index_closes(self, day, today):
        return None

    def security_list(self, day, today):
        return None

    def delivery(self, day, today):
        return f"https://example.test/MTO_{day:%d%m%Y}.DAT", None

    def current_list(self, url, today):
        raise NotPublishedError(url)


class FakeYahoo:
    name = "yahoo"

    def history(self, symbol, start, end):
        assert symbol == "RELIANCE"
        bars = []
        for day, (o, h, lo, c) in RELIANCE.items():
            if start <= day <= end:
                if day == DAYS[2]:
                    c = c * 1.01  # one bad close in the second source
                bars.append(bar(symbol, day, o, h, lo, round(c, 2)))
        split = CorporateActionRecord(
            symbol,
            DAYS[4],
            CorporateActionType.SPLIT,
            Decimal(2),
            Decimal(1),
            raw_text="split 2:1",
        )
        return YahooHistory(symbol, bars, [split])


@pytest.fixture
def session(monkeypatch):
    monkeypatch.setenv("JERON_DATABASE_URL", TEST_DATABASE_URL or "")
    get_settings.cache_clear()
    get_engine.cache_clear()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    reset_database(config)
    with Session(get_engine()) as s:
        yield s
    get_engine().dispose()
    get_settings.cache_clear()
    get_engine.cache_clear()


def run_all(session):
    calendar = TradingCalendar.default()
    archive = FakeArchive()
    results = pipeline.ingest_range(session, archive, calendar, DAYS[0], DAYS[-1], TODAY)
    unknown = pipeline.crosscheck_range(session, FakeYahoo(), DAYS[0], DAYS[-1])
    reports = pipeline.quality_range(session, calendar, DAYS[0], DAYS[-1])
    return archive, results, unknown, reports


@requires_db
def test_ingest_crosscheck_and_quality(session):
    archive, results, unknown, reports = run_all(session)
    statuses = {r.day: r.status for r in results}
    assert statuses[HOLIDAY] == "not_published"
    assert [d for d, s in statuses.items() if s == "ok"] == DAYS
    assert unknown == []

    # Re-running skips days already stored.
    calls = archive.calls
    pipeline.ingest_range(session, archive, TradingCalendar.default(), DAYS[0], DAYS[-1], TODAY)
    assert archive.calls == calls

    assert store.liquid_symbols(session, DAYS[-1]) == ["RELIANCE"]
    by_day = {r.trade_date: r for r in reports}
    assert set(by_day) == set(DAYS)
    assert by_day[DAYS[2]].status == QualityStatus.FAIL  # 1 of 1 closes disagrees
    assert by_day[DAYS[4]].status == QualityStatus.PASS  # bonus explained, sources agree
    last = {c.name: c for c in by_day[DAYS[5]].checks}
    assert last["big_moves"].status == QualityStatus.WARN
    assert [i["symbol"] for i in last["big_moves"].items] == ["JUMP"]


class ScaledYahoo(FakeYahoo):
    """Yahoo's history scaled by 0.8 for a later corporate action its split list
    misses (as for a demerger); the bad close on DAYS[2] stays bad."""

    def history(self, symbol, start, end):
        history = super().history(symbol, start, end)
        scale = Decimal("0.8")
        bars = [
            bar(
                b.symbol,
                b.trade_date,
                *(round(p * scale, 2) for p in (b.open, b.high, b.low, b.close)),
            )
            for b in history.bars
        ]
        return YahooHistory(symbol, bars, history.actions)


@requires_db
def test_scaled_second_source_is_not_a_mismatch(session):
    calendar = TradingCalendar.default()
    pipeline.ingest_range(session, FakeArchive(), calendar, DAYS[0], DAYS[-1], TODAY)
    pipeline.crosscheck_range(session, ScaledYahoo(), DAYS[0], DAYS[-1])
    ratios = store.close_ratios(session, store.YAHOO, DAYS[3], ["RELIANCE"], 2)
    assert len(ratios["RELIANCE"].before) == 2 and len(ratios["RELIANCE"].after) == 2
    reports = pipeline.quality_range(session, calendar, DAYS[0], DAYS[-1])
    by_day = {r.trade_date: r for r in reports}
    for day in (DAYS[0], DAYS[1], DAYS[3], DAYS[4], DAYS[5]):
        check = {c.name: c for c in by_day[day].checks}["cross_check"]
        assert check.status == QualityStatus.PASS, (day, check.message)
        assert "1 closes differ only by the factor" in check.message
    assert by_day[DAYS[2]].status == QualityStatus.FAIL  # 1% off the 0.8 factor


class BadFilesArchive(FakeArchive):
    """DAYS[1] has an unreadable corporate actions file; DAYS[2] blows up."""

    def bhavcopy(self, day, today):
        if day == DAYS[2]:
            raise RuntimeError("boom")
        return super().bhavcopy(day, today)

    def pr_bundle(self, day, today):
        if day == DAYS[1]:
            return pr_zip(day, ["EQ,RELIANCE,Reliance, Ltd,soon, , ,28/10/2024, , ,X, Y"])
        return super().pr_bundle(day, today)


@requires_db
def test_one_bad_day_does_not_stop_the_backfill(session):
    calendar = TradingCalendar.default()
    results = pipeline.ingest_range(session, BadFilesArchive(), calendar, DAYS[0], DAYS[-1], TODAY)
    by_day = {r.day: r for r in results}
    assert by_day[DAYS[1]].status == "ok"  # prices kept
    assert by_day[DAYS[1]].rows == 2
    assert "extra fields" in (by_day[DAYS[1]].problem or "")
    assert by_day[DAYS[2]].status == "not_fetched"
    assert all(by_day[d].status == "ok" for d in DAYS[3:])
    pr = store.source_statuses(session, store.NSE_PR, DAYS[0], DAYS[-1])
    assert pr[DAYS[1]] == "unreadable"
    bars = store.source_statuses(session, store.NSE_BARS, DAYS[0], DAYS[-1])
    assert bars[DAYS[1]] == "ok"
    assert bars[DAYS[2]] == "not_fetched"

    # The next run re-reads both days.
    results = pipeline.ingest_range(session, FakeArchive(), calendar, DAYS[0], DAYS[-1], TODAY)
    assert {r.day: r.status for r in results} == {DAYS[1]: "ok", DAYS[2]: "ok"}
    assert store.source_statuses(session, store.NSE_PR, DAYS[1], DAYS[1]) == {DAYS[1]: "ok"}


@requires_db
def test_api(session):
    run_all(session)
    client = TestClient(app)

    status = client.get("/data/status").json()
    coverage = {c["source"]: c for c in status["coverage"]}
    assert coverage["nse_bhavcopy"]["days"] == len(DAYS)
    assert status["latest_quality"]["trade_date"] == "2024-10-29"
    assert status["latest_quality"]["status"] == "warn"
    assert status["scan_allowed"] is True

    assert len(client.get("/data/quality").json()) == len(DAYS)
    assert client.get("/data/quality/2024-10-24").json()["status"] == "fail"
    assert client.get("/data/quality/2024-10-23").status_code == 404
    assert client.get("/data/symbols", params={"q": "rel"}).json() == [
        {"symbol": "RELIANCE", "series": "EQ"}
    ]

    spot = client.get(
        "/data/spot-check", params={"symbol": "reliance", "date": "2024-10-25", "window": 1}
    ).json()
    rows = {r["trade_date"]: r for r in spot["rows"]}
    assert list(rows) == ["2024-10-24", "2024-10-25", "2024-10-28"]
    friday = rows["2024-10-25"]
    assert Decimal(friday["raw"]["close"]) == Decimal("2655.70")
    assert Decimal(friday["adjusted"]["close"]) == Decimal("1327.85")
    assert Decimal(friday["factor"]) == Decimal("0.5")
    assert Decimal(friday["second_source_close"]) == Decimal("2655.70")
    assert rows["2024-10-24"]["close_mismatch"] is True
    (bonus,) = [a for a in spot["adjustments"] if a["source"] == "nse"]
    assert bonus["applied"] is True
    assert bonus["price_confirms"] is True
    assert bonus["confirmed_by_second_source"] is True

    holiday = client.get("/data/spot-check", params={"symbol": "RELIANCE", "date": "2024-10-23"})
    assert "nearest trading day" in holiday.json()["notes"][0]
    assert (
        client.get("/data/spot-check", params={"symbol": "NOPE", "date": "2024-10-23"}).status_code
        == 404
    )

    sample = client.get("/data/spot-check/sample", params={"n": 4, "seed": 1}).json()
    assert len(sample) == 4
    assert any(p["reason"].startswith("ex-date") for p in sample)


@requires_db
def test_daily_update(session):
    report = pipeline.daily_update(
        session,
        FakeArchive(),
        FakeYahoo(),
        TradingCalendar.default(),
        DAYS[-1] + timedelta(days=1),
    )
    assert report is not None
    assert report.trade_date == DAYS[-1]


@requires_db
def test_daily_update_stops_at_the_session_asked_for(session):
    """A run before a session has closed is for the one before: nothing is loaded or
    reported after `end`, however late `today` is."""
    report = pipeline.daily_update(
        session,
        FakeArchive(),
        FakeYahoo(),
        TradingCalendar.default(),
        DAYS[-1] + timedelta(days=1),
        end=DAYS[-2],
    )
    assert report is not None
    assert report.trade_date == DAYS[-2]
    assert store.ok_dates(session, store.NSE_BARS)[-1] == DAYS[-2]
    reported = session.scalars(select(DataQualityReport.trade_date)).all()
    assert max(reported) == DAYS[-2]


class ListArchive(FakeArchive):
    """NSE's index, security and reference lists for the test days."""

    def delivery(self, day, today):
        url = f"https://example.test/MTO_{day:%d%m%Y}.DAT"
        if day not in DAYS:
            return url, None
        mon = day.strftime("%b").upper()
        return url, (
            f"Trade Date <{day:%d}-{mon}-{day:%Y}>,Settlement Type <N>\n"
            "Record Type,Sr No,Name of Security,Type,Quantity Traded,Deliverable,%\n"
            "20,1,RELIANCE,EQ,1000000,400000,40.00\n20,2,UNKNOWNCO,EQ,10,5,50.00\n"
        ).encode()

    def index_closes(self, day, today):
        if day not in DAYS:
            return None
        return (
            b"Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,"
            b"Closing Index Value\n"
            + f"Nifty 500,{day:%d-%m-%Y},100,101,99,{100 + DAYS.index(day)}\n".encode()
        )

    def security_list(self, day, today):
        if day == DAYS[1]:
            raise FetchError("403 Access Denied")
        return b'Symbol,Series,Security Name,Band,Remarks\nJUMP,EQ,JUMP LTD,5,"GSM STAGE - I"\n'

    def current_list(self, url, today):
        if url.endswith("ind_nifty500list.csv"):
            return (
                b"Company Name,Industry,Symbol,Series,ISIN Code\nReliance,Oil Gas,RELIANCE,EQ,X\n"
            )
        if url.endswith("EQUITY_L.csv"):
            return (
                b"SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE, MARKET LOT,"
                b" ISIN NUMBER, FACE VALUE\nRELIANCE,Reliance Industries,EQ,29-NOV-1995,10,1,X,10\n"
            )
        return b"Old Name,OLDREL,RELIANCE,01-JAN-2000\n"


@requires_db
def test_index_closes_security_lists_and_reference_lists(session):
    archive = ListArchive()
    pipeline.ingest_range(session, archive, TradingCalendar.default(), DAYS[0], DAYS[-1], TODAY)
    failed = pipeline.ingest_lists_range(session, archive, DAYS[0], DAYS[-1], TODAY)
    assert failed == {
        store.NSE_INDICES: [],
        store.NSE_SEC_LIST: [DAYS[1]],
        store.NSE_DELIVERY: [],
    }
    # Delivery for the stocks Jeron knows; a symbol it has no prices for is skipped.
    ids = store.existing_ids(session, ["RELIANCE"])
    delivered = store.delivery_between(session, list(ids.values()), None, None)
    assert delivered[ids["RELIANCE"]][DAYS[-1]] == 0.4
    assert len(store.symbol_delivery(session, "RELIANCE", 100)) == len(DAYS)
    assert store.existing_ids(session, ["UNKNOWNCO"]) == {}
    closes = store.index_closes(session, "Nifty 500", DAYS[0], DAYS[-1])
    assert closes[DAYS[-1]] == Decimal(105)
    assert store.gsm_symbols(session, DAYS[-1]) == (DAYS[-1], {"JUMP"})
    assert store.gsm_symbols(session, DAYS[-1] + timedelta(days=30)) is None

    assert pipeline.refresh_reference_lists(session, archive, DAYS[-1])
    assert store.index_members(session, "Nifty 500", DAYS[-1]) == {"RELIANCE"}
    assert store.index_members(session, "Nifty 500", DAYS[0]) == set()  # not known then
    assert store.symbol_lineage(session, ["RELIANCE"]) == {
        "RELIANCE": [("OLDREL", date(2000, 1, 1))]
    }

    # A stock that leaves the index keeps its membership history.
    store.refresh_index_membership(session, "Nifty 500", [], DAYS[-1] + timedelta(days=7))
    assert store.index_members(session, "Nifty 500", DAYS[-1]) == {"RELIANCE"}
    assert store.index_members(session, "Nifty 500", DAYS[-1] + timedelta(days=7)) == set()

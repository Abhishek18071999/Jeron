"""shareholding-v1 on a real Postgres: the backfill (once, in chunks, resuming), a
failed filing, the daily fetch with a revision as a new row, the command's exit codes,
the stock page's route and the autopilot's steps (docs/plans/shareholding-v1.md). NSE is
a fake serving fixtures cut from real filings."""

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import cli
from app.config import get_settings
from app.data.http import FetchError
from app.data.shareholding import IST, LIST_URL
from app.main import app
from app.models import ShareholdingFiling, WatchlistItem
from app.shareholding import job as shp
from tests.conftest import requires_db
from tests.test_alerts_db import empty_session as empty_session  # noqa: F401 - the fixture

pytestmark = requires_db

SHP = Path(__file__).parent / "fixtures" / "shp"
LISTS = {"GMRAIRPORT": "gmr", "TATAPOWER": "tatapower"}


class FakeNse:
    """NSE's list (by company or by broadcast date) and the filings' XBRL."""

    def __init__(self, fail: str | None = None, extra: list[dict] | None = None):
        self.rows = {
            sym: json.loads((SHP / f"{name}-list.json").read_text()) for sym, name in LISTS.items()
        }
        self.files: dict[str, Path] = {}
        for sym, name in LISTS.items():
            for row in self.rows[sym]:
                path = SHP / f"{name}-{row['date'].lower()}.xml"
                if path.exists():
                    self.files[row["xbrl"]] = path
        self.fail, self.extra, self.calls = fail, extra or [], []

    def get(self, url, params=None):
        self.calls.append(url)
        if url == LIST_URL:
            if "symbol" in params:
                return json.dumps(self.rows.get(params["symbol"], [])).encode()
            start = datetime.strptime(params["from_date"], "%d-%m-%Y").date()
            end = datetime.strptime(params["to_date"], "%d-%m-%Y").date()
            every = [r for rows in self.rows.values() for r in rows] + self.extra
            return json.dumps(
                [
                    r
                    for r in every
                    if start <= datetime.strptime(r["broadcastDate"][:11], "%d-%b-%Y").date() <= end
                ]
            ).encode()
        if url == self.fail:
            raise FetchError("HTTP 403 Access Denied")
        return self.files[url].read_bytes()


def _count(session, **where) -> int:
    stmt = select(func.count()).select_from(ShareholdingFiling)
    for key, value in where.items():
        stmt = stmt.where(getattr(ShareholdingFiling, key) == value)
    return session.scalar(stmt)


def test_backfill_stores_each_filing_once_in_chunks(empty_session, tmp_path):
    s = empty_session
    nse = FakeNse()
    first = shp.backfill(s, nse.get, ["GMRAIRPORT", "TATAPOWER"], tmp_path, limit=1)
    assert (first.companies, first.remaining, first.stored, first.with_problems) == (1, 1, 10, 0)
    assert shp.history_done(tmp_path) == {"GMRAIRPORT"}
    assert len(list(tmp_path.glob("GMRAIRPORT/*.xml.gz"))) == 9  # the raw files, compressed
    second = shp.backfill(s, nse.get, ["GMRAIRPORT", "TATAPOWER"], tmp_path)
    assert (second.companies, second.remaining, second.stored) == (1, 0, 2)
    calls = len(nse.calls)
    third = shp.backfill(s, nse.get, ["GMRAIRPORT", "TATAPOWER"], tmp_path)
    assert third.companies == 0 and len(nse.calls) == calls  # nothing asked again
    assert _count(s) == 12
    # Before the June 2018 quarter: the list's figures alone.
    old = s.scalar(
        select(ShareholdingFiling).where(ShareholdingFiling.quarter_end == date(2016, 3, 31))
    )
    assert old.format is None and old.promoter_pct is not None and old.encumbered_shares is None
    held = shp.filings(s, ["GMRAIRPORT"])["GMRAIRPORT"]
    assert [h.broadcast_at for h in held] == sorted(h.broadcast_at for h in held)
    assert shp.loaded(s)


def test_a_failed_filing_leaves_the_company_for_the_next_run(empty_session, tmp_path):
    s = empty_session
    broken = FakeNse()
    september = next(r["xbrl"] for r in broken.rows["GMRAIRPORT"] if r["date"] == "30-SEP-2026")
    broken.fail = september
    run = shp.backfill(s, broken.get, ["GMRAIRPORT"], tmp_path)
    assert run.companies == 0 and run.stored == 0 and "HTTP 403" in run.failed[0]
    assert _count(s) == 0 and shp.history_done(tmp_path) == set()
    # Next run: the files read before the failure come from the disk, the rest from NSE.
    fine = FakeNse()
    again = shp.backfill(s, fine.get, ["GMRAIRPORT"], tmp_path)
    assert again.companies == 1 and _count(s) == 10
    assert sum(1 for url in fine.calls if url != LIST_URL) == 1


def test_the_daily_fetch_adds_a_revision_as_a_new_row(empty_session, tmp_path):
    s = empty_session
    shp.backfill(s, FakeNse().get, ["GMRAIRPORT"], tmp_path)
    september = next(r for r in FakeNse().rows["GMRAIRPORT"] if r["date"] == "30-SEP-2026")
    revision = dict(september, broadcastDate="05-DEC-2026 10:00:00", revisedStatus="Revised")
    run = shp.fetch_recent(
        s, FakeNse(extra=[revision]).get, date(2026, 12, 10), tmp_path, ["GMRAIRPORT"]
    )
    assert run.stored == 1 and run.already >= 1
    rows = s.scalars(
        select(ShareholdingFiling)
        .where(ShareholdingFiling.quarter_end == date(2026, 9, 30))
        .order_by(ShareholdingFiling.broadcast_at)
    ).all()
    assert [r.revised for r in rows] == [False, True]  # the original stays as it was
    assert rows[1].broadcast_at == datetime(2026, 12, 5, 10, 0, tzinfo=IST)


def test_the_command_runs_in_chunks(empty_session, tmp_path, monkeypatch):
    s = empty_session
    s.add_all([WatchlistItem(ticker="GMRAIRPORT"), WatchlistItem(ticker="TATAPOWER")])
    s.commit()
    nse = FakeNse()
    monkeypatch.setattr(cli, "Fetcher", lambda **_: nse)
    monkeypatch.setenv("JERON_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    assert cli.main(["shareholding-fetch", "--backfill", "--limit", "1"]) == shp.BACKFILL_MORE
    assert cli.main(["shareholding-fetch", "--backfill", "--limit", "1"]) == 0
    assert cli.main(["shareholding-fetch"]) == 0  # the daily fetch: nothing new
    calls = len(nse.calls)
    assert cli.main(["shareholding-fetch", "--symbol", "gmrairport"]) == 0
    assert len(nse.calls) == calls + 1  # one company re-listed, nothing new to download
    nse.fail = next(iter(nse.files))
    for path in (tmp_path / "shp").glob("*/*.xml.gz"):
        path.unlink()
    (tmp_path / "shp" / "history-done.txt").unlink()
    s.execute(ShareholdingFiling.__table__.delete())
    s.commit()
    assert cli.main(["shareholding-fetch", "--backfill"]) == 1  # NSE refused a filing
    get_settings.cache_clear()


def test_the_stock_pages_route(empty_session, tmp_path):
    s = empty_session
    client = TestClient(app)
    empty = client.get("/stocks/GMRAIRPORT/shareholding").json()
    assert empty["loaded"] is False and empty["quarters"] == []
    shp.backfill(s, FakeNse().get, ["GMRAIRPORT"], tmp_path)
    body = client.get("/stocks/gmrairport/shareholding", params={"day": "2026-12-01"}).json()
    assert len(body["quarters"]) == 8 and body["quarters"][0]["quarter_end"] == "2026-09-30"
    newest = body["quarters"][0]
    assert (newest["pledged_of_promoter"], newest["pledged_of_total"]) == (16.47, 11.12)
    assert newest["pledge_basis"] == "pledged" and newest["promoter_pct"] == 67.48
    assert body["flags"] == [] and body["reject"] is None
    # Known in early November 2022: three quarters pledged or encumbered, and rising.
    then = client.get("/stocks/GMRAIRPORT/shareholding", params={"day": "2022-11-01"}).json()
    assert then["quarters"][0]["quarter_end"] == "2022-09-30"
    assert then["reject"] == "74.9% of the promoters' shares are pledged or encumbered: above 25%."
    assert then["pledge_change"] == pytest.approx(10.04, abs=0.01)
    # The day before September 2026's broadcast its numbers aren't there.
    before = client.get("/stocks/GMRAIRPORT/shareholding", params={"day": "2026-10-18"}).json()
    assert before["quarters"][0]["quarter_end"] == "2026-06-30"
    other = client.get("/stocks/NOPE/shareholding").json()
    assert other["loaded"] is True and other["quarters"] == []

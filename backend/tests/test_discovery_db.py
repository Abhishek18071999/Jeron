from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.fundamentals.job import import_results
from app.main import app
from app.models import Instrument, ScanResult, ScanRun
from app.scan.score import SCORE_VERSION
from tests.conftest import requires_db
from tests.test_alerts_db import empty_session as empty_session  # noqa: F401
from tests.test_fundamentals_db import FakeArchive, _refs, _setup


@requires_db
def test_scan_date_blocks_future_filings_and_blocked_runs(empty_session):
    s = empty_session
    client = TestClient(app)
    url = "/research/discovery"
    assert client.get(url).status_code == 409
    _setup(s, {"RELIANCE": "Reliance Industries Limited"})
    import_results(s, _refs(), FakeArchive())
    run = ScanRun(trade_date=date(2025, 1, 15), score_version=SCORE_VERSION, status="ok")
    s.add(run)
    s.flush()
    inst = s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE"))
    s.add(
        ScanResult(
            run_id=run.id, instrument_id=inst, symbol="RELIANCE", score=60, rank=1, close=1200
        )
    )
    s.commit()
    assert client.get(url).json()["rows"][0]["period"] != "2024-12-31"
    run.trade_date = date(2025, 1, 16)
    s.commit()
    assert client.get(url).json()["rows"][0]["period"] == "2024-12-31"
    run.status = "blocked"
    s.commit()
    assert client.get(url).status_code == 409

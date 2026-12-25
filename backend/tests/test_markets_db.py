"""US0 (decision 0021): a database belongs to one market, and an instance of the other
market refuses it: the API, the CLI and the migrations."""

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from alembic import command
from app import cli
from app.config import get_settings
from app.db import get_engine
from app.enums import Exchange
from app.main import app
from app.markets import Market
from app.markets.guard import MarketMismatchError, check_database, marked_market
from app.models import Instrument, MarketMarker
from tests.conftest import TEST_DATABASE_URL, requires_db, reset_database
from tests.test_migrations import BACKEND_DIR

pytestmark = requires_db


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setenv("JERON_DATABASE_URL", TEST_DATABASE_URL or "")
    monkeypatch.delenv("JERON_MARKET", raising=False)
    get_settings.cache_clear()
    get_engine.cache_clear()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    reset_database(cfg)
    yield cfg
    # Leave the test database unmarked: other tests (the migrations) run as India.
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM market_marker"))
    get_engine().dispose()
    get_settings.cache_clear()
    get_engine.cache_clear()


def _use(monkeypatch, market: str) -> None:
    monkeypatch.setenv("JERON_MARKET", market)
    get_settings.cache_clear()


def test_first_use_marks_the_database(config):
    with Session(get_engine()) as s:
        assert marked_market(s) is None
        assert check_database(s, Market.US) == Market.US
        assert s.scalars(select(MarketMarker.market)).all() == ["us"]
        # Checking again changes nothing.
        assert check_database(s, Market.US) == Market.US


def test_other_market_is_refused(config):
    with Session(get_engine()) as s:
        check_database(s, Market.IN)
        with pytest.raises(MarketMismatchError, match="belongs to the India market"):
            check_database(s, Market.US)
    with Session(get_engine()) as s:
        s.execute(text("TRUNCATE market_marker"))
        s.commit()
        check_database(s, Market.US)
        with pytest.raises(MarketMismatchError, match="belongs to the USA market"):
            check_database(s, Market.IN)


def test_unmarked_database_with_stocks_is_india_s(config):
    """Every database from before the US existed holds India's data: the US never
    claims one."""
    with Session(get_engine()) as s:
        s.add(Instrument(exchange=Exchange.NSE, symbol="TCS", name="Tata Consultancy"))
        s.commit()
        with pytest.raises(MarketMismatchError, match="already holds stocks"):
            check_database(s, Market.US)
        assert marked_market(s) is None
        assert check_database(s, Market.IN) == Market.IN


def test_api_refuses_to_start_on_the_other_market_s_database(config, monkeypatch):
    with Session(get_engine()) as s:
        check_database(s, Market.IN)
    _use(monkeypatch, "us")
    with pytest.raises(MarketMismatchError), TestClient(app):
        pass
    _use(monkeypatch, "in")
    with TestClient(app) as client:
        assert client.get("/instance").json()["market"] == "in"


def test_cli_refuses_the_other_market_s_database(config, monkeypatch, capsys):
    with Session(get_engine()) as s:
        check_database(s, Market.IN)
    _use(monkeypatch, "us")
    assert cli.main(["market"]) == 2
    assert "belongs to the India market" in capsys.readouterr().err
    _use(monkeypatch, "in")
    assert cli.main(["market"]) == 0
    assert "Market: India" in capsys.readouterr().out


def test_us_cli_marks_a_new_database_and_says_what_it_is(config, monkeypatch, capsys):
    _use(monkeypatch, "us")
    assert cli.main(["market"]) == 0
    out = capsys.readouterr().out
    assert "Market: USA" in out and "America/New_York" in out
    with Session(get_engine()) as s:
        assert marked_market(s) == Market.US


def test_migrations_refuse_the_other_market_s_database(config, monkeypatch):
    with Session(get_engine()) as s:
        check_database(s, Market.IN)
    _use(monkeypatch, "us")
    with pytest.raises(MarketMismatchError):
        command.upgrade(config, "head")
    _use(monkeypatch, "in")
    command.upgrade(config, "head")

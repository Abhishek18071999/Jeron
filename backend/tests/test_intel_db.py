"""company-intel-v1 on a real Postgres: the four routes on stored rows (deals, insider
trades, labelled announcements, board meetings, ex-dates, prices) and the daily
summary's "Your stocks" section (docs/plans/company-intel-v1.md)."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.alerts.format import digest_message
from app.alerts.job import build_digest
from app.config import get_settings
from app.data import store
from app.data.deals import BLOCK, BULK, BUY, SELL, Deal, InsiderTrade
from app.data.events import BoardMeeting
from app.data.news import Announcement
from app.data.nse_lists import NIFTY_500, IndexClose
from app.data.provider import Bar, CorporateActionRecord
from app.enums import CorporateActionType
from app.intel.service import your_stocks
from app.journal.service import add_fill, manual_entry
from app.main import app
from app.models import Announcement as AnnouncementRow
from app.models import Instrument, WatchlistItem
from app.models import NewsLabel as NewsLabelRow
from app.news.job import labeller_name
from app.news.labels import PROMPT_VERSION
from tests.conftest import requires_db
from tests.test_alerts_db import empty_session as empty_session  # noqa: F401 - the fixture

pytestmark = requires_db

DAY = date(2026, 12, 1)  # a Tuesday
SESSIONS = [date(2026, 11, d) for d in (25, 26, 27, 30)] + [DAY]
ALPHA = ["100", "100", "110", "110", "110"]
BETA = ["50", "50", "50", "50", "45"]
NIFTY = ["1000", "1000", "1010", "1010", "1010"]


def _bars(symbol: str, closes: list[str]) -> list[Bar]:
    return [
        Bar(symbol, d, Decimal(c), Decimal(c), Decimal(c), Decimal(c), 1000)
        for d, c in zip(SESSIONS, closes, strict=True)
    ]


def _insider(
    symbol: str, person: str, side: str, value: str, category: str, disclosed: date
) -> InsiderTrade:
    mode = "Market Purchase" if side == BUY else "Market Sale"
    return InsiderTrade(
        symbol, person, category, side, 1000, Decimal(value), disclosed, disclosed, disclosed, mode
    )


@pytest.fixture
def seeded(empty_session):
    s = empty_session
    store.save_bars(s, store.NSE_BARS, _bars("ALPHA", ALPHA) + _bars("BETA", BETA))
    s.execute(
        update(Instrument).where(Instrument.symbol == "ALPHA").values(name="Alpha Industries")
    )
    store.save_index_closes(
        s,
        [
            IndexClose(NIFTY_500, d, None, None, None, Decimal(c))
            for d, c in zip(SESSIONS, NIFTY, strict=True)
        ],
    )
    store.save_deals(
        s,
        [
            Deal(date(2026, 11, 30), "ALPHA", BLOCK, "BIG FUND", BUY, 100_000, Decimal("110")),
            Deal(date(2026, 11, 30), "ALPHA", BULK, "HFT LLP", BUY, 90_000, Decimal("110")),
            Deal(date(2026, 11, 30), "ALPHA", BULK, "HFT LLP", SELL, 90_000, Decimal("110.2")),
            Deal(date(2026, 11, 30), "BETA", BULK, "FOUNDER TRUST", SELL, 500_000, Decimal("50")),
            Deal(DAY, "BETA", BULK, "BIG FUND", BUY, 200_000, Decimal("45")),
        ],
        "test",
    )
    store.save_insider_trades(
        s,
        [
            _insider("ALPHA", "A. Promoter", BUY, "20000000", "Promoters", date(2026, 11, 28)),
            _insider("ALPHA", "A. Director", BUY, "5000000", "Director", date(2026, 11, 29)),
            _insider("BETA", "B. Promoter", SELL, "30000000", "Promoter Group", DAY),
        ],
        "test",
    )
    store.save_announcements(
        s,
        [
            Announcement(
                "ALPHA",
                date(2026, 11, 26),
                "Bagging/Receiving of orders/contracts",
                "Order of Rs 500 crore",
            ),
            Announcement("ALPHA", date(2026, 6, 1), "Capacity Addition", "New plant in Gujarat"),
            Announcement(
                "BETA", date(2026, 11, 30), "Action(s) taken or orders passed", "SEBI order"
            ),
        ],
        "test",
    )
    labeller = labeller_name(get_settings())
    ids = {(r.symbol, r.day): r.id for r in s.scalars(select(AnnouncementRow))}
    for (symbol, day), kind, sentiment, why in [
        (("ALPHA", date(2026, 11, 26)), "order_win", 2, "A large order"),
        (("BETA", date(2026, 11, 30)), "regulatory_action", -2, "A SEBI penalty"),
    ]:
        s.add(
            NewsLabelRow(
                announcement_id=ids[(symbol, day)],
                labeller=labeller,
                prompt_version=PROMPT_VERSION,
                event_type=kind,
                sentiment=sentiment,
                reason=why,
            )
        )
    store.save_board_meetings(
        s,
        [
            BoardMeeting("ALPHA", date(2026, 12, 3), "Financial Results/Dividend"),
            BoardMeeting("BETA", date(2026, 12, 20), "Fund Raising"),
        ],
        "test",
    )
    store.save_actions(
        s,
        store.NSE_ACTIONS,
        [
            CorporateActionRecord(
                "ALPHA",
                date(2026, 12, 4),
                CorporateActionType.DIVIDEND,
                amount=Decimal("5"),
                raw_text="DIVIDEND RS 5",
            )
        ],
    )
    s.add(WatchlistItem(ticker="BETA"))
    s.commit()
    entry = manual_entry(s, "ALPHA", reason="test")
    add_fill(s, entry, date(2026, 11, 25), "buy", 10, Decimal("100"))
    s.commit()
    return s


def test_big_money_across_the_market(seeded):
    m = TestClient(app).get("/deals/market", params={"day": DAY, "scope": "all"}).json()
    (alpha,) = m["buying"]
    assert (alpha["symbol"], alpha["name"], alpha["net_value"]) == (
        "ALPHA",
        "Alpha Industries",
        "11000000",
    )
    assert alpha["top_buyer"] == "BIG FUND" and alpha["block_deals"] == 1
    (beta,) = m["selling"]
    assert beta["net_value"] == "-16000000" and beta["top_seller"] == "FOUNDER TRUST"
    assert m["day_trader_deals"] == 2
    assert [d["client"] for d in m["biggest"]] == ["FOUNDER TRUST", "BIG FUND", "BIG FUND"]
    (insider,) = m["insider_buying"]
    assert insider["symbol"] == "ALPHA" and insider["cluster"] and insider["buyers"] == 2
    assert [p["symbol"] for p in m["promoter_selling"]] == ["BETA"]
    assert m["deals_coverage"]["days"] == 2 and m["insider_coverage"]["days"] == 3
    # Nifty 500 with no membership stored covers every stock; "mine" the held and watched.
    assert TestClient(app).get("/deals/market", params={"day": DAY}).json()["buying"] == m["buying"]
    mine = TestClient(app).get("/deals/market", params={"day": DAY, "scope": "mine"}).json()
    assert {r["symbol"] for r in mine["buying"] + mine["selling"]} == {"ALPHA", "BETA"}


def test_news_pulse_with_the_markets_verdict(seeded):
    p = TestClient(app).get("/news/pulse", params={"day": DAY, "scope": "all"}).json()
    assert p["labelled"] == 2 and p["companies"] == 2
    (good,) = p["positive"]
    assert good["symbol"] == "ALPHA" and good["score"] > 50
    # From 25 Nov's close to 27 Nov's: +10% against the Nifty 500's +1%.
    assert good["best"]["reason"] == "A large order" and good["best"][
        "verdict_pct"
    ] == pytest.approx(9.0)
    (bad,) = p["negative"]
    assert bad["worst"]["event_type"] == "regulatory_action"
    assert bad["worst"]["verdict_pct"] == pytest.approx(-10.0)
    only_orders = (
        TestClient(app)
        .get("/news/pulse", params={"day": DAY, "scope": "all", "event_type": "order_win"})
        .json()
    )
    assert [c["symbol"] for c in only_orders["positive"]] == ["ALPHA"] and only_orders[
        "negative"
    ] == []


def test_plans_and_calendar(seeded):
    plans = TestClient(app).get("/stocks/alpha/plans", params={"day": DAY}).json()
    assert [(g["group"], len(g["items"])) for g in plans["groups"]] == [
        ("growth", 1),
        ("orders", 1),
    ]
    assert plans["groups"][1]["items"][0]["sentiment"] == 2
    assert [(d["day"], d["what"]) for d in plans["ahead"]] == [
        ("2026-12-03", "Results, Dividend"),
        ("2026-12-04", "Ex-dividend ₹5 a share"),
    ]
    cal = TestClient(app).get("/calendar", params={"day": DAY, "scope": "all"}).json()
    assert [(d["symbol"], d["day"], d["mine"]) for d in cal["dates"]] == [
        ("ALPHA", "2026-12-03", "held"),
        ("ALPHA", "2026-12-04", "held"),
        ("BETA", "2026-12-20", "watched"),
    ]
    assert cal["counts"] == {"results": 1, "dividend": 2, "fund_raising": 1}
    week = TestClient(app).get("/calendar", params={"day": DAY, "days": 7, "scope": "mine"}).json()
    assert [d["symbol"] for d in week["dates"]] == ["ALPHA", "ALPHA"]


def test_your_stocks_in_the_daily_summary(seeded):
    lines = your_stocks(seeded, DAY)
    assert lines == [
        "• ALPHA (held): Results, Dividend on Thu 03 Dec",
        "• ALPHA (held): Ex-dividend ₹5 a share on Fri 04 Dec",
        "• BETA (watched): a promoter, B. Promoter, sold ₹3.0 cr on the market",
        "• BETA (watched): bulk deal: BIG FUND bought ₹90.0 lakh",
    ]
    text = digest_message(build_digest(seeded, DAY, ""))
    assert "Your stocks (information, not signals):\n• ALPHA (held): Results" in text

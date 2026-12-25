"""company-intel-v1, pure: who is buying across the market, the news pulse and the
market's verdict, company plans and dates ahead, and the daily summary's "Your stocks"
lines (docs/plans/company-intel-v1.md)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.data.deals import BLOCK, BULK, BUY, SELL, Deal, InsiderTrade
from app.data.events import BoardMeeting
from app.data.provider import CorporateActionRecord
from app.enums import CorporateActionType as A
from app.intel.money import market_money, stock_money
from app.intel.plans import (
    PLAN_SUBJECTS,
    PlanGroup,
    dates_ahead,
    meeting_tags,
    plan_group,
)
from app.intel.pulse import PulseItem, company_pulse, ranked, verdict
from app.intel.watch import MAX_LINES, YourStock, your_stock_lines
from app.news.labels import SUBJECT_RULES, EventType

D = date(2026, 12, 1)


def deal(
    symbol: str, client: str, side: str, qty: int, price: str, day: date = D, kind: str = BULK
) -> Deal:
    return Deal(day, symbol, kind, client, side, qty, Decimal(price))


def insider(
    symbol: str,
    person: str,
    side: str,
    value: str | None,
    category: str = "Promoters",
    mode: str = "Market Purchase",
    day: date = D,
) -> InsiderTrade:
    return InsiderTrade(
        symbol=symbol,
        person=person,
        category=category,
        side=side,
        quantity=1000,
        value=None if value is None else Decimal(value),
        traded_from=day,
        traded_to=day,
        disclosed=day,
        mode=mode,
    )


def test_same_day_traders_are_left_out_and_net_buying_ranks_stocks():
    found = [
        # A market maker buying and selling ABC the same day: left out.
        deal("ABC", "HFT LLP", BUY, 100_000, "100"),
        deal("ABC", "HFT LLP", SELL, 100_000, "100.5"),
        # A fund that kept its ABC shares.
        deal("ABC", "Big Fund", BUY, 50_000, "100", kind=BLOCK),
        # XYZ: a holder sold.
        deal("XYZ", "Founder Trust", SELL, 200_000, "50"),
        deal("XYZ", "Small Fund", BUY, 20_000, "50"),
        # Only same-day trading in QQQ: no row at all.
        deal("QQQ", "HFT LLP", BUY, 10, "10"),
        deal("QQQ", "HFT LLP", SELL, 10, "10"),
    ]
    rows = {s.symbol: s for s in stock_money(found)}
    assert set(rows) == {"ABC", "XYZ"}
    abc, xyz = rows["ABC"], rows["XYZ"]
    assert abc.net_value == Decimal("5000000") and abc.day_trader_deals == 2
    assert (abc.top_buyer, abc.block_deals, abc.deals) == ("Big Fund", 1, 1)
    assert xyz.net_value == Decimal("-9000000")
    assert (xyz.top_seller, xyz.top_seller_value) == ("Founder Trust", Decimal("10000000"))
    m = market_money(found, [])
    assert [s.symbol for s in m.buying] == ["ABC"] and [s.symbol for s in m.selling] == ["XYZ"]
    assert [d.client for d in m.biggest] == ["Founder Trust", "Big Fund", "Small Fund"]
    assert m.day_trader_deals == 4


def test_insider_cluster_buying_and_promoter_selling():
    trades = [
        insider("AAA", "R. Shah", BUY, "2000000"),
        insider("AAA", "Director One", BUY, "500000", category="Director"),
        insider("AAA", "R. Shah", BUY, "1000000"),  # the same person again: one buyer
        insider("AAA", "Employee", BUY, None, category="Employees", mode="ESOP"),
        insider("BBB", "Lone Buyer", BUY, "9000000"),
        insider("CCC", "P. Group", SELL, "30000000", category="Promoter Group", mode="Market Sale"),
        insider("CCC", "Gift Giver", SELL, "99999999", mode="Off Market"),  # counted only
    ]
    m = market_money([], trades)
    first, second = m.insider_buying
    # The cluster ranks first though BBB's single buyer bought more.
    assert (first.symbol, first.cluster, first.buyers) == ("AAA", True, 2)
    assert first.bought_value == Decimal("3500000") and first.other_modes == 1
    assert (second.symbol, second.cluster) == ("BBB", False)
    (ccc,) = m.promoter_selling
    assert ccc.promoter_sold == Decimal("30000000") and ccc.other_modes == 1


def item(
    symbol: str, sentiment: int, days_ago: int, kind: EventType = EventType.RESULTS
) -> PulseItem:
    return PulseItem(
        symbol, D - timedelta(days=days_ago), kind, sentiment, f"why {symbol}", None, "text"
    )


def test_company_pulse_ranks_good_and_bad_news():
    items = [
        item("GOOD", 2, 1),
        item("GOOD", 1, 10, EventType.ORDER_WIN),
        item("BAD", -2, 2, EventType.REGULATORY_ACTION),
        item("BAD", 1, 40, EventType.OTHER),  # faded away: the score is the bad news'
        item("MIX", 1, 3),
        item("MIX", -1, 3),
        item("LATER", 2, -1),  # after the day: not known yet
    ]
    rows = {p.symbol: p for p in company_pulse(items, D)}
    assert set(rows) == {"GOOD", "BAD", "MIX"}
    good, bad = rows["GOOD"], rows["BAD"]
    assert good.score > 70 and (good.good, good.bad) == (2, 0)
    assert good.best is not None and good.best.sentiment == 2 and good.worst is None
    assert (
        bad.score < 40
        and bad.worst is not None
        and bad.worst.event_type == EventType.REGULATORY_ACTION
    )
    assert rows["MIX"].score == 50.0
    positive, negative = ranked(rows.values())
    assert [p.symbol for p in positive] == ["GOOD"] and [p.symbol for p in negative] == ["BAD"]


def test_verdict_is_the_move_against_the_index_around_the_news():
    # Sessions on Tue 1 to Fri 4 December and Mon 7 December 2026.
    days = [date(2026, 12, d) for d in (1, 2, 3, 4, 7)]
    index = dict(zip(days, [Decimal(x) for x in ("100", "101", "102", "102", "103")], strict=True))
    closes = dict(zip(days, [Decimal(x) for x in ("50", "50", "55", "55", "55")], strict=True))
    # News on the 2nd: from the 1st's close to the 3rd's, +10% against the index's +2%.
    assert verdict(closes, index, date(2026, 12, 2)) == pytest.approx(8.0)
    # News on Saturday the 5th: from Friday's close to Monday's.
    assert verdict(closes, index, date(2026, 12, 5)) == pytest.approx(-0.98, abs=0.01)
    assert verdict(closes, index, date(2026, 12, 7)) is None  # no session after it yet
    # A split going ex inside the span: raw prices can't say.
    assert verdict(closes, index, date(2026, 12, 2), share_changes=[date(2026, 12, 3)]) is None


def test_plan_groups_follow_nse_subjects():
    assert plan_group("Capacity Addition") == PlanGroup.GROWTH
    assert plan_group("Bagging/Receiving of orders/contracts") == PlanGroup.ORDERS
    assert plan_group("Acquisition") == PlanGroup.DEALS
    assert plan_group("Qualified Institutional Placement") == PlanGroup.CAPITAL
    assert plan_group("Investor Presentation") == PlanGroup.OUTLOOK
    assert plan_group("Resignation") is None and plan_group("Copy of Newspaper Publication") is None
    assert plan_group(None, "Amalgamation or Merger  of XYZ with ABC") == PlanGroup.DEALS
    assert plan_group("", "Something else") is None
    # Every plan subject is one the news brain knows, so the two lists stay in step.
    assert set(PLAN_SUBJECTS) <= set(SUBJECT_RULES)


def test_meeting_tags_and_dates_ahead():
    assert meeting_tags("Financial Results/Dividend") == ("results", "dividend")
    assert meeting_tags("Fund Raising") == ("fund_raising",)
    assert meeting_tags("Buyback") == ("buyback",)
    assert meeting_tags("Bonus issue and Stock Split") == ("bonus", "split")
    assert meeting_tags("Voting results of postal ballot") == ("other",)
    start, end = date(2026, 12, 26), date(2027, 1, 25)
    meetings = [
        BoardMeeting("TCS", date(2027, 1, 9), "Financial Results"),
        BoardMeeting("TCS", date(2027, 1, 9), "Dividend"),  # the same meeting, second purpose
        BoardMeeting("ITC", date(2027, 2, 1), "Financial Results"),  # after the end
        BoardMeeting("OLD", date(2026, 12, 1), "Financial Results"),  # before the start
    ]
    actions = [
        CorporateActionRecord(
            "ITC",
            date(2027, 1, 6),
            A.DIVIDEND,
            amount=Decimal("6.50"),
            raw_text="DIVIDEND - RS 6.50",
        ),
        CorporateActionRecord(
            "ITC", date(2027, 1, 6), A.DIVIDEND, amount=Decimal("6.50"), raw_text="INTERIM DIV"
        ),
        CorporateActionRecord("ABC", date(2027, 1, 6), A.SPLIT, Decimal(10), Decimal(1)),
        CorporateActionRecord("XYZ", date(2027, 1, 20), A.BONUS, Decimal(3), Decimal(2)),
    ]
    ahead = dates_ahead(meetings, actions, start, end)
    assert [(d.day.isoformat(), d.symbol, d.what) for d in ahead] == [
        ("2027-01-06", "ABC", "Ex-split: each share becomes 10"),
        ("2027-01-06", "ITC", "Ex-dividend ₹6.5 a share"),
        ("2027-01-09", "TCS", "Results, Dividend"),
        ("2027-01-20", "XYZ", "Ex-bonus: 1 new for every 2"),
    ]
    assert ahead[2].tags == ("results", "dividend") and ahead[2].kind == "board meeting"


def test_your_stock_lines():
    mine = [YourStock("HELD", True), YourStock("WATCH", False)]
    lines = your_stock_lines(
        mine,
        insider=[
            insider("HELD", "R. Shah", SELL, "25000000", mode="Market Sale"),
            insider("HELD", "Gift Giver", SELL, "1", mode="Off Market"),  # not on the market
            insider("OTHER", "X", BUY, "1"),  # not mine
        ],
        deals=[
            deal("WATCH", "Big Fund", BUY, 100_000, "300", kind=BLOCK),
            deal("WATCH", "HFT LLP", BUY, 5, "1"),
            deal("WATCH", "HFT LLP", SELL, 5, "1"),
        ],
        news=[item("HELD", -2, 0, EventType.LITIGATION), item("HELD", 0, 0)],
        dates=dates_ahead(
            [BoardMeeting("WATCH", date(2026, 12, 4), "Financial Results")],
            [],
            D,
            date(2026, 12, 8),
        ),
    )
    assert lines == [
        "• HELD (held): a promoter, R. Shah, sold ₹2.5 cr on the market",
        "• HELD (held): very bad news (litigation): why HELD",
        "• WATCH (watched): block deal: Big Fund bought ₹3.0 cr",
        "• WATCH (watched): Results on Fri 04 Dec",
    ]
    many = your_stock_lines(
        [YourStock("HELD", True)], [], [], [item("HELD", 1, 0)] * (MAX_LINES + 3), []
    )
    assert len(many) == MAX_LINES + 1 and many[-1].startswith("• and 3 more")

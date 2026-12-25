"""US7, pure: Interactive Brokers' Flex Query trades (app/journal/ibkr.py) and the
Indian-resident tax view of US holdings (app/portfolio/us_tax.py)."""

from datetime import date
from decimal import Decimal

import pytest

from app.journal.ibkr import parse_flex
from app.portfolio.us_tax import UsLot, account_notes, lot_notes, lot_taxes

FLEX = (
    '"ClientAccountID","CurrencyPrimary","AssetClass","Symbol","TradeID","TradeDate",'
    '"Buy/Sell","Quantity","TradePrice","IBCommission","Taxes","Exchange","IBOrderID"\n'
    '"U123","USD","STK","AAPL","1001","20260602","BUY","10","200.5","-1","0","NASDAQ","9"\n'
    '"U123","USD","STK","AAPL","1002","20260710","SELL","-4","210","-1.02","0","NASDAQ","10"\n'
    '"U123","USD","STK","BRK B","1003","2026-06-03","BUY","2","480","-1","0","NYSE","11"\n'
    '"U123","USD","OPT","AAPL 260619C00200000","1004","20260602","BUY","1","5","-0.65","0",'
    '"CBOE","12"\n'
    '"U123","EUR","STK","SAP","1005","20260602","BUY","3","180","-3","0","IBIS","13"\n'
    '"U123","USD","STK","VOO","1006","20260602","BUY","0.5","500","-0.35","0","ARCA","14"\n'
)


def test_flex_query_stock_trades_in_dollars():
    book, charges = parse_flex(FLEX)
    assert [(t.symbol, t.side, t.shares, t.price) for t in book.trades] == [
        ("AAPL", "buy", 10, Decimal("200.5")),
        ("AAPL", "sell", 4, Decimal("210")),
        ("BRK.B", "buy", 2, Decimal("480")),
    ]
    assert book.trades[2].trade_date == date(2026, 6, 3)
    assert book.trades[0].key == "ibkr:1001"
    assert charges["ibkr:1002"] == Decimal("1.02")  # the broker's own commission
    assert book.skipped == {"OPT": 1, "STK in EUR": 1}
    assert len(book.problems) == 1 and "fractional" in book.problems[0]


def test_a_second_header_and_blank_lines_are_fine():
    book, _ = parse_flex("\n" + FLEX + "\n\n" + FLEX)
    assert len(book.trades) == 6  # the same three twice: the import keys dedupe them


def test_lot_taxes_and_the_24_month_mark():
    lots = [UsLot("AAPL", date(2024, 9, 1), 10, 100.0), UsLot("AAPL", date(2026, 1, 5), 5, 150.0)]
    taxes = lot_taxes(lots, {"AAPL": 200.0}, date(2026, 8, 1))
    first, second = taxes
    assert first.long_term_on == date(2026, 9, 2) and first.days_left == 32
    assert first.gain == 1000 and first.tax_now == pytest.approx(300) and first.tax_after == 125
    assert second.days_left > 60
    (note,) = lot_notes(taxes)
    assert note.startswith("AAPL: 10 shares bought 01 Sep 2024 become long-term on 02 Sep 2026")
    assert "$175 less" in note
    long_ago = lot_taxes([UsLot("KO", date(2020, 1, 2), 10, 50.0)], {"KO": 60.0}, date(2026, 8, 1))
    assert long_ago[0].days_left == 0 and long_ago[0].tax_now == pytest.approx(12.5)


def test_account_notes():
    buys = [(date(2026, 5, 1), 40_000.0), (date(2026, 3, 1), 99_000.0)]  # the second: last FY
    notes = account_notes(buys, 70_000.0, date(2026, 8, 1))
    assert "about $40,000 bought this financial year (FY2026-27)" in notes[0]
    assert "TCS" in notes[1] and "Schedule FA" in notes[2] and "calendar year 2026" in notes[2]
    assert "US estate tax" in notes[3]
    assert len(account_notes(buys, 10_000.0, date(2026, 8, 1))) == 3

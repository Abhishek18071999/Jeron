"""Interactive Brokers' Flex Query trade report, read for the US instance's journal
(US7, docs/plans/US7.md; decision 0021). Pure.

Interactive Brokers is the assumed US broker until Abhishek says otherwise. A Flex
Query (Reports > Flex Queries > Trade Confirmation or Activity, section "Trades", CSV)
has one header row and one row per execution. Columns are found by name, whatever
their order, so the query's other fields don't matter:

- required: Symbol, Quantity (negative for a sale), TradePrice, a date (TradeDate,
  "20260602" or "2026-06-02", or DateTime "20260602;143015"), and an id (TradeID, else
  TransactionID);
- used when present: Buy/Sell, IBCommission (negative, in the commission currency),
  Taxes, AssetClass (only STK is imported), CurrencyPrimary or Currency (only USD).

Each trade's key is "ibkr:<TradeID>", so importing the same file again adds nothing.
Commissions are the broker's own, not estimates. Fractional shares are reported, not
imported: the journal counts whole shares.
"""

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.journal.tradebook import BrokerTrade, Tradebook

BROKER = "ibkr"


@dataclass(frozen=True)
class IbkrTrade(BrokerTrade):
    @property
    def key(self) -> str:
        return f"{BROKER}:{self.trade_id}"


def _day(row: dict[str, str]) -> date:
    text = (row.get("TradeDate") or row.get("DateTime") or "").strip().split(";")[0].split(",")[0]
    for fmt in ("%Y%m%d", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unknown date {text!r}")


def _decimal(text: str | None) -> Decimal:
    try:
        return Decimal((text or "0").replace(",", "").strip() or "0")
    except InvalidOperation as exc:
        raise ValueError(f"not a number: {text!r}") from exc


def _is_header(cells: list[str]) -> bool:
    names = set(cells)
    return "Symbol" in names and "Quantity" in names and "TradePrice" in names


def parse_flex(text: str) -> tuple[Tradebook, dict[str, Decimal]]:
    """The file's stock trades in US dollars, and each trade's charges by key."""
    book = Tradebook()
    charges: dict[str, Decimal] = {}
    header: list[str] | None = None
    for cells in csv.reader(io.StringIO(text.lstrip("\ufeff"))):
        if not cells or all(not c.strip() for c in cells):
            continue
        if _is_header(cells):
            header = [c.strip() for c in cells]
            continue
        if header is None or len(cells) < len(header):
            continue
        row = dict(zip(header, (c.strip() for c in cells), strict=False))
        asset = row.get("AssetClass", "STK")
        currency = row.get("CurrencyPrimary") or row.get("Currency") or "USD"
        if asset != "STK" or currency != "USD":
            label = asset if asset != "STK" else f"STK in {currency}"
            book.skipped[label] = book.skipped.get(label, 0) + 1
            continue
        try:
            quantity = _decimal(row.get("Quantity"))
            price = _decimal(row.get("TradePrice"))
            day = _day(row)
        except ValueError as exc:
            book.problems.append(f"{row.get('Symbol', '?')}: {exc}")
            continue
        trade_id = row.get("TradeID") or row.get("TransactionID") or ""
        if not trade_id:
            book.problems.append(f"{row.get('Symbol', '?')} on {day}: no TradeID, not imported")
            continue
        if quantity != quantity.to_integral_value():
            book.problems.append(
                f"{row['Symbol']} on {day}: {quantity} shares is fractional; the journal "
                "counts whole shares, so this trade is not imported"
            )
            continue
        side_text = (row.get("Buy/Sell") or "").upper()
        side = "sell" if side_text.startswith("SELL") or quantity < 0 else "buy"
        trade = IbkrTrade(
            symbol=row["Symbol"].replace(" ", "."),
            isin=row.get("ISIN") or None,
            trade_date=day,
            exchange=row.get("Exchange") or "",
            side=side,
            shares=int(abs(quantity)),
            price=price,
            trade_id=trade_id,
            order_id=row.get("IBOrderID") or "",
            executed_at=None,
        )
        book.trades.append(trade)
        charges[trade.key] = abs(_decimal(row.get("IBCommission"))) + abs(
            _decimal(row.get("Taxes"))
        )
    return book, charges

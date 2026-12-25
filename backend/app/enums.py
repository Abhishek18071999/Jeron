"""Domain enums, kept free of database imports so pure data code can use them."""

from enum import StrEnum


class Exchange(StrEnum):
    NSE = "NSE"
    BSE = "BSE"
    # The US instance (decision 0021). A US stock keeps one instrument across a move
    # between exchanges; US = a ticker no longer listed, exchange not known.
    NYSE = "NYSE"
    NASDAQ = "NASDAQ"
    NYSE_AMERICAN = "NYSE American"
    NYSE_ARCA = "NYSE Arca"
    CBOE_BZX = "Cboe BZX"
    US = "US"


US_EXCHANGES = (
    Exchange.NYSE,
    Exchange.NASDAQ,
    Exchange.NYSE_AMERICAN,
    Exchange.NYSE_ARCA,
    Exchange.CBOE_BZX,
    Exchange.US,
)


class CorporateActionType(StrEnum):
    SPLIT = "split"
    BONUS = "bonus"
    RIGHTS = "rights"
    DIVIDEND = "dividend"
    OTHER = "other"


class QualityStatus(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"

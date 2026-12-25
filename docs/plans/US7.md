# US7: Real US positions, the broker import and the Indian tax view

Status: built on branch `claude/upbeat-ride-rvipjl`. US instance only (decision 0021).
Interactive Brokers is the assumed broker until Abhishek says otherwise.

## Scope (built)
- **`app/journal/ibkr.py`** (pure) reads an Interactive Brokers Flex Query trade report
  (CSV, "Trades" section):
  - columns are found by name: Symbol, Quantity, TradePrice, TradeDate or DateTime,
    TradeID or TransactionID, Buy/Sell, IBCommission, Taxes, AssetClass,
    CurrencyPrimary;
  - only USD stock (STK) trades are imported; the rest are counted as skipped;
  - fractional shares are reported, not imported (the journal counts whole shares);
  - commissions are the broker's own, not estimates;
  - each trade's key is `ibkr:<TradeID>`, so a re-import adds nothing;
  - share classes "BRK B" become "BRK.B".
- **`app/journal/importer.py`:** India's matching loop is now `import_trades`.
  `import_tradebook` (Zerodha) calls it exactly as before, and `import_ibkr` uses it
  with the broker's commissions and no ISIN lookup.
- **CLI `tradebook FILE`** in the US instance imports a Flex Query file.
- **`app/portfolio/us_tax.py`** (pure), per lot (first in, first out):
  - the date the lot turns long-term (the day after the 24-month mark);
  - tax if sold now (30% slab assumed) against after the mark (12.5%), in dollars;
  - a note within 60 days of the mark.
  - Account reminders:
    - LRS: US$250,000 a financial year, with this year's buys as a stand-in for
      remittances;
    - TCS above ₹10 lakh a year;
    - Schedule FA for the calendar year;
    - US estate tax above US$60,000 of US assets, with Ireland-domiciled funds named as
      the thing to ask an adviser about.
- **`app/portfolio/us_service.py`, `GET /us/portfolio`:** the US journal's open
  positions.
  - Fills are restated through the stored Yahoo splits (`journal.basis`) and valued at
    the newest US close.
  - A position whose last close is below its stop is flagged "sell at the next open",
    the engine's stop rule.
- **Web `/us/portfolio`:** positions with the plan, the lot-by-lot tax table and the
  notes. Added to the US navigation (four tabs on phones).
- **The 21:30 ET daily summary** (`alerts`, US) names any position that closed below its
  stop ("sell at the next open") and any lot within 60 days of its long-term date.

## Tests
- `tests/test_us_journal.py`:
  - Flex parsing: sides, dates, share classes, commissions, skipped options and euros,
    fractional shares, a repeated header;
  - lot taxes and the 24-month mark;
  - the account notes.
- `tests/test_us_pipeline_db.py::test_ibkr_import_and_the_us_portfolio_through_a_split`:
  - the import, and a re-import adds nothing;
  - 10 shares at $100 before a 2-for-1 split read as 20 at $50;
  - the stop flag.
- India's tradebook, importer and journal tests are unchanged and pass.

## Not built (yet)
- The full exit check for US positions: the engine's breakeven, T1, trailing and
  time-stop rules (`exits/rules.py`) need the position's strategy and tier. A trade
  imported from the broker has neither, so today's flag is the stop rule only.
- Rupee figures for tax. Indian tax is due on rupee gains at the RBI reference rate of
  each date; the view is in dollars, which misses the tax on a falling rupee.
- Other brokers' files (Vested, INDmoney, Alpaca): to add when Abhishek names his
  broker.

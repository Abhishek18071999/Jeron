"""Database schema.

Design rules (see docs/spec.md, section 2):
- Prices are stored raw, one row per source, so two sources can be cross-checked.
  Adjusted series are derived from raw prices plus corporate_actions, never stored
  in place of raw data.
- Everything that changes over time is point-in-time: index membership has start/end
  dates, instruments keep their delisting date, fundamentals (later) are keyed by
  announcement date.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID  # noqa: N811
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.enums import CorporateActionType, Exchange, QualityStatus

Price = Numeric(14, 4)


def pg_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """Store enum values ("split"), not member names ("SPLIT")."""
    return Enum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e])


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (UniqueConstraint("exchange", "symbol"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    exchange: Mapped[Exchange] = mapped_column(pg_enum(Exchange, "exchange"))
    symbol: Mapped[str] = mapped_column(String(32))
    # Latest series seen (EQ, BE, BZ). A stock keeps one instrument when it moves
    # between series; each bar records the series it traded in that day.
    series: Mapped[str] = mapped_column(String(4), default="EQ")
    isin: Mapped[str | None] = mapped_column(String(12), index=True)
    name: Mapped[str | None] = mapped_column(String(200))
    sector: Mapped[str | None] = mapped_column(String(100))
    industry: Mapped[str | None] = mapped_column(String(100))
    listing_date: Mapped[date | None] = mapped_column(Date)
    delisting_date: Mapped[date | None] = mapped_column(Date)


class DailyBar(Base):
    """One day of raw (unadjusted) OHLCV for one instrument from one source."""

    __tablename__ = "daily_bars"

    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    series: Mapped[str | None] = mapped_column(String(4))
    open: Mapped[Decimal] = mapped_column(Price)
    high: Mapped[Decimal] = mapped_column(Price)
    low: Mapped[Decimal] = mapped_column(Price)
    close: Mapped[Decimal] = mapped_column(Price)
    prev_close: Mapped[Decimal | None] = mapped_column(Price)
    volume: Mapped[int] = mapped_column(BigInteger)
    turnover: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


Index("ix_daily_bars_trade_date", DailyBar.trade_date)


class CorporateAction(Base):
    """A corporate action as one source reported it. The same action from NSE and
    from the cross-check source is stored twice, once per source."""

    __tablename__ = "corporate_actions"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id",
            "source",
            "ex_date",
            "action_type",
            "raw_text",
            name="uq_corporate_actions_identity",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), index=True)
    ex_date: Mapped[date] = mapped_column(Date, index=True)
    action_type: Mapped[CorporateActionType] = mapped_column(
        pg_enum(CorporateActionType, "corporate_action_type")
    )
    # For splits and bonuses: shares after / shares before (e.g. 1:1 bonus = 2/1).
    ratio_new: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    ratio_old: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # Cash amount per share for dividends.
    amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    source: Mapped[str] = mapped_column(String(32))
    raw_text: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IndexMembership(Base):
    """Point-in-time index constituents. end_date is null while still a member."""

    __tablename__ = "index_memberships"
    __table_args__ = (
        UniqueConstraint(
            "index_name", "instrument_id", "start_date", name="uq_index_memberships_period"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    index_name: Mapped[str] = mapped_column(String(64), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)


class DeliveryDay(Base):
    """NSE's delivery position for one stock and day: shares traded and of those,
    delivered (docs/plans/delivery-v1.md). Raw share counts, never adjusted; rows are
    added, never changed."""

    __tablename__ = "delivery"

    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    traded: Mapped[int] = mapped_column(BigInteger)
    deliverable: Mapped[int] = mapped_column(BigInteger)


Index("ix_delivery_trade_date", DeliveryDay.trade_date)


class SourceFile(Base):
    """What happened when a source's data for one day was fetched.

    status: "ok", "not_published" (the source has no file: a holiday),
    "not_fetched" (the download failed; retried on the next run) or "unreadable"
    (downloaded but the parser could not read it; re-read on the next run).
    """

    __tablename__ = "source_files"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    url: Mapped[str | None] = mapped_column(String(300))
    sha256: Mapped[str | None] = mapped_column(String(64))
    rows: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DataQualityReport(Base):
    """One report per trading day; re-running the checks replaces it."""

    __tablename__ = "data_quality_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True, unique=True)
    status: Mapped[QualityStatus] = mapped_column(pg_enum(QualityStatus, "quality_status"))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IndexBar(Base):
    """One day of an index (Nifty 500, Nifty 50, India VIX, ...) as NSE published it."""

    __tablename__ = "index_bars"

    index_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    open: Mapped[Decimal | None] = mapped_column(Price)
    high: Mapped[Decimal | None] = mapped_column(Price)
    low: Mapped[Decimal | None] = mapped_column(Price)
    close: Mapped[Decimal] = mapped_column(Price)


class SecurityStatus(Base):
    """A stock's price band and surveillance stage on one day, from NSE's security
    list. Kept per day (point in time); never overwritten by later days."""

    __tablename__ = "security_status"

    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    series: Mapped[str] = mapped_column(String(4))
    # Percent band (2, 5, 10, 20); null for "No Band" (stocks with F&O).
    price_band: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    remarks: Mapped[str | None] = mapped_column(String(200))
    gsm_stage: Mapped[str | None] = mapped_column(String(32))


class SurveillanceFlag(Base):
    """A period during which a stock was on a surveillance list (ASM). end_date is
    null while it still is."""

    __tablename__ = "surveillance_flags"

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), index=True)
    measure: Mapped[str] = mapped_column(String(16))
    stage: Mapped[str | None] = mapped_column(String(64))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(32))


class BoardMeeting(Base):
    """A board meeting NSE announced (results, dividend, fund raising...). Rows are
    added, never changed: `announced_at` is when NSE published it and `first_seen` when
    Jeron first stored it, so a backtest only knows a date from the day it was public."""

    __tablename__ = "board_meetings"
    __table_args__ = (UniqueConstraint("symbol", "meeting_date", "purpose"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    meeting_date: Mapped[date] = mapped_column(Date, index=True)
    purpose: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(String(2000), default="")
    is_results: Mapped[bool] = mapped_column(Boolean, default=False)
    announced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    source: Mapped[str] = mapped_column(String(32))


class Announcement(Base):
    """A company announcement from NSE's PR bundle (the `an` file), on the day NSE listed
    it. Rows are added, never changed."""

    __tablename__ = "announcements"
    __table_args__ = (UniqueConstraint("symbol", "day", "digest"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    subject: Mapped[str | None] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(String(2000))
    digest: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(32))


class ShareholdingFiling(Base):
    """A company's quarterly shareholding pattern as NSE broadcast it (shareholding-v1,
    docs/plans/shareholding-v1.md): promoter holding, pledged and encumbered promoter
    shares, foreign and domestic institutions, mutual funds, public and retail. Rows are
    added, never changed: a revision is a new row with its own broadcast time, and the
    figures are known from `broadcast_at`, not from the quarter end. Percentages are
    percent of all shares, worked out from the filing's share counts; before the June 2018
    quarter only the list's promoter and public percentages exist (`format` is None)."""

    __tablename__ = "shareholding_filings"
    __table_args__ = (
        UniqueConstraint("record_id", "broadcast_at", name="uq_shareholding_filings_identity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[str] = mapped_column(String(32))
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    isin: Mapped[str | None] = mapped_column(String(16))
    quarter_end: Mapped[date] = mapped_column(Date, index=True)
    broadcast_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    submitted_on: Mapped[date | None] = mapped_column(Date)
    revised: Mapped[bool] = mapped_column(Boolean, default=False)
    list_promoter_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    list_public_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    xbrl_url: Mapped[str | None] = mapped_column(String(300))
    format: Mapped[str | None] = mapped_column(String(8))  # "2018" / "2022"; None: list only
    total_shares: Mapped[int | None] = mapped_column(BigInteger)
    promoter_shares: Mapped[int | None] = mapped_column(BigInteger)
    pledged_shares: Mapped[int | None] = mapped_column(BigInteger)  # pledge only, in newer filings
    encumbered_shares: Mapped[int | None] = mapped_column(BigInteger)  # pledged or encumbered
    promoter_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    public_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    fii_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    dii_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    mf_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    retail_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    # What `data.shareholding.check` found; a filing with problems is never scored.
    problems: Mapped[list[str]] = mapped_column(JSONB, default=list)
    source: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BlockDeal(Base):
    """A bulk or block deal NSE published: who bought or sold how many shares, at what
    price, on which day. Rows are added, never changed."""

    __tablename__ = "deals"
    __table_args__ = (
        UniqueConstraint("day", "symbol", "kind", "client", "side", "quantity", "price"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # "bulk" / "block"
    client: Mapped[str] = mapped_column(String(200))
    side: Mapped[str] = mapped_column(String(4))  # "buy" / "sell"
    quantity: Mapped[int] = mapped_column(BigInteger)
    price: Mapped[Decimal] = mapped_column(Price)
    remarks: Mapped[str] = mapped_column(String(200), default="")
    source: Mapped[str] = mapped_column(String(32))


class InsiderTradeRow(Base):
    """An insider's (promoter, director, employee) buy or sell under SEBI's PIT rules,
    keyed by the day NSE published it. Rows are added, never changed."""

    __tablename__ = "insider_trades"
    __table_args__ = (
        UniqueConstraint(
            "symbol",
            "person",
            "disclosed",
            "side",
            "quantity",
            "traded_from",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    person: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64), default="")
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[int] = mapped_column(BigInteger)
    value: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    traded_from: Mapped[date | None] = mapped_column(Date)
    traded_to: Mapped[date | None] = mapped_column(Date)
    disclosed: Mapped[date] = mapped_column(Date, index=True)
    mode: Mapped[str] = mapped_column(String(64), default="")
    before_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    after_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    source: Mapped[str] = mapped_column(String(32))


class NewsLabel(Base):
    """A label for one announcement: its event type, sentiment (-2..+2) and why. Every
    announcement gets a free label from the subject rules (`labeller = "rules"`);
    material ones also get one from an LLM (`labeller` = the model id). Labels are
    added, never changed: a new prompt version adds new rows."""

    __tablename__ = "news_labels"
    __table_args__ = (UniqueConstraint("announcement_id", "labeller", "prompt_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    announcement_id: Mapped[int] = mapped_column(ForeignKey("announcements.id"), index=True)
    labeller: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(32))
    event_type: Mapped[str] = mapped_column(String(32))
    sentiment: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NewsBatch(Base):
    """A Message Batches request sent to label history; collected once it has ended."""

    __tablename__ = "news_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(100), unique=True)
    labeller: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(32))
    items: Mapped[int] = mapped_column(Integer)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SymbolChange(Base):
    """NSE symbol renames, used to join a company's history across its symbols."""

    __tablename__ = "symbol_changes"
    __table_args__ = (UniqueConstraint("old_symbol", "new_symbol", "change_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    old_symbol: Mapped[str] = mapped_column(String(32), index=True)
    new_symbol: Mapped[str] = mapped_column(String(32), index=True)
    change_date: Mapped[date] = mapped_column(Date)
    company_name: Mapped[str | None] = mapped_column(String(200))


class ScanRun(Base):
    """One run of the daily scan. A blocked run records why it did not run."""

    __tablename__ = "scan_runs"
    __table_args__ = (UniqueConstraint("trade_date", "score_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    score_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))  # "ok" or "blocked"
    universe_size: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ScanResult(Base):
    """One stock in a scan's universe with its technical score and the inputs."""

    __tablename__ = "scan_results"

    run_id: Mapped[int] = mapped_column(
        ForeignKey("scan_runs.id", ondelete="CASCADE"), primary_key=True
    )
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32))
    rank: Mapped[int] = mapped_column(Integer)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    close: Mapped[Decimal] = mapped_column(Price)
    in_nifty500: Mapped[bool] = mapped_column(Boolean, default=False)
    sector: Mapped[str | None] = mapped_column(String(100))
    components: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    indicators: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class BacktestRun(Base):
    """One walk-forward evaluation of one strategy. Runs are never overwritten, so
    every evaluation ever made stays on record."""

    __tablename__ = "backtest_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True)
    strategy_version: Mapped[str] = mapped_column(String(64))
    strategy_name: Mapped[str] = mapped_column(String(200))
    tier: Mapped[str] = mapped_column(String(16))
    data_start: Mapped[date] = mapped_column(Date)
    data_end: Mapped[date] = mapped_column(Date)
    oos_start: Mapped[date] = mapped_column(Date)
    holdout_start: Mapped[date] = mapped_column(Date)
    live_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    # Hash of the prices, universe and scores used; equal hashes mean equal inputs.
    fingerprint: Mapped[str] = mapped_column(String(32))
    duration_seconds: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Daily equity, drawdown and benchmark from the out-of-sample start.
    equity: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BacktestTrade(Base):
    """One out-of-sample or holdout trade of a backtest run. Prices are adjusted for
    splits and bonuses as of the run's last data date; shares are raw at entry."""

    __tablename__ = "backtest_trades"

    run_id: Mapped[int] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    segment: Mapped[str] = mapped_column(String(16))  # "oos" or "holdout"
    symbol: Mapped[str] = mapped_column(String(32))
    variant: Mapped[str] = mapped_column(String(200))
    signal_date: Mapped[date] = mapped_column(Date)
    entry_date: Mapped[date] = mapped_column(Date)
    exit_date: Mapped[date] = mapped_column(Date)
    entry_price: Mapped[Decimal] = mapped_column(Price)
    stop_price: Mapped[Decimal] = mapped_column(Price)
    target_price: Mapped[Decimal] = mapped_column(Price)
    exit_price: Mapped[Decimal] = mapped_column(Price)
    shares: Mapped[int] = mapped_column(Integer)
    exit_reason: Mapped[str] = mapped_column(String(100))
    gross_pnl: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    charges: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    dividends: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    net_pnl: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    r_multiple: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    regime: Mapped[str] = mapped_column(String(16))
    score: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    sessions: Mapped[int] = mapped_column(Integer)
    open_at_end: Mapped[bool] = mapped_column(Boolean, default=False)


class BacktestVariant(Base):
    """Every grid point tried for every walk-forward window, with its training
    numbers and whether it was chosen (spec: log every variant tried)."""

    __tablename__ = "backtest_variants"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), index=True
    )
    window: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(200))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    train_start: Mapped[date] = mapped_column(Date)
    train_end: Mapped[date] = mapped_column(Date)
    trades: Mapped[int] = mapped_column(Integer)
    expectancy_r: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    sharpe: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    chosen: Mapped[bool] = mapped_column(Boolean, default=False)


class PaperAccount(Base):
    """A strategy's paper-trading account (spec section 7, stage 2). It keeps the
    grid point and portfolio settings it opened with; new ones mean a new account."""

    __tablename__ = "paper_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True)
    strategy_version: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    params_label: Mapped[str] = mapped_column(String(200))
    # The backtest run the parameters and the signals' backtest record come from.
    backtest_run_id: Mapped[int] = mapped_column(ForeignKey("backtest_runs.id"))
    # False: the strategy failed section 6, so its signals are research only.
    live_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    start_date: Mapped[date] = mapped_column(Date)
    capital: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # "active" / "closed" / "retired" (failed the weekly revalidation; no new signals)
    status: Mapped[str] = mapped_column(String(16), default="active")
    retired_reason: Mapped[str | None] = mapped_column(String(300))
    retired_on: Mapped[date | None] = mapped_column(Date)
    last_date: Mapped[date | None] = mapped_column(Date)
    # The latest update's numbers (equity, cash, heat, open positions, notes).
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StrategyStatusChange(Base):
    """A strategy version's status (Research, Paper, Small capital, Approved, Retired),
    set by me or recorded by Jeron, with the reason and the evidence at the time
    (decision 0018). Append-only: the newest row wins, the old ones are the history.
    Jeron never promotes a strategy to real money; only I can, and only past the
    checks in `app.analytics.status.refusal`."""

    __tablename__ = "strategy_status_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_version: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(500))
    set_by: Mapped[str] = mapped_column(String(16))  # "owner" or "jeron"
    # Run, gates, evidence rating and paper/real gates when the change was made.
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SignalRecord(Base):
    """A signal as issued (spec section 4). Never changed once stored; a change would
    be a new version."""

    __tablename__ = "signals"
    __table_args__ = (UniqueConstraint("account_id", "signal_date", "ticker", "version"),)

    signal_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    ticker: Mapped[str] = mapped_column(String(32))
    signal_date: Mapped[date] = mapped_column(Date, index=True)
    research_only: Mapped[bool] = mapped_column(Boolean)
    # Recorded after the day it was for (the paper job was catching up).
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaperTrade(Base):
    """A paper trade, open or closed. Re-derived on every update by replaying the
    account. Prices are raw rupees per share on the day they refer to."""

    __tablename__ = "paper_trades"

    account_id: Mapped[int] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    signal_id: Mapped[UUID | None] = mapped_column(PgUUID(as_uuid=True))
    ticker: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))  # "open" / "closed"
    signal_date: Mapped[date] = mapped_column(Date)
    entry_date: Mapped[date] = mapped_column(Date)
    entry_price: Mapped[Decimal] = mapped_column(Price)
    initial_stop: Mapped[Decimal] = mapped_column(Price)
    target_t1: Mapped[Decimal] = mapped_column(Price)
    shares: Mapped[int] = mapped_column(Integer)
    # Open trades: today's stop, close and shares still held (raw, today's basis).
    current_stop: Mapped[Decimal | None] = mapped_column(Price)
    last_close: Mapped[Decimal | None] = mapped_column(Price)
    shares_held: Mapped[int] = mapped_column(Integer, default=0)
    exit_date: Mapped[date | None] = mapped_column(Date)
    exit_price: Mapped[Decimal | None] = mapped_column(Price)
    exit_reason: Mapped[str | None] = mapped_column(String(100))
    charges: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    dividends: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    # Closed: realised after costs. Open: realised part plus the rest marked at the
    # close, before the costs of selling it.
    net_pnl: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    r_multiple: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    sessions: Mapped[int] = mapped_column(Integer)
    exits: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # paper-review-v1: what was known at the signal close (score, regime, regime filter,
    # sector, ATR %, RSI, volume ratio) and the signal's reasons, for the review.
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")


class PaperEvent(Base):
    """The paper accounts' audit trail (paper-review-v1): each signal, entry, partial
    exit, close and skip, stored the first time a replay shows it and never changed.
    Paper trades are re-derived; these keep what Jeron saw and when."""

    __tablename__ = "paper_events"
    __table_args__ = (UniqueConstraint("account_id", "kind", "event_date", "ticker", "ref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True
    )
    # "signal" / "entry" / "partial_exit" / "exit" / "skip"
    kind: Mapped[str] = mapped_column(String(16))
    event_date: Mapped[date] = mapped_column(Date)
    ticker: Mapped[str] = mapped_column(String(32))
    # Tells apart two events of a kind on one day and stock (the signal date of a trade).
    ref: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StrategyProposal(Base):
    """A change to a strategy proposed from its paper trades (paper-review-v1). The
    proposal and its evidence are never changed; the checks fill their own columns.
    Adopting one means registering a new strategy version by hand."""

    __tablename__ = "strategy_proposals"
    __table_args__ = (UniqueConstraint("strategy_version", "dimension", "group_value"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_version: Mapped[str] = mapped_column(String(64), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"))
    # The filter: skip entries where `dimension` is `group_value` (app/paper/proposals.py).
    dimension: Mapped[str] = mapped_column(String(32))
    group_value: Mapped[str] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(String)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # "proposed" / "passed backtest" / "failed backtest" / "could not test"
    status: Mapped[str] = mapped_column(String(32), default="proposed")
    backtest: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The paper trades after created_at, split by the filter (reporting only).
    forward: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    forward_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaperDay(Base):
    """A paper account's state at one close. Re-derived on every update."""

    __tablename__ = "paper_days"

    account_id: Mapped[int] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    equity: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    drawdown_pct: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    heat_pct: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    open_positions: Mapped[int] = mapped_column(Integer)


class Alert(Base):
    """A message sent (or tried) to me: one per key, so a re-run never sends twice.
    Keys: "signal:<signal_id>", "digest:<date>", "test:<timestamp>",
    "watch:<watchlist id>:<above/below>:<price>", "late:<date>" (the day's data did not
    arrive)."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True)
    # "signal" / "digest" / "test" / "watch" / "late"
    kind: Mapped[str] = mapped_column(String(16))
    trade_date: Mapped[date | None] = mapped_column(Date, index=True)
    signal_id: Mapped[UUID | None] = mapped_column(PgUUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16))  # "sent" / "failed"
    # The channel that delivered it ("telegram" / "email"), or the last one tried.
    channel: Mapped[str | None] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(String)
    error: Mapped[str | None] = mapped_column(String)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BotUpdate(Base):
    """A Telegram button press or reply Jeron has handled (app/alerts/bot.py), stored
    once by Telegram's update id so a re-read never records a skip or a buy twice."""

    __tablename__ = "bot_updates"

    update_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    kind: Mapped[str] = mapped_column(String(16))  # "skip" / "buy" / "bought" / "ignored"...
    signal_id: Mapped[UUID | None] = mapped_column(PgUUID(as_uuid=True))
    outcome: Mapped[str] = mapped_column(String, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class JournalEntry(Base):
    """What I did with a signal (spec section 8), or a trade I took without one. Every
    signal without an entry counts as pending."""

    __tablename__ = "journal_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Null for a trade taken without a signal.
    signal_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("signals.signal_id"), unique=True
    )
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    strategy_key: Mapped[str | None] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(16))  # "taken" / "skipped" / "modified"
    reason: Mapped[str] = mapped_column(String, default="")
    # My stop, when it differs from the signal's (raw rupees); R is measured against it.
    stop: Mapped[Decimal | None] = mapped_column(Price)
    # The day `stop` was last changed, so a split after it restates it
    # (app/journal/basis.py). Null: set before this was kept; read as the first buy's day.
    stop_set_on: Mapped[date | None] = mapped_column(Date)
    followed_plan: Mapped[bool | None] = mapped_column(Boolean)
    notes: Mapped[str] = mapped_column(String, default="")
    # The trade plan this entry was made from (UI phase 1b), if any.
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("trade_plans.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class JournalFill(Base):
    """One buy or sell I made for a journal entry (raw rupees per share)."""

    __tablename__ = "journal_fills"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="CASCADE"), index=True
    )
    trade_date: Mapped[date] = mapped_column(Date)
    side: Mapped[str] = mapped_column(String(4))  # "buy" / "sell"
    shares: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Price)
    # Brokerage, taxes and fees for this fill, in rupees.
    charges: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal(0))
    # True when the charges are Jeron's estimate (tradebook imports), not the contract note.
    charges_estimated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    source: Mapped[str] = mapped_column(String(16), default="manual", server_default="manual")
    # "zerodha:<exchange>:<trade id>" for imported fills, so a re-import adds nothing.
    broker_trade_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TradePlan(Base):
    """A trade plan saved before buying (decision 0010): levels, the engine's size, the
    spec section 4 checks and the pre-buy checklist, as they were when saved. Never
    changed: a new plan for the same stock is a new row pointing at the one it replaces.
    Prices are raw rupees on the day it was made."""

    __tablename__ = "trade_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    signal_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("signals.signal_id"), index=True
    )
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("trade_plans.id"))
    tier: Mapped[str] = mapped_column(String(16))  # "swing" / "positional"
    entry: Mapped[Decimal] = mapped_column(Price)
    stop: Mapped[Decimal] = mapped_column(Price)
    target1: Mapped[Decimal] = mapped_column(Price)
    target2: Mapped[Decimal] = mapped_column(Price)
    shares: Mapped[int] = mapped_column(Integer)
    risk_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    position_value: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    reward_risk_t2: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    stop_distance_pct: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    mood: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String, default="")
    data_as_of: Mapped[date | None] = mapped_column(Date)
    # Every number behind the plan (capital, risk %, ATR, heat, sector) and the checks.
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # The checklist items ticked, by key.
    checklist: Mapped[list[str]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@event.listens_for(TradePlan, "before_update")
def _plans_are_immutable(*_: object) -> None:
    raise ValueError("Trade plans are never changed; save a new plan instead")


class WatchlistItem(Base):
    """A stock I am watching, with an optional alert price (raw rupees). The daily job
    alerts once per item and price when the day's high (above) or low (below) reaches it."""

    __tablename__ = "watchlist"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), unique=True)
    alert_price: Mapped[Decimal | None] = mapped_column(Price)
    alert_direction: Mapped[str | None] = mapped_column(String(8))  # "above" / "below"
    note: Mapped[str] = mapped_column(String, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SettingChange(Base):
    """A setting changed on the Settings page. Rows are only added: the latest per key
    wins over the `JERON_` env value, and the history says what was in force when."""

    __tablename__ = "setting_changes"
    __table_args__ = (Index("ix_setting_changes_key_id", "key", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64))
    # JSON text of the value; null puts the env value back.
    value: Mapped[str | None] = mapped_column(String(200))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LlmUsage(Base):
    """What the news labeller (and the explain narration, `explain:<model>`) used, one
    row per saved chunk, collected batch or narration, so the monthly cost cap can count
    the month's spend."""

    __tablename__ = "llm_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    labeller: Mapped[str] = mapped_column(String(64))  # the model id
    batch: Mapped[bool] = mapped_column(Boolean, default=False)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    # Estimated US$ at list prices; null for a model without a known price.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))


class Explanation(Base):
    """An LLM's wording of a stock's explain brief (decision 0016), stored once, also
    when its checks refused it. `facts` are what the model was given; `points` what it
    wrote, each citing fact ids (empty when rejected, with `problems` saying why)."""

    __tablename__ = "explanations"
    __table_args__ = (Index("ix_explanations_symbol_as_of", "symbol", "as_of"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32))
    as_of: Mapped[date | None] = mapped_column(Date)  # the newest session in the facts
    question: Mapped[str | None] = mapped_column(String(300))
    model: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))  # "ok" / "rejected" / "failed"
    facts: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    points: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    problems: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


Money = Numeric(20, 2)


class FinancialResult(Base):
    """One quarter's results from one NSE XBRL filing (rupees). Known from
    `disseminated_at`; a revised filing is another row (decision 0013)."""

    __tablename__ = "financial_results"
    __table_args__ = (
        Index("ix_financial_results_symbol_period", "symbol", "period_end", "consolidated"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32))
    company: Mapped[str] = mapped_column(String(200))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    consolidated: Mapped[bool] = mapped_column(Boolean)
    audited: Mapped[bool] = mapped_column(Boolean)
    standard: Mapped[str] = mapped_column(String(16))  # Ind-AS New, NBFC-IND, Non-Ind-AS
    disseminated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    xbrl_url: Mapped[str] = mapped_column(String(300), unique=True)
    revenue: Mapped[Decimal | None] = mapped_column(Money)
    other_income: Mapped[Decimal | None] = mapped_column(Money)
    total_income: Mapped[Decimal | None] = mapped_column(Money)
    finance_costs: Mapped[Decimal | None] = mapped_column(Money)
    depreciation: Mapped[Decimal | None] = mapped_column(Money)
    profit_before_tax: Mapped[Decimal | None] = mapped_column(Money)
    tax: Mapped[Decimal | None] = mapped_column(Money)
    net_profit: Mapped[Decimal | None] = mapped_column(Money)
    profit_to_owners: Mapped[Decimal | None] = mapped_column(Money)
    eps: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    paid_up_capital: Mapped[Decimal | None] = mapped_column(Money)
    face_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    gross_npa_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    audit_opinion: Mapped[str | None] = mapped_column(String(500))
    # Every numeric fact of the quarter as text, by XBRL element name.
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # fundamentals-v2: the balance sheet on the last day (half-yearly and annual filings)
    # and the year-to-date facts (the cash-flow statement), as text by element name.
    balance: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    ytd: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")


class MarketMarker(Base):
    """Which market this database belongs to (decision 0021): one row, written the first
    time an instance uses the database. An instance of the other market refuses to
    start against it (app/markets/guard.py)."""

    __tablename__ = "market_marker"

    market: Mapped[str] = mapped_column(String(8), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UsFiling(Base):
    """A US company's SEC filing (8-K, 10-Q, 10-K) from EDGAR (US6; the US instance only).
    Stored once per accession number, never changed. `accepted_at` is when EDGAR
    accepted it, which decides the session that first trades on it."""

    __tablename__ = "us_filings"

    accession: Mapped[str] = mapped_column(String(32), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    form: Mapped[str] = mapped_column(String(16))
    filed: Mapped[date] = mapped_column(Date, index=True)
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    items: Mapped[str] = mapped_column(String(100), default="")
    document: Mapped[str] = mapped_column(String(200), default="")


class UsFact(Base):
    """One XBRL figure a US company filed (US6), first-reported only: the earliest
    filing of each (symbol, name, start, end). Known from `filed` (point in time)."""

    __tablename__ = "us_facts"
    __table_args__ = (
        UniqueConstraint(
            "symbol",
            "name",
            "start",
            "end",
            name="uq_us_facts_identity",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(32))
    concept: Mapped[str] = mapped_column(String(100))
    start: Mapped[date | None] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    value: Mapped[Decimal] = mapped_column(Numeric(24, 2))
    filed: Mapped[date] = mapped_column(Date)
    form: Mapped[str] = mapped_column(String(16))
    accession: Mapped[str] = mapped_column(String(32))

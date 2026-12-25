"""US paper trading (US4, docs/plans/US4.md; decision 0021). The US instance only.

India's paper job, run on the US market: one paper account per US strategy version
(`strategies_us.US_STRATEGIES`), opened from its latest US backtest run and replayed by
the same engine each day (`app.paper.job.update_account`). New orders become signals,
stored once and never changed, in dollars, New York time, with no price-band wording.
On free data every US backtest run is not live-eligible, so every US signal is
research only: it is listed in the summary, never alerted as a live signal.

It runs only on a day the US scan ran (`tech-us-v1`), so the data checks apply.
"""

from collections.abc import Callable
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.strategies import may_resume
from app.backtest.costs_us import US_ENGINE_COSTS
from app.backtest.job import missing_inputs
from app.backtest.market import Market
from app.backtest.strategies_us import US_STRATEGIES
from app.backtest.us_job import load_us_market
from app.calendar.nyse import nyse_calendar
from app.config import Settings
from app.data.us.pipeline import ET
from app.models import BacktestRun, PaperAccount, ScanRun
from app.paper.job import (
    AccountOutcome,
    PaperOutcome,
    active_account,
    latest_backtest,
    open_account,
    retired_account,
    update_account,
)
from app.scan.us_job import LOOKBACK_SESSIONS, SCORE_VERSION, session_dates
from app.settings_store import effective_settings

Log = Callable[[str], None]
SIGNAL_OPTIONS: dict[str, Any] = {
    "currency_symbol": "$",
    "timezone": ET,
    "market_close": time(16, 0),
    "price_bands": False,
}


def _quiet(_: str) -> None:
    pass


def blocking_reasons(session: Session, day: date) -> list[str]:
    run = session.scalar(
        select(ScanRun).where(ScanRun.trade_date == day, ScanRun.score_version == SCORE_VERSION)
    )
    if run is None:
        return [f"No US scan for {day}; run the scan first."]
    if run.status != "ok":
        return [f"The US scan for {day} was blocked: {r}" for r in run.details.get("reasons", [])]
    return []


def run_us_paper(
    session: Session,
    day: date,
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
    market: Market | None = None,
    log: Log = _quiet,
) -> PaperOutcome:
    settings = settings or effective_settings(session)
    now = now or datetime.now(ET)
    reasons = blocking_reasons(session, day)
    if reasons:
        for reason in reasons:
            log(f"US paper trading blocked: {reason}")
        return PaperOutcome(day, "blocked", reasons)
    outcome = PaperOutcome(day, "ok")
    work: list[tuple[PaperAccount, Any, BacktestRun]] = []
    for strategy in US_STRATEGIES:
        if latest_backtest(session, strategy) is None and active_account(session, strategy) is None:
            # Not tested yet (or its EDGAR inputs aren't loaded): nothing to paper-trade.
            outcome.accounts.append(
                AccountOutcome(strategy.key, None, "no_backtest", notes=["No US backtest yet."])
            )
            continue
        account = active_account(session, strategy)
        if account is not None:
            work.append((account, strategy, session.get_one(BacktestRun, account.backtest_run_id)))
            continue
        retired = retired_account(session, strategy)
        if retired is not None and not may_resume(session, strategy.version):
            message = f"Retired on {retired.retired_on} ({retired.retired_reason})."
            outcome.accounts.append(
                AccountOutcome(strategy.key, retired.id, "retired", notes=[message])
            )
            continue
        run = latest_backtest(session, strategy)
        if run is None:
            message = "No US backtest run for this version yet; run `backtest` first."
            log(f"{strategy.key}: {message}")
            outcome.accounts.append(
                AccountOutcome(strategy.key, None, "no_backtest", notes=[message])
            )
            continue
        account = open_account(session, strategy, run, day, settings)
        log(f"{strategy.key}: opened US paper account {account.id} from {day}")
        work.append((account, strategy, run))
    session.commit()
    if not work:
        return outcome
    if market is None:
        first = min(a.start_date for a, _, _ in work)
        window = session_dates(session, first, LOOKBACK_SESSIONS)
        market = load_us_market(session, window[0] if window else first, day)
    calendar = nyse_calendar()
    for account, strategy, run in work:
        missing = missing_inputs(market, strategy)
        if missing:
            note = f"Not updated: {missing}."
            log(f"{strategy.key}: {note}")
            outcome.accounts.append(AccountOutcome(strategy.key, account.id, "ok", notes=[note]))
            continue
        result = update_account(
            session,
            account,
            market,
            day,
            calendar,
            run,
            now,
            strategy=strategy,
            costs=US_ENGINE_COSTS,
            signal_options=SIGNAL_OPTIONS,
        )
        outcome.accounts.append(result)
        stage = "paper" if account.live_eligible else "research only"
        log(
            f"{strategy.key} ({stage}): {result.new_signals} new signals, "
            f"{result.open_positions} open positions, equity ${result.equity:,.0f}"
        )
    return outcome

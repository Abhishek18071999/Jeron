"""The US instance's scheduler (docs/plans/US1.md; decision 0021), in New York time:

- `daily` at `JERON_US_SCHEDULE_DAILY` (18:30 ET) on NYSE trading days, for the
  session whose data is ready (`app.data.us.pipeline.session_for`);
- a retry at `JERON_US_SCHEDULE_DAILY_RETRY` (22:00 ET) only when that session has no
  report or its report failed;
- the daily summary (`alerts`) at `JERON_US_SCHEDULE_ALERTS` (21:30 ET: 08:00 IST in
  winter, 07:00 in summer), once per day;
- SEC EDGAR's filings and facts (`edgar`) on Saturdays at 10:00 ET, only once
  `JERON_US_SEC_USER_AGENT` is set (US6);
- the dead-man's switch (`watchdog`) at 23:30 ET on trading days: one alert when the
  session's data report is missing (US8);
- on start (`catch_up`): a `backfill` from 2010 when no US bar is stored, then `daily`
  when the newest ready session has no passing report, then the first `backtest` when
  none is stored (so paper trading can start by itself).

Every job is a CLI command, safe to re-run. India's scheduler (`app/scheduler.py`)
is untouched; `app.scheduler.main` hands over here when `JERON_MARKET=us`.
"""

import logging
import threading
from collections.abc import Callable
from datetime import date, datetime

from apscheduler.schedulers.base import BaseScheduler
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app import cli
from app.calendar.nyse import nyse_calendar
from app.config import get_settings
from app.data.us.pipeline import ET, SOURCE, session_for
from app.enums import QualityStatus

log = logging.getLogger("jeron.us_scheduler")
Runner = Callable[[list[str]], int]
BACKFILL_FROM = "2010-01-01"
DONE = (QualityStatus.PASS, QualityStatus.WARN)


def _now() -> datetime:
    return datetime.now(ET)


def _report_status(day: date) -> QualityStatus | None:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.db import get_engine
    from app.models import DataQualityReport

    with Session(get_engine()) as session:
        return session.scalar(
            select(DataQualityReport.status).where(DataQualityReport.trade_date == day)
        )


def _has_bars() -> bool:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.db import get_engine
    from app.models import DailyBar

    with Session(get_engine()) as session:
        return (
            session.scalar(select(DailyBar.trade_date).where(DailyBar.source == SOURCE).limit(1))
            is not None
        )


def daily_job(run: Runner = cli.main, now: Callable[[], datetime] = _now) -> int | None:
    at = now().astimezone(ET)
    calendar = nyse_calendar()
    if not calendar.is_trading_day(at.date()):
        log.info("%s is not an NYSE trading day: no daily run", at.date())
        return None
    return run(["daily", "--date", session_for(at, calendar).isoformat()])


def retry_job(
    run: Runner = cli.main,
    now: Callable[[], datetime] = _now,
    status: Callable[[date], QualityStatus | None] = _report_status,
) -> int | None:
    at = now().astimezone(ET)
    calendar = nyse_calendar()
    if not calendar.is_trading_day(at.date()):
        return None
    day = session_for(at, calendar)
    if status(day) in DONE:
        log.info("%s already has a report: no retry", day)
        return None
    return run(["daily", "--date", day.isoformat()])


def alerts_job(run: Runner = cli.main, now: Callable[[], datetime] = _now) -> int | None:
    """The US daily summary, on NYSE trading days (stored once per day)."""
    at = now().astimezone(ET)
    if not nyse_calendar().is_trading_day(at.date()):
        return None
    return run(["alerts"])


def watchdog_job(run: Runner = cli.main, now: Callable[[], datetime] = _now) -> int | None:
    """The US dead-man's switch at 23:30 ET on trading days (US8)."""
    if not nyse_calendar().is_trading_day(now().astimezone(ET).date()):
        return None
    return run(["watchdog"])


def _has_backtest() -> bool:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.db import get_engine
    from app.models import BacktestRun

    with Session(get_engine()) as session:
        return session.scalar(select(BacktestRun.id).limit(1)) is not None


def edgar_job(run: Runner = cli.main) -> int | None:
    """SEC EDGAR filings and facts, weekly, only once a contact is set (US6)."""
    if not get_settings().us_sec_user_agent.strip():
        return None
    return run(["edgar"])


def catch_up(
    run: Runner = cli.main,
    now: Callable[[], datetime] = _now,
    has_bars: Callable[[], bool] = _has_bars,
    status: Callable[[date], QualityStatus | None] = _report_status,
    has_backtest: Callable[[], bool] = _has_backtest,
) -> list[str]:
    ran = []
    if not has_bars():
        run(["backfill", "--start", BACKFILL_FROM])
        ran.append("backfill")
    day = session_for(now().astimezone(ET), nyse_calendar())
    if status(day) not in DONE:
        run(["daily", "--date", day.isoformat()])
        ran.append("daily")
    if not has_backtest():
        # A new install's first US backtests (US8), so paper trading can start.
        run(["backtest"])
        ran.append("backtest")
    return ran


def _hm(text: str) -> tuple[int, int]:
    hour, minute = text.split(":")
    return int(hour), int(minute)


def _safe(job: Callable[[], object], name: str) -> Callable[[], None]:
    def wrapped() -> None:
        try:
            log.info("%s finished: %s", name, job())
        except Exception:  # a failed run must not stop the scheduler
            log.exception("%s failed", name)

    return wrapped


def build(scheduler: BaseScheduler) -> BaseScheduler:
    settings = get_settings()
    for name, job, at in (
        ("us-daily", daily_job, settings.us_schedule_daily),
        ("us-daily-retry", retry_job, settings.us_schedule_daily_retry),
        ("us-alerts", alerts_job, settings.us_schedule_alerts),
        ("us-watchdog", watchdog_job, "23:30"),
    ):
        hour, minute = _hm(at)
        scheduler.add_job(
            _safe(job, name),
            CronTrigger(day_of_week="mon-fri", hour=hour, minute=minute, timezone=ET),
            id=name,
            name=name,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3 * 3600,
        )
    scheduler.add_job(
        _safe(edgar_job, "us-edgar"),
        CronTrigger(day_of_week="sat", hour=10, minute=0, timezone=ET),
        id="us-edgar",
        name="us-edgar",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=24 * 3600,
    )
    return scheduler


def main() -> None:
    scheduler = build(BlockingScheduler(timezone=ET))
    if get_settings().us_catch_up:
        threading.Thread(target=_safe(catch_up, "us catch-up"), daemon=True).start()
    for job in scheduler.get_jobs():
        log.info("Scheduled %s: %s", job.name, job.trigger)
    scheduler.start()

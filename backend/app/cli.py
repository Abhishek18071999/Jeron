"""Command-line jobs for market data. Run from backend/ (or inside the container):

python -m app.cli backfill --start 2016-01-01   # history, resumable
python -m app.cli crosscheck --start 2016-01-01 # second source for liquid stocks
python -m app.cli quality --start 2016-01-01    # data-quality reports
python -m app.cli lists --start 2016-01-01      # index closes, bands/GSM, Nifty 500 list
python -m app.cli scan                          # the daily scan for the newest day
python -m app.cli asm-import asm.csv            # load NSE's ASM list (saved from nseindia.com)
python -m app.cli events --start 2016-01-01     # board meetings (results dates), history
python -m app.cli events-import meetings.csv    # board meetings saved from nseindia.com
python -m app.cli deals                         # today's bulk and block deals
python -m app.cli deals-import deals.csv        # bulk/block deals or insider trades saved
                                                # from nseindia.com
python -m app.cli fundamentals-import CF-FR*.csv # quarterly results (CSV from nseindia.com)
python -m app.cli fundamentals-fetch            # quarterly results from March 2025 on
                                                # (NSE's Integrated Filing list)
python -m app.cli fundamentals-reparse          # balance sheets and cash flow from saved XBRL
                                                # (--download: fetch the files not saved)
python -m app.cli shareholding-fetch            # new shareholding filings (promoters, pledges,
                                                # institutions); --backfill: whole histories
python -m app.cli news-label --limit 100        # label news (JERON_NEWS_PROVIDER; needs a key)
python -m app.cli news-testset                  # write headlines for you to label by hand
python -m app.cli news-eval testset.csv         # the model's accuracy on your labels
python -m app.cli backtest                      # walk-forward test of every strategy
python -m app.cli backtest --strategy combined-book  # rs-pullback + results drift in one account
python -m app.cli research --out report.md      # the trading review's options on rs-pullback
python -m app.cli news-research --cutoff 2024-06-01  # does the news brain help?
python -m app.cli paper                         # signals and paper trades for the newest scan
python -m app.cli strategy-status               # every strategy's status, evidence, health
python -m app.cli strategy-status rs-pullback-v1 "small capital" --reason "..."
python -m app.cli alerts                        # send the newest day's signals and summary
python -m app.cli telegram --setup              # find your chat id after messaging the bot
python -m app.cli daily                         # update, scan, paper-trade, send alerts
python -m app.cli watchdog                      # alert if tonight's summary hasn't gone out
python -m app.cli stop-all --reason "..."       # kill switch: no new buys, says why
python -m app.cli resume                        # undo stop-all
python -m app.cli holidays --year 2025          # holidays as NSE's files show them
python -m app.cli auth-setup                    # password and TOTP for the web login
python -m app.cli api-token                     # the token the web app sends the API
"""

import argparse
import csv
import getpass
import io
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import auth
from app import halt as halt_mod
from app.alerts.channels import AlertError, TelegramChannel, channels_from
from app.alerts.job import NOT_SET_UP, AlertOutcome, _send, run_alerts, send_test
from app.alerts.late import data_late
from app.alerts.watchdog import check_tonight, ping_heartbeat
from app.analytics.strategies import set_status, strategy_views
from app.analytics.weekly import run_weekly
from app.backtest import news_research, research
from app.backtest.job import load_inputs, run_backtests
from app.backtest.market import build_market
from app.backtest.strategies import COMBINED, STRATEGIES
from app.backtest.walkforward import brains_summary
from app.config import get_settings
from app.data import pipeline, store
from app.data.deals import BLOCK, BULK, DealFormatError, read_file
from app.data.events import parse_board_meetings, parse_board_meetings_json
from app.data.fundamentals import (
    INTEGRATED_FROM,
    ResultsFormatError,
    integrated_quarter_ends,
    read_results_csv,
)
from app.data.http import Fetcher, FetchError, NotPublishedError
from app.data.nse import NseArchive
from app.data.shareholding import ShareholdingFormatError
from app.data.yahoo import YahooClient
from app.dates import day_time_label
from app.db import get_engine
from app.enums import QualityStatus
from app.exits.job import due_session, run_preopen
from app.fundamentals.job import (
    cached_fetch,
    fetch_integrated,
    import_results,
    newest_period_end,
    reparse_cached,
)
from app.journal.importer import import_tradebook
from app.markets import Market
from app.markets.guard import MarketMismatchError, check_database
from app.models import Alert, DailyBar, DataQualityReport, StrategyProposal
from app.news.deepseek import LabellerError
from app.news.job import (
    api_error_message,
    evaluate_test_set,
    export_test_set,
    make_labeller,
    missing_key,
    run_daily_news,
    run_news,
    spent,
)
from app.paper.job import run_paper
from app.paper.optimize import record_proposals, refresh_forward, validate, validate_waiting
from app.scan.job import ASM, run_scan
from app.scan.surveillance import read_asm_csv
from app.settings_store import effective_settings
from app.signals.build import IST, MARKET_CLOSE


def _log(message: str) -> None:
    print(message, flush=True)


def _today() -> date:
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def _archive() -> NseArchive:
    settings = get_settings()
    return NseArchive(Fetcher(min_interval=settings.nse_request_interval), Path(settings.data_dir))


def _yahoo() -> YahooClient:
    return YahooClient(Fetcher(min_interval=get_settings().yahoo_request_interval))


def _span(years: list[int]) -> str:
    return f"{years[0]}-{years[-1]}" if years else "no year"


def _date(value: str) -> date:
    return date.fromisoformat(value)


def _auth_setup() -> int:
    """Ask for a password, then print the two `.env` lines for the web login."""
    password = getpass.getpass("New password for Jeron: ")
    if len(password) < auth.MIN_PASSWORD:
        _log(f"Use at least {auth.MIN_PASSWORD} characters.")
        return 1
    if getpass.getpass("Same password again: ") != password:
        _log("The two passwords differ; nothing was made.")
        return 1
    secret = auth.new_totp_secret()
    _log(
        "\nAdd these three lines to .env (they replace any earlier ones), then run "
        "`docker compose up -d` so the web app reads them:\n\n"
        f"JERON_LOGIN_PASSWORD_HASH={auth.hash_password(password)}\n"
        f"JERON_LOGIN_TOTP_SECRET={secret}\n"
        f"JERON_API_TOKEN={auth.new_api_token()}\n\n"
        "In your authenticator app (Google Authenticator, Authy, 1Password...), add an "
        f"account by setup key: {secret} (time-based, 6 digits).\n"
        f"Or make a QR code of this link: {auth.otpauth_uri(secret)}\n"
        f"Check it: the app should now show {auth.totp(secret)} (it changes every 30 "
        "seconds).\nKeep the setup key somewhere safe: it is the only way to add the "
        "account to a new phone. Changing the password or key logs out every device."
    )
    return 0


def _shareholding_fetch(session: Session, args: argparse.Namespace, today: date) -> int:
    """shareholding-v1. Exit 0 when done, 1 when NSE refused or a filing failed, 3 when a
    backfill has companies left (the autopilot runs the next chunk)."""
    from app.shareholding import job as shp

    settings = get_settings()
    get = Fetcher(min_interval=settings.nse_request_interval).get
    cache = Path(settings.data_dir) / "shp"
    try:
        if args.symbol:
            symbol = args.symbol.strip().upper()
            run = shp.backfill(session, get, [symbol], cache, redo=True, log=_log)
        elif args.backfill:
            symbols = shp.universe(session, today)
            run = shp.backfill(session, get, symbols, cache, limit=args.limit, log=_log)
        else:
            run = shp.fetch_recent(session, get, today, cache, shp.universe(session, today), _log)
    except (FetchError, NotPublishedError, ShareholdingFormatError) as exc:
        _log(f"NSE's shareholding list could not be read: {exc}")
        return 1
    _log(
        f"{run.listed} filings listed: {run.stored} stored ({run.with_problems} with problems), "
        f"{run.already} already there, {len(run.failed)} failed."
        + (f" Companies done: {run.companies}; left: {run.remaining}." if args.backfill else "")
    )
    for problem in run.failed[:20]:
        _log(f"  {problem}")
    if run.failed:
        return 1
    return shp.BACKFILL_MORE if args.backfill and run.remaining else 0


def _api_token() -> int:
    """Print a new `.env` line for the token the web app sends the API."""
    _log(
        "Add this line to .env (it replaces any earlier one), then run "
        "`docker compose up -d` so the backend and the web app both read it:\n\n"
        f"JERON_API_TOKEN={auth.new_api_token()}"
    )
    return 0


def _notify(session: Session, key: str, text: str, subject: str, now: datetime) -> Alert | None:
    """One message by the alert channels; None when they aren't set up."""
    channels = channels_from(effective_settings(session))
    if not channels:
        return None
    return _send(session, channels, key, "halt", text, subject, AlertOutcome(None, "ok"), now)


US_DATA_COMMANDS = (
    "market",
    "lists",
    "backfill",
    "quality",
    "daily",
    "scan",
    "backtest",
    "paper",
    "alerts",
    "edgar",
    "tradebook",
    "watchdog",
)


def _us_command(args: argparse.Namespace, session: Session) -> int:
    """The US instance's jobs (decision 0021): `market`, US1's `lists`, `backfill`,
    `quality` and `daily`, US2's `scan`, US3's `backtest`, US4's `paper` and US5's
    `alerts` (the daily summary)."""
    from app.data.us import pipeline as us
    from app.paper.us_job import run_us_paper
    from app.scan.us_job import run_us_scan

    profile = get_settings().profile
    if args.command == "market":
        now = datetime.now(ZoneInfo(profile.timezone))
        _log(f"Market: {profile.name} (JERON_MARKET={profile.market.value})")
        _log(f"Database marked for: {profile.name}")
        _log(f"Exchanges: {', '.join(profile.exchanges)}; currency {profile.currency}")
        _log(
            f"Session: {profile.session_open:%H:%M}-{profile.session_close:%H:%M} "
            f"{profile.timezone}; now {now:%Y-%m-%d %H:%M}"
        )
        _log(profile.calendar().coverage_warning(now.date()) or "Holiday calendar: up to date")
        return 0
    calendar = profile.calendar()
    now = datetime.now(us.ET)
    today = now.date()
    get = Fetcher(min_interval=1.0, max_attempts=4).get
    if args.command == "lists":
        us.refresh_lists(session, get, today, _log)
        return 0
    if args.command == "backfill":
        us.backfill(session, get, args.start, args.end or today, today, _log)
        return 0
    if args.command == "daily":
        # Data and the quality report, then the scan (blocked on a FAILed day).
        day = args.date or us.session_for(now, calendar)
        status = us.daily(session, get, day, today, _log)
        agent = get_settings().us_sec_user_agent.strip()
        if agent:
            # The day's 8-K/10-Q/10-K list for the members (US6); facts weekly.
            from app.data.us.edgar_job import load_edgar, sec_fetcher

            load_edgar(
                session, sec_fetcher(agent).get, us.members_on(session, day), _log, facts=False
            )
        if run_us_scan(session, day, log=_log).status == "ok":
            run_us_paper(session, day, log=_log)
        if status != QualityStatus.FAIL:
            # The outside monitor's ping (US8): the US instance's own JERON_HEARTBEAT_URL.
            ping_heartbeat(get_settings().heartbeat_url, log=_log)
        return 1 if status == QualityStatus.FAIL else 0
    if args.command == "watchdog":
        # The US dead-man's switch (US8): one alert when the newest session whose data
        # should be ready has no quality report.
        day = us.session_for(now, calendar)
        if session.scalar(select(DataQualityReport.id).where(DataQualityReport.trade_date == day)):
            _log(f"US data for {day} is in: nothing to say.")
            return 0
        text = (
            f"Jeron USA: no data report for {day} yet. The daily run at 18:30 New York and "
            "its 22:00 retry did not finish: check that the US instance is running "
            "(docker compose --profile us ps) and its scheduler's log."
        )
        channels = channels_from(effective_settings(session))
        if not channels:
            _log(NOT_SET_UP)
            _log(text)
            return 1
        outcome = AlertOutcome(day, "ok")
        _send(
            session,
            channels,
            f"us-late:{day}",
            "late",
            text,
            f"Jeron USA: no data for {day}",
            outcome,
            now,
            day,
        )
        _log(text)
        return 1
    if args.command == "scan":
        day = args.date or us.session_for(now, calendar)
        return 0 if run_us_scan(session, day, log=_log).status == "ok" else 1
    if args.command == "paper":
        day = args.date or us.session_for(now, calendar)
        return 0 if run_us_paper(session, day, log=_log).status == "ok" else 1
    if args.command == "tradebook":
        # The US account's trades: an Interactive Brokers Flex Query CSV (US7).
        from app.journal.importer import import_ibkr

        result = import_ibkr(session, Path(args.file).read_text())
        _log(
            f"Imported {result.added} fills ({result.already} already there, "
            f"{result.new_entries} new entries, {result.to_signals} matched to signals)"
        )
        for label, count in result.skipped.items():
            _log(f"  skipped {count} rows: {label}")
        for problem in result.problems:
            _log(f"  ! {problem}")
        return 0 if not result.problems else 1
    if args.command == "edgar":
        # SEC EDGAR filings and facts for every S&P 500 member since 2011 (US6). Off
        # until Abhishek gives a contact for the SEC's User-Agent rule.
        from app.data.us.edgar_job import NOT_SET, load_edgar, sec_fetcher

        agent = get_settings().us_sec_user_agent.strip()
        if not agent:
            _log(NOT_SET)
            return 2
        symbols = set(us.member_spans(session))
        load_edgar(session, sec_fetcher(agent).get, symbols, _log, facts=not args.filings_only)
        return 0
    if args.command == "alerts":
        # The US daily summary (US5), once per day to the US instance's own channels.
        from app.alerts.us_format import summary_text
        from app.us_overview import overview, summary_day

        day = args.date or summary_day(session)
        if day is None:
            _log("No US data yet: nothing to summarise.")
            return 1
        from app.portfolio.us_service import us_portfolio

        view = overview(session)
        held = us_portfolio(session)  # my real US positions (US7)
        view["positions"], view["tax_soon"] = held["positions"], held["tax_soon"]
        text = summary_text(view)
        channels = channels_from(effective_settings(session))
        if not channels:
            _log(NOT_SET_UP)
            _log(text)
            return 0
        outcome = AlertOutcome(day, "ok")
        alert = _send(
            session,
            channels,
            f"us-digest:{day}",
            "digest",
            text,
            f"Jeron USA {day}",
            outcome,
            now,
            day,
        )
        _log(
            f"US summary for {day}: {alert.status}"
            + (" (already sent)" if outcome.already_sent else "")
        )
        return 0 if alert.status == "sent" else 1
    if args.command == "backtest":
        # The US strategies (strategies_us.US_STRATEGIES) on the US database (US3).
        from app.backtest.us_job import run_us_backtests

        if args.strategy:
            _log("The US instance tests every US strategy; --strategy is for India's.")
        runs = run_us_backtests(
            session,
            args.start or date(2010, 1, 1),
            args.end or today,
            get_settings().capital,
            log=_log,
        )
        return 0 if runs else 1
    # quality: every stored day in the range (default: the newest stored day).
    newest = session.scalar(
        select(func.max(DailyBar.trade_date)).where(DailyBar.source == us.SOURCE)
    )
    if newest is None:
        _log("No US bars stored yet: run `backfill` first.")
        return 1
    start, end = args.start or newest, args.end or newest
    days = session.scalars(
        select(DailyBar.trade_date)
        .where(DailyBar.source == us.SOURCE, DailyBar.trade_date.between(start, end))
        .distinct()
        .order_by(DailyBar.trade_date)
    ).all()
    failed = 0
    for d in days:
        status, details = us.build_quality(session, d)
        failed += status == QualityStatus.FAIL
        _log(f"{d}: {status.value.upper()} ({details['with_bar']}/{details['members']})")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("backfill", help="download and store NSE prices and corporate actions")
    p.add_argument("--start", type=_date, default=date(2016, 1, 1))
    p.add_argument("--end", type=_date)
    p.add_argument("--force", action="store_true", help="re-read days already stored")

    p = sub.add_parser("crosscheck", help="fetch the second source (Yahoo) for liquid stocks")
    p.add_argument("--start", type=_date, default=date(2016, 1, 1))
    p.add_argument("--end", type=_date)
    p.add_argument("--symbols", help="comma-separated NSE symbols (default: liquid stocks)")

    p = sub.add_parser("quality", help="build data-quality reports")
    p.add_argument("--start", type=_date)
    p.add_argument("--end", type=_date)

    p = sub.add_parser(
        "lists", help="download index closes, security lists and the reference lists"
    )
    p.add_argument("--start", type=_date, default=date(2016, 1, 1))
    p.add_argument("--end", type=_date)
    p.add_argument("--force", action="store_true", help="re-read days already stored")

    p = sub.add_parser("scan", help="run the daily scan (default: newest trading day)")
    p.add_argument("--date", type=_date)

    p = sub.add_parser("asm-import", help="load the ASM list from a CSV saved from NSE's site")
    p.add_argument("file", type=Path)
    p.add_argument("--date", type=_date, help="date the list applies from (default: today)")

    p = sub.add_parser("backtest", help="walk-forward backtest of the strategies, saved as runs")
    p.add_argument(
        "--strategy",
        choices=sorted([*STRATEGIES, *COMBINED]),
        action="append",
        help="strategy to test (repeatable; default: all; combined-book only when named)",
    )
    p.add_argument("--start", type=_date, help="first price date to use (default: all)")
    p.add_argument("--end", type=_date, help="last price date to use (default: newest)")

    p = sub.add_parser(
        "news-research",
        help="each strategy with and without the news filter and results blackout (research "
        "only, not saved as runs); docs/plans/news-brain-v1.md",
    )
    p.add_argument(
        "--strategy",
        choices=sorted(STRATEGIES),
        action="append",
        help="default: " + ", ".join(news_research.DEFAULT_KEYS),
    )
    p.add_argument(
        "--cutoff",
        type=_date,
        help="the news model's training cut-off: trades are also split before and after it",
    )
    p.add_argument("--out", type=Path, help="write the Markdown report here")
    p.add_argument("--end", type=_date, help="last price date to use (default: newest)")

    p = sub.add_parser(
        "research",
        help="the trading review's options (research only, not saved as runs) against "
        "rs-pullback-v1; docs/plans/review-v1.md",
    )
    p.add_argument("--option", choices=sorted(research.BY_KEY), action="append")
    p.add_argument("--out", type=Path, help="write the Markdown table here")
    p.add_argument("--end", type=_date, help="last price date to use (default: newest)")
    p.add_argument(
        "--trials", action="store_true", help="also the deflated Sharpe with correlated trials"
    )

    p = sub.add_parser(
        "paper", help="paper-trade every strategy to the newest scanned day; record signals"
    )
    p.add_argument("--date", type=_date, help="day to update to (default: newest scan)")
    p.add_argument(
        "--strategy",
        choices=sorted(STRATEGIES),
        action="append",
        help="strategy to update (repeatable; default: all)",
    )
    p.add_argument(
        "--restart",
        action="store_true",
        help="close the active accounts and open new ones from this day",
    )

    p = sub.add_parser(
        "strategy-status",
        help="show every strategy's status, or set one (research, paper, small capital, "
        "approved, retired) with a reason",
    )
    p.add_argument("version", nargs="?", help="strategy version, e.g. rs-pullback-v1")
    p.add_argument("status", nargs="?", help="the new status")
    p.add_argument("--reason", default="", help="why: kept with the status")
    sub.add_parser(
        "paper-review",
        help="record strategy proposals from the paper trades and refresh their forward checks",
    )
    p = sub.add_parser(
        "proposal-validate",
        help="backtest proposals on the history before their paper account (default: all waiting)",
    )
    p.add_argument("id", type=int, nargs="?", help="one proposal to (re)test")
    p.add_argument("--limit", type=int, help="test at most this many waiting proposals")

    p = sub.add_parser("alerts", help="send due signal alerts and the daily summary")
    p.add_argument("--date", type=_date, help="day to send for (default: newest scan)")

    p = sub.add_parser(
        "preopen", help="pre-open check of open journal positions (08:30 IST), sent as an alert"
    )
    p.add_argument("--date", type=_date, help="session to check for (default: the next one)")
    p.add_argument("--no-send", action="store_true", help="print the message only")

    p = sub.add_parser(
        "weekly",
        help="weekly summary and revalidation (retires failing strategies), sent as an alert",
    )
    p.add_argument("--date", type=_date, help="last day of the week (default: today)")
    p.add_argument("--no-send", action="store_true", help="print the message only")

    p = sub.add_parser("tradebook", help="import a Zerodha tradebook CSV into the journal")
    p.add_argument("file", type=Path)

    p = sub.add_parser("telegram", help="set up or test Telegram alerts")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--setup", action="store_true", help="list chats that messaged the bot (your chat id)"
    )
    group.add_argument("--test", action="store_true", help="send a test message")

    p = sub.add_parser(
        "daily",
        help="update everything since the last run, scan, paper-trade, send alerts "
        "(run after 7 pm IST)",
    )
    p.add_argument(
        "--date",
        type=_date,
        help="the session to bring everything up to (default: the newest session whose "
        "market has closed, so a run before 15:30 IST never scans a day not yet traded)",
    )

    p = sub.add_parser(
        "stop-all",
        help="kill switch: no signal alerts, new signals research only, no trade plans "
        "(exits still checked); docs/runbook.md",
    )
    p.add_argument("--reason", required=True, help="why, in a few words (shown everywhere)")
    sub.add_parser("resume", help="turn the kill switch off")

    p = sub.add_parser(
        "watchdog", help="alert once if the latest session's daily summary hasn't gone out"
    )
    p.add_argument("--running", action="store_true", help="a daily run is still going")

    p = sub.add_parser(
        "events", help="board meetings and announcements from NSE's daily files, for history"
    )
    p.add_argument("--start", type=_date, required=True)
    p.add_argument("--end", type=_date)

    p = sub.add_parser(
        "events-import", help="load board meetings from a CSV saved from NSE's website"
    )
    p.add_argument("file", type=Path)

    sub.add_parser("deals", help="the latest day's bulk and block deals from NSE's archive")
    p = sub.add_parser(
        "deals-import",
        help="load bulk or block deals, or insider trades, from a file saved from NSE's website",
    )
    p.add_argument("file", type=Path)
    p.add_argument("--kind", choices=(BULK, BLOCK), help="bulk or block (default: from the name)")

    p = sub.add_parser(
        "fundamentals-import",
        help="load quarterly results from Financial Results CSVs saved from NSE's website",
    )
    p.add_argument("files", type=Path, nargs="+")
    p.add_argument(
        "--all", action="store_true", help="every listed company, not only liquid stocks"
    )

    p = sub.add_parser(
        "fundamentals-fetch",
        help="quarterly results from March 2025 on, from NSE's Integrated Filing list",
    )
    p.add_argument(
        "--start",
        type=_date,
        help="first quarter end to list (default: the newest stored quarter, so late "
        "filers and revisions are picked up; never before 2025-03-31)",
    )
    p.add_argument(
        "--all", action="store_true", help="every listed company, not only liquid stocks"
    )

    p = sub.add_parser(
        "shareholding-fetch",
        help="quarterly shareholding patterns from NSE: promoter holding, pledges, institutions",
    )
    p.add_argument("--symbol", help="one company's whole history")
    p.add_argument(
        "--backfill",
        action="store_true",
        help="whole histories for the universe (liquid stocks, Nifty 500, your stocks), "
        "resuming where it stopped",
    )
    p.add_argument("--limit", type=int, help="with --backfill: at most this many companies")

    p = sub.add_parser(
        "fundamentals-reparse",
        help="fill stored results' balance sheets and cash flow from the saved XBRL files",
    )
    p.add_argument(
        "--download",
        action="store_true",
        help="download filings not saved locally (about one a second)",
    )

    p = sub.add_parser(
        "news-label",
        help="label announcements: event type by subject (free), then an LLM (needs a key)",
    )
    p.add_argument("--start", type=_date, help="first announcement day (default: all)")
    p.add_argument("--end", type=_date)
    p.add_argument("--limit", type=int, help="label at most this many (newest first)")
    group = p.add_mutually_exclusive_group()
    group.add_argument(
        "--batch", action="store_true", help="send as a batch: half price, back within a day"
    )
    group.add_argument("--collect", action="store_true", help="only collect finished batches")

    p = sub.add_parser("news-testset", help="write ~100 announcements for you to label by hand")
    p.add_argument("--out", type=Path, default=Path("news-testset.csv"))
    p.add_argument("--size", type=int, default=100)

    p = sub.add_parser("news-eval", help="compare Claude's labels with your hand labels")
    p.add_argument("file", type=Path)
    p.add_argument("--model", help="model to test (default: the one in .env)")

    p = sub.add_parser(
        "holidays", help="print weekday holidays and weekend sessions seen in NSE files"
    )
    p.add_argument("--year", type=int, required=True)

    sub.add_parser("auth-setup", help="make the web login's password hash and TOTP secret")
    sub.add_parser("api-token", help="make the token the web app sends the API")
    sub.add_parser("market", help="which market this instance serves, and its database's mark")
    p = sub.add_parser("edgar", help="US instance: SEC EDGAR filings and XBRL facts (US6)")
    p.add_argument("--filings-only", action="store_true", help="8-K/10-Q/10-K list only")

    args = parser.parse_args(argv)
    profile = get_settings().profile
    if not profile.allows(args.command):
        # A market whose jobs are not built yet runs no other market's jobs against its
        # database (decision 0021).
        print(
            f"`{args.command}` is not built for the {profile.name} market yet "
            f"(JERON_MARKET={profile.market.value}; docs/plans/US0.md). This instance can "
            f"run: {', '.join(sorted(profile.commands))}.",
            file=sys.stderr,
        )
        return 2
    if args.command == "auth-setup":
        return _auth_setup()
    if args.command == "api-token":
        return _api_token()
    calendar = profile.calendar()
    today = _today()

    with Session(get_engine()) as session:
        # Never run against another market's database (decision 0021).
        try:
            check_database(session, profile.market)
        except MarketMismatchError as e:
            print(str(e), file=sys.stderr)
            return 2

        if profile.market != Market.IN and args.command in US_DATA_COMMANDS:
            # The US instance's data commands (docs/plans/US1.md); never NSE's. The kill
            # switch (`stop-all`, `resume`) is the same in both markets.
            return _us_command(args, session)

        if args.command == "market":
            now = datetime.now(ZoneInfo(profile.timezone))
            _log(f"Market: {profile.name} (JERON_MARKET={profile.market.value})")
            _log(f"Database marked for: {profile.name}")
            _log(f"Exchanges: {', '.join(profile.exchanges)}; currency {profile.currency}")
            _log(
                f"Session: {profile.session_open:%H:%M}-{profile.session_close:%H:%M} "
                f"{profile.timezone}; now {now:%Y-%m-%d %H:%M}"
            )
            _log(calendar.coverage_warning(now.date()) or "Holiday calendar: up to date")
            return 0

        if args.command == "backfill":
            end = args.end or today
            results = pipeline.ingest_range(
                session, _archive(), calendar, args.start, end, today, force=args.force, log=_log
            )
            failed = [r.day for r in results if r.status == "not_fetched"]
            unreadable = [r.day for r in results if r.problem]
            _log(f"Done: {sum(r.status == 'ok' for r in results)} trading days stored.")
            if unreadable:
                days = ", ".join(str(d) for d in unreadable[:10])
                more = f" and {len(unreadable) - 10} more" if len(unreadable) > 10 else ""
                _log(
                    f"{len(unreadable)} days' corporate actions files could not be read "
                    f"({days}{more}); their prices are stored. Please report this."
                )
            list_failures = pipeline.ingest_lists_range(
                session, _archive(), args.start, end, today, force=args.force, log=_log
            )
            failed += [d for days in list_failures.values() for d in days]
            if failed:
                _log(f"{len(failed)} days could not be downloaded; run the same command again.")
                return 1
            return 1 if unreadable else 0

        if args.command == "crosscheck":
            end = args.end or today
            symbols = args.symbols.split(",") if args.symbols else None
            pipeline.crosscheck_range(session, _yahoo(), args.start, end, symbols, log=_log)
            return 0

        if args.command == "quality":
            dates = store.ok_dates(session, store.NSE_BARS)
            if not dates:
                _log("No prices stored yet; run backfill first.")
                return 1
            reports = pipeline.quality_range(
                session, calendar, args.start or dates[0], args.end or dates[-1], log=_log
            )
            counts = {s: sum(r.status == s for r in reports) for s in QualityStatus}
            _log(
                f"{len(reports)} reports: {counts[QualityStatus.PASS]} pass, "
                f"{counts[QualityStatus.WARN]} warn, {counts[QualityStatus.FAIL]} fail"
            )
            return 0

        if args.command == "lists":
            archive = _archive()
            failures = pipeline.ingest_lists_range(
                session, archive, args.start, args.end or today, today, force=args.force, log=_log
            )
            lists_ok = pipeline.refresh_reference_lists(session, archive, today, log=_log)
            missing = sum(len(days) for days in failures.values())
            if missing:
                _log(f"{missing} files could not be downloaded; run the same command again.")
            return 0 if lists_ok and not missing else 1

        if args.command == "scan":
            outcome = run_scan(session, args.date, log=_log)
            return 0 if outcome.status == "ok" else 1

        if args.command == "asm-import":
            symbols = read_asm_csv(args.file.read_bytes())
            as_of = args.date or today
            added, removed = store.replace_surveillance(session, ASM, symbols, as_of, "manual")
            store.record_source_file(session, store.ASM_IMPORT, as_of, "ok", rows=len(symbols))
            session.commit()
            _log(
                f"ASM list as of {as_of}: {len(symbols)} stocks ({added} added, {removed} removed)"
            )
            return 0

        if args.command == "events":
            end = args.end or today
            _log(f"Board meetings and announcements, {args.start} to {end}:")
            stored, items, unread = pipeline.board_meetings_range(
                session, _archive(), calendar, args.start, end, today, log=_log
            )
            _log(f"Done: {stored} new meetings, {items} new announcements.")
            if unread:
                _log(f"{len(unread)} days could not be read; run the same command again.")
                return 1
            return 0

        if args.command == "events-import":
            content = args.file.read_bytes()
            meetings = (
                parse_board_meetings_json(content)
                if content.lstrip()[:1] in (b"[", b"{")
                else parse_board_meetings(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
            )
            stored = store.save_board_meetings(session, meetings, pipeline.BOARD_MEETINGS_IMPORT)
            session.commit()
            for_results = sum(m.is_results for m in meetings)
            _log(f"{len(meetings)} meetings read ({for_results} for results), {stored} new.")
            return 0 if meetings else 1

        if args.command == "deals":
            return (
                0 if pipeline.collect_deals(session, _archive(), today, log=_log) is not None else 1
            )

        if args.command == "deals-import":
            try:
                found, insider = read_file(args.file.read_bytes(), args.file.name, args.kind)
            except (DealFormatError, ValueError) as exc:
                _log(f"{args.file.name}: {exc}")
                return 1
            if insider:
                stored = store.save_insider_trades(session, insider, pipeline.DEALS_IMPORT)
                what = "insider trades"
            else:
                stored = store.save_deals(session, found, pipeline.DEALS_IMPORT)
                what = f"{found[0].kind if found else 'bulk/block'} deals"
            session.commit()
            read = len(insider) or len(found)
            _log(f"{read} {what} read, {stored} new.")
            return 0 if read else 1

        if args.command == "fundamentals-reparse":
            settings = get_settings()
            folder = Path(settings.data_dir) / "xbrl"
            download = Fetcher(min_interval=settings.nse_request_interval).get
            rerun = reparse_cached(
                session, folder, fetch=download if args.download else None, log=_log
            )
            _log(
                f"{rerun.rows} filings without balance-sheet or year-to-date facts: "
                f"{rerun.updated} updated, {rerun.not_cached} not saved locally, "
                f"{len(rerun.failed)} failed."
            )
            for problem in rerun.failed[:20]:
                _log(f"  {problem}")
            return 0 if not rerun.failed else 1

        if args.command == "fundamentals-import":
            refs = []
            for path in args.files:
                try:
                    refs += read_results_csv(path.read_text(encoding="utf-8-sig"))
                except (ResultsFormatError, UnicodeDecodeError) as exc:
                    _log(f"{path.name}: {exc}")
                    return 1
            settings = get_settings()
            fetch = cached_fetch(
                Fetcher(min_interval=settings.nse_request_interval).get,
                Path(settings.data_dir) / "xbrl",
            )
            run = import_results(session, refs, fetch, all_stocks=args.all, log=_log)
            _log(
                f"{run.filings} filings listed, {run.matched} of known stocks, {run.chosen} "
                f"chosen; {run.stored} stored, {run.already} already there, {run.no_xbrl} "
                f"without XBRL, {len(run.failed)} failed."
            )
            for problem in run.failed[:20]:
                _log(f"  {problem}")
            if run.unmatched:
                _log(
                    f"{len(run.unmatched)} companies matched no NSE stock by name (often "
                    "SME or debt-only listings), e.g. " + ", ".join(sorted(run.unmatched)[:5])
                )
            return 0 if not run.failed else 1

        if args.command == "fundamentals-fetch":
            settings = get_settings()
            fetcher = Fetcher(min_interval=settings.nse_request_interval)
            start = args.start or newest_period_end(session) or INTEGRATED_FROM
            ends = integrated_quarter_ends(start, today)
            try:
                refs = fetch_integrated(fetcher.get, ends, log=_log)
            except (FetchError, NotPublishedError, ResultsFormatError) as exc:
                _log(f"The integrated filing list could not be read: {exc}")
                return 1
            run = import_results(
                session,
                refs,
                cached_fetch(fetcher.get, Path(settings.data_dir) / "xbrl"),
                all_stocks=args.all,
                log=_log,
            )
            _log(
                f"{run.filings} filings listed for {len(ends)} quarters, {run.chosen} chosen; "
                f"{run.stored} stored, {run.already} already there, {len(run.failed)} failed."
            )
            for problem in run.failed[:20]:
                _log(f"  {problem}")
            return 0 if not run.failed else 1

        if args.command == "shareholding-fetch":
            return _shareholding_fetch(session, args, today)

        if args.command == "backtest":
            run_backtests(session, args.strategy, args.start, args.end, log=_log)
            return 0

        if args.command == "paper":
            paper = run_paper(session, args.date, args.strategy, restart=args.restart, log=_log)
            return 0 if paper.status == "ok" else 1

        if args.command == "paper-review":
            new = record_proposals(session, log=_log)
            refreshed = refresh_forward(session)
            _log(f"{len(new)} new proposals; {refreshed} forward checks refreshed.")
            return 0

        if args.command == "proposal-validate":
            if args.id is not None:
                proposal = session.get(StrategyProposal, args.id)
                if proposal is None:
                    _log(f"No proposal {args.id}")
                    return 1
                validate(session, proposal, log=_log)
            else:
                done = validate_waiting(session, args.limit, log=_log)
                _log(f"{len(done)} proposals tested.")
            return 0

        if args.command == "alerts":
            sent = run_alerts(session, args.date, log=_log)
            return 0 if sent.status == "ok" and not sent.failed else 1

        if args.command == "preopen":
            _, check = run_preopen(session, args.date, send=not args.no_send, log=_log)
            return 0 if check.status in ("ok", "not_configured") and not check.failed else 1

        if args.command == "strategy-status":
            if args.version is None:
                for v in strategy_views(session):
                    rating = (v.evidence or {}).get("rating", "not rated")
                    health = v.health.verdict if v.health else "no paper account"
                    _log(
                        f"{v.version}: {v.status.status.upper()} since {v.status.since or '-'}"
                        f" ({v.status.reason}); evidence {rating}; paper {health}"
                    )
                return 0
            if args.status is None:
                _log("Give the new status too, with --reason.")
                return 2
            try:
                view = set_status(session, args.version, args.status, args.reason)
            except ValueError as exc:
                _log(f"Not changed: {exc}")
                return 1
            _log(f"{args.version}: now {view.status} ({view.reason}).")
            return 0

        if args.command == "weekly":
            _, sent = run_weekly(session, args.date, send=not args.no_send, log=_log)
            return 0 if sent.status in ("ok", "not_configured") and not sent.failed else 1

        if args.command == "tradebook":
            imported = import_tradebook(session, args.file.read_text(encoding="utf-8-sig"))
            _log(
                f"Tradebook: {imported.added} fills added ({imported.to_signals} to signals, "
                f"{imported.new_entries} new entries without a signal), {imported.already} "
                "already imported."
            )
            if imported.replaced:
                _log(f"  Replaced {imported.replaced} buys recorded from Telegram.")
            for segment, count in sorted(imported.skipped.items()):
                _log(f"  Skipped {count} {segment} trades (only equity cash is journalled).")
            for problem in imported.problems:
                _log(f"  - {problem}")
            return 1 if imported.problems else 0

        if args.command == "telegram":
            settings = get_settings()
            if args.setup:
                if not settings.telegram_bot_token:
                    _log("Set JERON_TELEGRAM_BOT_TOKEN in .env first (from @BotFather).")
                    return 1
                try:
                    chats = TelegramChannel(settings.telegram_bot_token, "").chats()
                except AlertError as e:
                    _log(f"Telegram: {e}")
                    return 1
                if not chats:
                    _log("No messages yet: send your bot any message in Telegram, then rerun.")
                    return 1
                for chat_id, name in chats:
                    _log(f"chat id {chat_id} ({name}): set JERON_TELEGRAM_CHAT_ID={chat_id}")
                return 0
            alert = send_test(session)
            if alert is None:
                _log(NOT_SET_UP)
                return 1
            _log(
                f"Test message sent by {alert.channel}."
                if alert.status == "sent"
                else f"Test message failed: {alert.error}"
            )
            return 0 if alert.status == "sent" else 1

        if args.command == "daily":
            closed = due_session(calendar, datetime.now(IST), MARKET_CLOSE)
            report = pipeline.daily_update(
                session, _archive(), _yahoo(), calendar, today, end=args.date or closed, log=_log
            )
            late = data_late(session, calendar, log=_log)
            if report is None:
                return 1
            _log(f"{report.trade_date}: data quality {report.status.value.upper()}")
            for reason in report.reasons:
                _log(f"  - {reason}")
            outcome = run_scan(session, report.trade_date, log=_log)
            ok = report.status != QualityStatus.FAIL and outcome.status == "ok"
            settings = get_settings()
            run_daily_news(session, settings, report.trade_date, _log)
            if ok:
                ok = run_paper(session, report.trade_date, log=_log).status == "ok"
            # The summary goes out even when the day was blocked, saying why.
            sent = run_alerts(session, report.trade_date, log=_log)
            if not late:
                ping_heartbeat(settings.heartbeat_url, log=_log)
            return 0 if ok and not late and not sent.failed else 1

        if args.command in ("stop-all", "resume"):
            if args.command == "stop-all":
                halt = halt_mod.stop_all(session, args.reason)
                text = (
                    f"{halt.headline()}\nUntil then: no signal or watchlist alerts, new "
                    "signals are research only, no trade plan can be saved. The pre-open "
                    "check and the daily summary still come, with the exits."
                )
            else:
                ended = halt_mod.resume(session)
                if ended is None:
                    _log("Jeron was not stopped.")
                    return 0
                text = (
                    f"Jeron restarted. It was stopped from {day_time_label(ended.since)} "
                    f"({ended.reason}). Signals made while stopped stay research only."
                )
            _log(text)
            now = datetime.now(IST)
            alert = _notify(session, f"halt:{now.isoformat()}", text, "Jeron kill switch", now)
            if alert is None:
                _log(NOT_SET_UP)
            return 0

        if args.command == "news-research":
            started = datetime.now()
            market = build_market(load_inputs(session, None, args.end, log=_log))
            keys = args.strategy or list(news_research.DEFAULT_KEYS)
            arms = news_research.run(market, keys, log=_log)
            brains = brains_summary(market, STRATEGIES[keys[0]])
            note = (
                f"Data {market.days[0]} to {market.days[-1]}, {len(market.symbols)} stocks; "
                f"news labels from {market.news_labeller or 'no labeller'} cover "
                f"{_span(brains['news_years'])}; the results calendar covers "
                f"{_span(brains['results_calendar_years'])}. Where a year has no labels the "
                f"news filter does nothing in it. Took "
                f"{(datetime.now() - started).seconds // 60} minutes."
            )
            text = news_research.report(arms, market, note, args.cutoff)
            print(text)
            if args.out:
                args.out.write_text(text + "\n")
            return 0

        if args.command == "research":
            started = datetime.now()
            market = build_market(load_inputs(session, None, args.end, log=_log))
            rows = research.run_research(market, args.option, log=_log)
            note = (
                f"Data {market.days[0]} to {market.days[-1]}, {len(market.symbols)} stocks; "
                f"results calendar {'loaded' if market.results is not None else 'not loaded'}; "
                f"fundamentals {'loaded' if market.fund_score is not None else 'not loaded'}. "
                f"Took {(datetime.now() - started).seconds // 60} minutes."
            )
            base = rows[0].ev
            trials = research.trial_view(market, base) if args.trials and base else None
            text = research.report(rows, note, market, trials)
            print(text)
            if args.out:
                args.out.write_text(text + "\n")
            return 0

        if args.command == "watchdog":
            told = check_tonight(session, calendar, running=args.running, log=_log)
            return 1 if told is not None else 0

        if args.command == "news-label":
            settings = get_settings()
            return run_news(
                session,
                make_labeller(settings),
                args.start,
                args.end,
                limit=0 if args.collect else args.limit,
                batch=args.batch,
                log=_log,
                no_labeller=missing_key(settings),
            )

        if args.command == "news-testset":
            count = export_test_set(session, args.out, size=args.size)
            _log(
                f"Wrote {count} announcements to {args.out}. Fill in event_type and sentiment "
                "(-2 to +2) for each, then run news-eval on the file."
            )
            return 0 if count else 1

        if args.command == "news-eval":
            settings = get_settings()
            labeller = make_labeller(settings, args.model)
            if labeller is None:
                _log(missing_key(settings).split(":")[0] + ": no model can label the test set.")
                return 1
            try:
                result = evaluate_test_set(session, args.file, labeller, log=_log)
            except (anthropic.APIError, LabellerError) as exc:
                _log(f"News API error: {api_error_message(exc)}")
                return 1
            used = spent(labeller)
            if used:
                _log(f"Labelling the test set with {labeller.name} used {used}.")
            for name, acc in ((labeller.name, result.llm), ("Subject rules", result.rules)):
                _log(
                    f"{name}: event type right {acc.type_correct}/{acc.count} "
                    f"({acc.type_accuracy:.0%}), good/bad/neutral right {acc.direction_correct}/"
                    f"{acc.count} ({acc.direction_accuracy:.0%}), sentiment off by "
                    f"{acc.sentiment_error:.2f} on average"
                )
            for kind, (right, total) in result.llm.per_type.items():
                _log(f"  {kind}: {right}/{total}")
            for problem in result.problems:
                _log(f"  ! {problem}")
            return 0

        if args.command == "holidays":
            start, end = date(args.year, 1, 1), date(args.year, 12, 31)
            statuses = store.source_statuses(session, store.NSE_BARS, start, end)
            day = start
            while day <= end:
                status = statuses.get(day)
                if day.weekday() < 5 and status == "not_published":
                    print(f"{day},holiday,No NSE bhavcopy,yes")
                elif day.weekday() >= 5 and status == "ok":
                    print(f"{day},special_session,NSE bhavcopy on a weekend,yes")
                elif day.weekday() < 5 and status != "ok":
                    print(f"# {day}: unknown ({status or 'not downloaded'})", file=sys.stderr)
                day += timedelta(days=1)
            return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())

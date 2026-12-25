"""What the US instance knows today, in one place (US5, docs/plans/US5.md; decision
0021): the data report, the scan, paper accounts, the latest research signals and the
latest backtest per US strategy, with Gate T. Read by `GET /us/overview` (the web
app's US pages) and by the US daily summary alert. Reads the US database only.
"""

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    BacktestRun,
    DataQualityReport,
    PaperAccount,
    ScanResult,
    ScanRun,
    SignalRecord,
)
from app.scan.us_job import SCORE_VERSION

BASELINE = (
    "No US strategy has yet beaten holding a broad S&P 500 fund after Indian tax: "
    "7 trials so far (docs/backtests/us-*). Until one does, the fund is the baseline."
)


def _f(value: Any) -> float | None:
    return None if value is None else float(value)


def latest_report(session: Session) -> dict[str, Any] | None:
    r = session.scalar(
        select(DataQualityReport).order_by(DataQualityReport.trade_date.desc()).limit(1)
    )
    if r is None:
        return None
    d = r.details or {}
    return {
        "date": str(r.trade_date),
        "status": r.status.value,
        "members": d.get("members"),
        "with_bar": d.get("with_bar"),
        "coverage": d.get("coverage"),
        "problems": d.get("problems", []),
        "warnings": d.get("warnings", []),
        "missing": d.get("missing", []),
    }


def latest_scan(session: Session, limit: int = 25) -> dict[str, Any] | None:
    run = session.scalar(
        select(ScanRun)
        .where(ScanRun.score_version == SCORE_VERSION)
        .order_by(ScanRun.trade_date.desc())
        .limit(1)
    )
    if run is None:
        return None
    rows = session.scalars(
        select(ScanResult).where(ScanResult.run_id == run.id).order_by(ScanResult.rank).limit(limit)
    ).all()
    return {
        "date": str(run.trade_date),
        "status": run.status,
        "universe_size": run.universe_size,
        "reasons": (run.details or {}).get("reasons", []),
        "exclusions": (run.details or {}).get("exclusions", {}),
        "rows": [
            {
                "rank": r.rank,
                "symbol": r.symbol,
                "score": float(r.score),
                "close": float(r.close),
                "sector": r.sector,
            }
            for r in rows
        ],
    }


def paper_accounts(session: Session) -> list[dict[str, Any]]:
    out = []
    for a in session.scalars(
        select(PaperAccount).where(PaperAccount.status == "active").order_by(PaperAccount.id)
    ):
        s = a.summary or {}
        out.append(
            {
                "strategy_key": a.strategy_key,
                "strategy_version": a.strategy_version,
                "research_only": not a.live_eligible,
                "start_date": str(a.start_date),
                "as_of": s.get("as_of"),
                "capital": _f(a.capital),
                "equity": s.get("equity"),
                "return_pct": s.get("return_pct"),
                "max_drawdown_pct": s.get("max_drawdown_pct"),
                "open_positions": s.get("open_positions"),
                "closed_trades": (s.get("closed_trades") or {}).get("trades"),
            }
        )
    return out


def latest_signals(session: Session, limit: int = 20) -> dict[str, Any]:
    day = session.scalar(select(func.max(SignalRecord.signal_date)))
    if day is None:
        return {"date": None, "rows": []}
    rows = []
    for r, version in session.execute(
        select(SignalRecord, PaperAccount.strategy_version)
        .join(PaperAccount, PaperAccount.id == SignalRecord.account_id)
        .where(SignalRecord.signal_date == day)
        .order_by(SignalRecord.ticker)
        .limit(limit)
    ):
        p = r.payload or {}
        rows.append(
            {
                "ticker": r.ticker,
                "strategy_version": version,
                "research_only": r.research_only,
                "entry_low": _f((p.get("entry_zone") or {}).get("low")),
                "entry_high": _f((p.get("entry_zone") or {}).get("high")),
                "valid_until": (p.get("entry_zone") or {}).get("valid_until"),
                "stop": _f((p.get("stop") or {}).get("price")),
                "t1": _f((p.get("targets") or {}).get("t1")),
                "shares": p.get("shares"),
            }
        )
    return {"date": str(day), "rows": rows}


def latest_backtests(session: Session) -> list[dict[str, Any]]:
    newest = (
        select(BacktestRun.strategy_version, func.max(BacktestRun.id).label("id"))
        .group_by(BacktestRun.strategy_version)
        .subquery()
    )
    out = []
    for run in session.scalars(
        select(BacktestRun).join(newest, newest.c.id == BacktestRun.id).order_by(BacktestRun.id)
    ):
        s = run.summary or {}
        oos = (s.get("out_of_sample") or {}).get("trades") or {}
        curve = (s.get("out_of_sample") or {}).get("curve") or {}
        bench = (s.get("out_of_sample") or {}).get("benchmark") or {}
        gates = s.get("gates") or []
        out.append(
            {
                "run_id": run.id,
                "strategy_version": run.strategy_version,
                "strategy_name": run.strategy_name,
                "created_at": run.created_at.isoformat() if run.created_at else None,
                "label": s.get("label"),
                "trades": oos.get("trades"),
                "expectancy_r": oos.get("expectancy_r"),
                "profit_factor": oos.get("profit_factor"),
                "cagr": curve.get("cagr"),
                "max_drawdown_pct": curve.get("max_drawdown_pct"),
                "benchmark_cagr": bench.get("cagr"),
                "gates_passed": sum(1 for g in gates if g.get("passed")),
                "gates_total": len(gates),
                "gate_t": s.get("gate_t"),
                "live_eligible": run.live_eligible,
            }
        )
    return out


def overview(session: Session) -> dict[str, Any]:
    p = get_settings().profile
    return {
        "market": p.market.value,
        "instance": {
            "name": p.name,
            "currency": p.currency,
            "timezone": p.timezone,
            "session_open": f"{p.session_open:%H:%M}",
            "session_close": f"{p.session_close:%H:%M}",
            "benchmark": p.benchmark_index,
        },
        "data": latest_report(session),
        "scan": latest_scan(session),
        "paper": paper_accounts(session),
        "signals": latest_signals(session),
        "backtests": latest_backtests(session),
        "baseline": BASELINE,
        "backups": backups(),
    }


def backups() -> dict[str, Any] | None:
    """The US backups folder's health (backup-us; US8), or None outside Docker."""
    from app.backups import configured_status

    settings = get_settings()
    status = configured_status(settings.backups_mount, settings.backup_dir)
    if status is None:
        return None
    return {
        "newest": status.newest,
        "newest_at": status.newest_at.isoformat() if status.newest_at else None,
        "count": status.count,
        "restore_ok": None if status.check is None else status.check.ok,
        "problem": status.problem,
    }


def summary_day(session: Session) -> date | None:
    return session.scalar(select(func.max(DataQualityReport.trade_date)))

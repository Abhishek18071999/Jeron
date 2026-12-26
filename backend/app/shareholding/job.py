"""Shareholding filings from NSE into `shareholding_filings` (shareholding-v1,
docs/plans/shareholding-v1.md), and the readers the stock page, the fundamental score
and the backtester use.

- Fetching: NSE's list (per company, or by broadcast date) and each filing's XBRL, through
  the project's `Fetcher` at its usual pace. The raw XBRL is kept gzip-compressed under
  `data/shp/` so it can be read again unchanged.
- Storing: one row per NSE record and broadcast time, added once and never changed.
  `data.shareholding.check`'s problems are stored with the row, and such a filing is
  never scored. A filing that can't be downloaded or read is not stored, so the next run
  tries it again.
- The backfill covers the universe: liquid stocks (as `fundamentals-fetch` uses), Nifty
  500 members, and the stocks I hold and watch. It runs in chunks and resumes: a company
  is stored in one commit and then marked done (`history_done`).
"""

import gzip
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.data import store
from app.data.http import FetchError, NotPublishedError
from app.data.nse_lists import NIFTY_500
from app.data.shareholding import (
    IST,
    LIST_URL,
    ShareholdingFormatError,
    ShpFigures,
    ShpRef,
    check,
    parse_xbrl,
    read_list,
)
from app.models import JournalEntry, ShareholdingFiling, WatchlistItem
from app.shareholding.history import Holding, Trend, known_quarters, trend

SOURCE = "nse"
# The daily fetch looks back this far from the newest stored broadcast, for late filers.
OVERLAP_DAYS = 7
FIRST_WINDOW_DAYS = 30  # with nothing stored, how far back the daily fetch starts
WINDOW_DAYS = 30  # NSE's list by broadcast date, a month at a time
BACKFILL_CHUNK = 40  # companies per autopilot step: about 25 minutes at NSE's pace
BACKFILL_MORE = 3  # `shareholding-fetch --backfill`'s exit code when companies are left

Fetch = Callable[[str, dict[str, str] | None], bytes]
Log = Callable[[str], None]


def _quiet(_: str) -> None:
    pass


@dataclass
class FetchRun:
    listed: int = 0
    stored: int = 0
    already: int = 0
    with_problems: int = 0
    companies: int = 0
    remaining: int = 0  # backfill: companies still to do after this run
    failed: list[str] = field(default_factory=list)


def _cache_path(cache_dir: Path, ref: ShpRef) -> Path:
    stamp = ref.broadcast_at.strftime("%Y%m%d%H%M%S")
    return cache_dir / ref.symbol / f"{ref.quarter_end}_{ref.record_id}_{stamp}.xml.gz"


def xbrl_bytes(get: Fetch, ref: ShpRef, cache_dir: Path) -> bytes:
    """The filing's XBRL, from the disk cache or NSE (then kept, compressed)."""
    assert ref.xbrl_url is not None
    path = _cache_path(cache_dir, ref)
    if path.exists():
        return gzip.decompress(path.read_bytes())
    body = get(ref.xbrl_url, None)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(body))
    tmp.replace(path)
    return body


def _stored(session: Session, refs: Sequence[ShpRef]) -> set[tuple[str, datetime]]:
    if not refs:
        return set()
    keys = [(r.record_id, r.broadcast_at) for r in refs]
    rows = session.execute(
        select(ShareholdingFiling.record_id, ShareholdingFiling.broadcast_at).where(
            tuple_(ShareholdingFiling.record_id, ShareholdingFiling.broadcast_at).in_(keys)
        )
    )
    return {(r, b) for r, b in rows}


def _save(session: Session, ref: ShpRef, f: ShpFigures | None, problems: list[str]) -> None:
    session.execute(
        pg_insert(ShareholdingFiling)
        .values(
            record_id=ref.record_id,
            symbol=ref.symbol,
            isin=ref.isin,
            quarter_end=ref.quarter_end,
            broadcast_at=ref.broadcast_at,
            submitted_on=ref.submitted_on,
            revised=ref.revised,
            list_promoter_pct=ref.promoter_pct,
            list_public_pct=ref.public_pct,
            xbrl_url=ref.xbrl_url,
            format=None if f is None else f.format,
            total_shares=None if f is None else f.total_shares,
            promoter_shares=None if f is None else f.promoter_shares,
            pledged_shares=None if f is None else f.pledged_shares,
            encumbered_shares=None if f is None else f.encumbered_shares,
            promoter_pct=ref.promoter_pct if f is None else f.promoter_pct,
            public_pct=ref.public_pct if f is None else f.public_pct,
            fii_pct=None if f is None else f.fii_pct,
            dii_pct=None if f is None else f.dii_pct,
            mf_pct=None if f is None else f.mf_pct,
            retail_pct=None if f is None else f.retail_pct,
            problems=problems,
            source=SOURCE,
        )
        .on_conflict_do_nothing(constraint="uq_shareholding_filings_identity")
    )


def store_refs(
    session: Session,
    get: Fetch,
    refs: Sequence[ShpRef],
    cache_dir: Path,
    run: FetchRun,
    log: Log = _quiet,
) -> None:
    """Store every listed filing not stored yet (the caller commits)."""
    known = _stored(session, refs)
    for ref in refs:
        if not ref.record_id:
            continue
        if (ref.record_id, ref.broadcast_at) in known:
            run.already += 1
            continue
        figures: ShpFigures | None = None
        problems: list[str] = []
        if ref.xbrl_url:
            try:
                figures = parse_xbrl(xbrl_bytes(get, ref, cache_dir))
            except (FetchError, NotPublishedError, ShareholdingFormatError) as exc:
                run.failed.append(f"{ref.symbol} {ref.quarter_end}: {exc}")
                log(f"  {ref.symbol} {ref.quarter_end}: not stored ({exc}); tried again next run.")
                continue
            problems = check(ref, figures)
        if problems:
            run.with_problems += 1
            log(f"  {ref.symbol} {ref.quarter_end}: stored with problems: {'; '.join(problems)}")
        _save(session, ref, figures, problems)
        known.add((ref.record_id, ref.broadcast_at))
        run.stored += 1


def list_symbol(get: Fetch, symbol: str) -> list[ShpRef]:
    return read_list(get(LIST_URL, {"index": "equities", "symbol": symbol}))


def list_window(get: Fetch, start: date, end: date) -> list[ShpRef]:
    """Every filing NSE broadcast from `start` to `end`, a month at a time."""
    out: list[ShpRef] = []
    day = start
    while day <= end:
        last = min(end, day + timedelta(days=WINDOW_DAYS - 1))
        out += read_list(
            get(
                LIST_URL,
                {
                    "index": "equities",
                    "from_date": day.strftime("%d-%m-%Y"),
                    "to_date": last.strftime("%d-%m-%Y"),
                },
            )
        )
        day = last + timedelta(days=1)
    return out


def my_stocks(session: Session) -> set[str]:
    """Stocks in the journal (held now or before) and on the watchlist."""
    return set(session.scalars(select(JournalEntry.ticker).distinct())) | set(
        session.scalars(select(WatchlistItem.ticker))
    )


def universe(session: Session, day: date) -> list[str]:
    """The companies whose shareholding Jeron keeps: liquid stocks, Nifty 500 members and
    my stocks."""
    found = set(store.liquid_symbols(session, day))
    found |= store.index_members(session, NIFTY_500, day)
    found |= my_stocks(session)
    return sorted(found)


def _done_file(cache_dir: Path) -> Path:
    return cache_dir / "history-done.txt"


def history_done(cache_dir: Path) -> set[str]:
    """Companies whose whole history the backfill has stored. Kept beside the raw files:
    a company the daily fetch met first still has its older quarters to load."""
    path = _done_file(cache_dir)
    return set(path.read_text().split()) if path.exists() else set()


def _mark_done(cache_dir: Path, symbol: str) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    with _done_file(cache_dir).open("a") as f:
        f.write(symbol + "\n")


def backfill(
    session: Session,
    get: Fetch,
    symbols: Sequence[str],
    cache_dir: Path,
    *,
    limit: int | None = None,
    redo: bool = False,
    log: Log = _quiet,
) -> FetchRun:
    """Each company's whole history, `limit` companies at a time, for companies not done
    yet (`history_done`). A company is committed at once, so an interrupted run redoes at
    most one; filings already stored are skipped. `redo`: list every company again, done
    or not (new filings are stored, nothing is downloaded twice)."""
    run = FetchRun()
    done = set() if redo else history_done(cache_dir)
    todo = [s for s in symbols if s not in done]
    chosen = todo if limit is None else todo[:limit]
    for symbol in chosen:
        try:
            refs = list_symbol(get, symbol)
        except (FetchError, NotPublishedError, ShareholdingFormatError) as exc:
            run.failed.append(f"{symbol}: {exc}")
            log(f"  {symbol}: the list could not be read ({exc}).")
            continue
        run.listed += len(refs)
        failed_before, stored_before = len(run.failed), run.stored
        store_refs(session, get, refs, cache_dir, run, log)
        if len(run.failed) > failed_before:
            session.rollback()  # all of a company or none, so a resume redoes it
            run.stored = stored_before
            continue
        session.commit()
        _mark_done(cache_dir, symbol)
        run.companies += 1
        if run.companies % 10 == 0:
            log(f"  {run.companies} of {len(chosen)} companies done.")
    run.remaining = len(todo) - run.companies
    return run


def newest_broadcast(session: Session) -> datetime | None:
    return session.scalar(select(func.max(ShareholdingFiling.broadcast_at)))


def fetch_recent(
    session: Session,
    get: Fetch,
    today: date,
    cache_dir: Path,
    symbols: Iterable[str] | None = None,
    log: Log = _quiet,
) -> FetchRun:
    """Filings broadcast since the newest stored one (a week back for late filers), for
    the companies in `symbols` (all when None)."""
    newest = newest_broadcast(session)
    start = (
        newest.astimezone(IST).date() - timedelta(days=OVERLAP_DAYS)
        if newest
        else today - timedelta(days=FIRST_WINDOW_DAYS)
    )
    wanted = None if symbols is None else set(symbols)
    refs = [r for r in list_window(get, start, today) if wanted is None or r.symbol in wanted]
    run = FetchRun(listed=len(refs))
    store_refs(session, get, refs, cache_dir, run, log)
    session.commit()
    return run


# --- Readers -----------------------------------------------------------------------------


def loaded(session: Session) -> bool:
    return session.scalar(select(ShareholdingFiling.id).limit(1)) is not None


def _holding(r: ShareholdingFiling) -> Holding:
    return Holding(
        r.symbol,
        r.quarter_end,
        r.broadcast_at,
        r.revised,
        r.promoter_pct,
        r.promoter_shares,
        r.total_shares,
        r.pledged_shares,
        r.encumbered_shares,
        r.fii_pct,
        r.dii_pct,
        r.mf_pct,
        r.public_pct,
        r.retail_pct,
        tuple(r.problems or ()),
    )


def filings(session: Session, symbols: Iterable[str]) -> dict[str, list[Holding]]:
    """Every stored filing per symbol, oldest broadcast first."""
    out: dict[str, list[Holding]] = defaultdict(list)
    wanted = sorted(set(symbols))
    for r in session.scalars(
        select(ShareholdingFiling)
        .where(ShareholdingFiling.symbol.in_(wanted))
        .order_by(ShareholdingFiling.broadcast_at, ShareholdingFiling.id)
    ):
        out[r.symbol].append(_holding(r))
    return dict(out)


def stock_trend(session: Session, symbol: str, before: datetime) -> Trend | None:
    """The stock's shareholding known before `before` and its direction; None when no
    filing is stored for it."""
    rows = filings(session, [symbol]).get(symbol)
    if not rows:
        return None
    return trend(known_quarters(rows, before))

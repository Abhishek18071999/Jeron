"""Loads SEC EDGAR filings and facts into the US database (US6, docs/plans/US6.md).

Off until `JERON_US_SEC_USER_AGENT` is set: the SEC asks every client to name itself
and give a contact ("Name email@example.com"), and Jeron never sends Abhishek's
details without his say. The SEC allows 10 requests a second; this keeps to about 6.
"""

import json
from collections.abc import Callable, Iterable
from datetime import date
from typing import Any

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.data.http import Fetcher, FetchError, NotPublishedError
from app.data.us import edgar
from app.models import UsFact, UsFiling

Get = Callable[[str, dict[str, str] | None], bytes]
Log = Callable[[str], None]

NOT_SET = (
    "SEC EDGAR is off: set JERON_US_SEC_USER_AGENT in .env to a name and contact the SEC "
    'can reach, e.g. JERON_US_SEC_USER_AGENT="Jeron research you@example.com" '
    "(the SEC requires it of every client)."
)


def sec_fetcher(user_agent: str) -> Fetcher:
    client = httpx.Client(
        headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
        timeout=30.0,
        follow_redirects=True,
    )
    return Fetcher(client, min_interval=0.15, max_attempts=4)


def _json(get: Get, url: str) -> dict[str, Any] | None:
    try:
        return json.loads(get(url, None))  # type: ignore[no-any-return]
    except (NotPublishedError, FetchError):
        return None


def save_filings(session: Session, filings: Iterable[edgar.Filing]) -> int:
    rows = [
        {
            "accession": f.accession,
            "symbol": f.symbol,
            "form": f.form,
            "filed": f.filed,
            "accepted_at": f.accepted_at,
            "items": ",".join(f.items),
            "document": f.document[:200],
        }
        for f in filings
    ]
    if rows:
        session.execute(pg_insert(UsFiling).values(rows).on_conflict_do_nothing())
    return len(rows)


def save_facts(session: Session, facts: Iterable[edgar.Fact]) -> int:
    rows = [
        {
            "symbol": f.symbol,
            "name": f.name,
            "concept": f.concept,
            "start": f.start,
            "end": f.end,
            "value": f.value,
            "filed": f.filed,
            "form": f.form,
            "accession": f.accession,
        }
        for f in facts
    ]
    for chunk in range(0, len(rows), 2000):
        session.execute(
            pg_insert(UsFact)
            .values(rows[chunk : chunk + 2000])
            .on_conflict_do_nothing(constraint="uq_us_facts_identity")
        )
    return len(rows)


def load_edgar(
    session: Session, get: Get, symbols: Iterable[str], log: Log, *, facts: bool = True
) -> dict[str, Any]:
    """Filings (and, with `facts`, XBRL facts) for `symbols`. Rows are added, never
    changed: a second run adds only what is new."""
    tickers = _json(get, edgar.TICKERS_URL)
    if not tickers:
        log("SEC EDGAR: the ticker list could not be read.")
        return {"filings": 0, "facts": 0, "unknown": [], "implausible": []}
    ciks = edgar.parse_tickers(tickers)
    stored_filings = stored_facts = 0
    unknown: list[str] = []
    implausible: list[str] = []
    for n, symbol in enumerate(sorted(set(symbols)), 1):
        cik = ciks.get(edgar.edgar_ticker(symbol))
        if cik is None:
            unknown.append(symbol)
            continue
        sub = _json(get, edgar.SUBMISSIONS_URL.format(cik=cik))
        if sub:
            filings = edgar.parse_submissions(symbol, sub)
            implausible += [f.accession for f in edgar.implausible_acceptances(filings)]
            stored_filings += save_filings(session, filings)
        if facts:
            fx = _json(get, edgar.FACTS_URL.format(cik=cik))
            if fx:
                stored_facts += save_facts(session, edgar.parse_facts(symbol, fx))
        if n % 25 == 0:
            session.commit()
            log(f"  {n} companies")
    session.commit()
    log(
        f"SEC EDGAR: {stored_filings} filings and {stored_facts} facts read; "
        f"{len(unknown)} tickers not in EDGAR's list"
    )
    if implausible:
        log(
            f"  ! {len(implausible)} acceptance times fall outside EDGAR's 06:00-22:00 New "
            "York hours: check the time zone reading in app/data/us/edgar.py"
        )
    return {
        "filings": stored_filings,
        "facts": stored_facts,
        "unknown": unknown,
        "implausible": implausible,
        "as_of": str(date.today()),
    }

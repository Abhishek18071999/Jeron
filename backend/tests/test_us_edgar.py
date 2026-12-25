"""SEC EDGAR parsing (app/data/us/edgar.py) and loading (edgar_job.py), on payloads
shaped like EDGAR's company_tickers, submissions and companyfacts. US6."""

import json
from datetime import date, datetime

import pytest

from app.calendar.nyse import nyse_calendar
from app.data.us import edgar

TICKERS = {
    "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "1": {"cik_str": 1067983, "ticker": "BRK-B", "title": "Berkshire Hathaway"},
}
SUBMISSIONS = {
    "cik": "320193",
    "filings": {
        "recent": {
            "accessionNumber": [
                "0000320193-26-000010",
                "0000320193-26-000009",
                "0000320193-26-000008",
            ],
            "filingDate": ["2026-07-30", "2026-07-30", "2026-05-01"],
            "acceptanceDateTime": [
                "2026-07-30T16:30:12.000Z",
                "2026-07-30T16:31:00.000Z",
                "2026-05-01T08:15:00.000Z",
            ],
            "form": ["8-K", "10-Q", "4"],
            "items": ["2.02,9.01", "", ""],
            "primaryDocument": ["a8-k.htm", "q.htm", "f4.xml"],
        }
    },
}


def _q(start, end, val, filed, form="10-Q"):
    return {
        "start": start,
        "end": end,
        "val": val,
        "filed": filed,
        "form": form,
        "accn": f"a-{filed}",
    }


FACTS = {
    "facts": {
        "us-gaap": {
            "GrossProfit": {
                "units": {
                    "USD": [
                        _q("2025-07-01", "2025-09-30", 100, "2025-10-30"),
                        _q("2025-10-01", "2025-12-31", 110, "2026-01-30"),
                        _q("2026-01-01", "2026-03-31", 120, "2026-04-30"),
                        _q("2026-04-01", "2026-06-30", 130, "2026-07-30"),
                        # A restatement of Q3 2025 filed later: the first report is kept.
                        _q("2025-07-01", "2025-09-30", 999, "2026-10-30"),
                        # A nine-month value: not a quarter.
                        _q("2025-10-01", "2026-06-30", 360, "2026-07-30"),
                    ]
                }
            },
            "Assets": {
                "units": {
                    "USD": [
                        {
                            "end": "2026-03-31",
                            "val": 4000,
                            "filed": "2026-04-30",
                            "form": "10-Q",
                            "accn": "x",
                        },
                        {
                            "end": "2026-06-30",
                            "val": 4600,
                            "filed": "2026-07-30",
                            "form": "10-Q",
                            "accn": "y",
                        },
                    ]
                }
            },
            "Revenues": {"units": {"USD": [_q("2026-04-01", "2026-06-30", 500, "2026-07-30")]}},
        }
    }
}


def test_tickers_and_share_classes():
    ciks = edgar.parse_tickers(TICKERS)
    assert ciks["AAPL"] == 320193
    assert ciks[edgar.edgar_ticker("BRK.B")] == 1067983


def test_submissions_keep_8k_10q_10k_with_items_and_new_york_acceptance():
    filings = edgar.parse_submissions("AAPL", SUBMISSIONS)
    assert [f.form for f in filings] == ["8-K", "10-Q"]  # form 4 is left out
    results = filings[0]
    assert results.results and results.items == ("2.02", "9.01")
    assert (
        results.accepted_at.hour == 16
        and results.accepted_at.utcoffset().total_seconds() == -4 * 3600
    )
    assert edgar.implausible_acceptances(filings) == []


def test_reaction_day_after_the_close_is_the_next_session():
    cal = nyse_calendar()
    after = edgar.parse_submissions("AAPL", SUBMISSIONS)[0].accepted_at  # Thu 16:30
    assert edgar.reaction_day(after, cal) == date(2026, 7, 31)
    before = after.replace(hour=8)
    assert edgar.reaction_day(before, cal) == date(2026, 7, 30)
    friday_night = datetime(2026, 7, 31, 20, 0, tzinfo=edgar.ET)
    assert edgar.reaction_day(friday_night, cal) == date(2026, 8, 3)


def test_an_acceptance_outside_edgar_hours_is_flagged():
    odd = json.loads(json.dumps(SUBMISSIONS))
    odd["filings"]["recent"]["acceptanceDateTime"][0] = "2026-07-30T02:10:00.000Z"
    flagged = edgar.implausible_acceptances(edgar.parse_submissions("AAPL", odd))
    assert [f.accession for f in flagged] == ["0000320193-26-000010"]


def test_facts_are_first_reported_and_point_in_time():
    facts = edgar.parse_facts("AAPL", FACTS)
    q3 = [f for f in facts if f.name == "gross_profit" and f.end == date(2025, 9, 30)]
    assert len(q3) == 1 and q3[0].value == 100  # the restatement is not kept
    assert {f.name for f in facts} == {"gross_profit", "assets", "revenue"}
    # Known on 2026-07-29: three quarters only. On 2026-07-30: four.
    assert len(edgar.quarterly(facts, "gross_profit", date(2026, 7, 29))) == 3
    assert len(edgar.quarterly(facts, "gross_profit", date(2026, 7, 30))) == 4


def test_gross_profitability():
    facts = edgar.parse_facts("AAPL", FACTS)
    assert edgar.gross_profitability(facts, date(2026, 7, 29)) is None  # three quarters
    # (100 + 110 + 120 + 130) / the newest assets known, 4,600.
    assert edgar.gross_profitability(facts, date(2026, 8, 1)) == pytest.approx(460 / 4600)

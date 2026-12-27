"""shareholding-v1, pure: NSE's list and SEBI's shareholding XBRL (fixtures cut from real
filings of GMR Airports and Tata Power), the checks, the trend and its flags, fund-v2's
pledge rejects, and the point-in-time rule proved on the backtester's arrays
(docs/plans/shareholding-v1.md)."""

import dataclasses
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from app.backtest.market import build_market
from app.data.shareholding import (
    IST,
    ShareholdingFormatError,
    ShpFigures,
    check,
    parse_xbrl,
    read_list,
)
from app.fundamentals.score import FundScore, fund_score_v2, pledge_reject
from app.shareholding.history import Holding, holding, known_quarters, trend
from tests.test_backtest_walkforward import synthetic_inputs

SHP = Path(__file__).parent / "fixtures" / "shp"


def xbrl(name: str) -> ShpFigures:
    return parse_xbrl((SHP / f"{name}.xml").read_bytes())


def gmr_refs():
    return {r.quarter_end: r for r in read_list((SHP / "gmr-list.json").read_bytes())}


def test_the_list():
    refs = read_list((SHP / "gmr-list.json").read_bytes())
    assert len(refs) == 10 and all(r.symbol == "GMRAIRPORT" for r in refs)
    newest = refs[0]
    assert newest.quarter_end == date(2026, 9, 30)
    assert newest.broadcast_at == datetime(2026, 10, 19, 19, 19, 12, tzinfo=IST)
    assert newest.promoter_pct == Decimal("67.48") and newest.xbrl_url.endswith("_WEB.xml")
    by_quarter = {r.quarter_end: r for r in refs}
    # A revision replaces the original in NSE's list, with the revision's broadcast time.
    june = by_quarter[date(2024, 6, 30)]
    assert june.revised and june.submitted_on == date(2024, 7, 19)
    assert june.broadcast_at.date() == date(2025, 1, 20)
    # Before the June 2018 quarter there is no XBRL, only the list's percentages.
    old = by_quarter[date(2016, 3, 31)]
    assert old.xbrl_url is None and old.promoter_pct is not None
    with pytest.raises(ShareholdingFormatError):
        read_list(b'{"data": [{"some": "thing"}]}')
    with pytest.raises(ShareholdingFormatError):
        read_list(b"<html>Access Denied</html>")


@pytest.mark.parametrize(
    ("name", "layout", "promoter", "fii", "dii", "pledged", "encumbered_pct"),
    [
        # Until 2022 one institutions category; "pledged or encumbered" only.
        ("gmr-30-sep-2018", "2018", "62.9612", "18.3170", "8.0684", None, 80.27),
        ("gmr-30-sep-2021", "2018", "60.4987", "26.9117", "2.2677", None, 64.82),
        # Domestic and foreign institutions split; still no pledge-only figure.
        ("gmr-30-sep-2022", "2022", "58.9000", "27.8450", "3.9147", None, 74.86),
        ("gmr-30-jun-2024", "2022", "59.0739", None, None, None, 58.03),
        # Newer filings separate the shares under pledge.
        ("gmr-30-sep-2025", "2022", "66.2401", "17.0779", "4.8140", 1161834975, 16.61),
        ("gmr-30-sep-2026", "2022", "67.4758", "22.9433", "4.8001", 1185000000, 16.47),
    ],
)
def test_filings_of_every_format(name, layout, promoter, fii, dii, pledged, encumbered_pct):
    f = xbrl(name)
    assert f.format == layout and f.promoter_pct == Decimal(promoter)
    if fii is not None:
        assert (f.fii_pct, f.dii_pct) == (Decimal(fii), Decimal(dii))
    assert f.pledged_shares == pledged
    assert round(100 * f.encumbered_shares / f.promoter_shares, 2) == encumbered_pct
    assert check(gmr_refs()[_quarter(name)], f) == []  # agrees with NSE's list


def _quarter(name: str) -> date:
    return datetime.strptime(name.removeprefix("gmr-"), "%d-%b-%Y").date()


def test_the_two_pledge_percentages_are_both_kept():
    """GMR Airports, September 2026: 118.5 crore shares pledged are 16.47% of the
    promoters' holding but 11.12% of all shares, as filed."""
    f = xbrl("gmr-30-sep-2026")
    h = holding(gmr_refs()[date(2026, 9, 30)], f)
    assert round(h.pledged_of_promoter, 2) == 16.47 and round(h.pledged_of_total, 2) == 11.12
    assert h.pledge_basis == "pledged" and round(h.pledge_pct, 2) == 16.47
    # The filing's own percentages say the same.
    assert f.filed_pct["ShareholdingOfPromoterAndPromoterGroup"] == Decimal("67.4800")
    assert (f.mf_pct, f.public_pct) == (Decimal("2.3176"), Decimal("32.5242"))


def test_no_pledge_is_zero_not_unknown():
    tata = read_list((SHP / "tatapower-list.json").read_bytes())
    f = xbrl("tatapower-30-sep-2026")
    assert (f.pledged_shares, f.encumbered_shares) == (0, 0)
    assert check(tata[0], f) == []
    h = holding(tata[0], f)
    assert h.pledge_pct == 0 and h.pledge_basis == "pledged"
    # The pre-2018 row: the list's promoter holding, pledge unknown.
    old = holding(tata[1], None)
    assert old.promoter_pct == tata[1].promoter_pct and old.pledge_pct is None


def test_check_catches_what_is_wrong():
    ref = gmr_refs()[date(2026, 9, 30)]
    f = xbrl("gmr-30-sep-2026")
    assert check(dataclasses.replace(ref, promoter_pct=Decimal("60.00")), f)[0].startswith(
        "Promoter holding 67.48% in the filing, 60.00% in NSE's list"
    )
    off = dataclasses.replace(f, public_pct=Decimal("40"))
    assert any("add to" in p for p in check(ref, off))
    too_many = dataclasses.replace(f, pledged_shares=f.promoter_shares + 1)
    assert any("More shares pledged" in p for p in check(ref, too_many))


def gmr_history() -> list[Holding]:
    refs = gmr_refs()
    out = []
    for name in (
        "gmr-30-sep-2018",
        "gmr-30-sep-2021",
        "gmr-30-sep-2022",
        "gmr-30-jun-2024",
        "gmr-30-sep-2025",
        "gmr-31-dec-2025",
        "gmr-31-mar-2026",
        "gmr-30-jun-2026",
        "gmr-30-sep-2026",
    ):
        out.append(holding(refs[_quarter(name)], xbrl(name)))
    return sorted(out, key=lambda h: h.broadcast_at)


def test_trend_over_a_year_on_a_known_pledge_history():
    t = trend(known_quarters(gmr_history(), datetime(2026, 12, 1, tzinfo=IST)))
    assert t.latest.quarter_end == date(2026, 9, 30)
    assert t.year_ago.quarter_end == date(2025, 9, 30)
    assert t.promoter_change == pytest.approx(67.4758 - 66.2401, abs=1e-3)
    assert t.pledge_change == pytest.approx(16.47 - 16.61, abs=0.02)
    assert t.pledge_change_basis == "pledged"
    assert t.institution_change == pytest.approx((22.9433 + 4.8001) - (17.0779 + 4.8140), abs=1e-3)
    assert t.selling_quarters == 0 and t.flags == []
    # October 2022: three quarters of the promoters' shares pledged or encumbered, up 10
    # points on a year before.
    then = trend(known_quarters(gmr_history(), datetime(2022, 11, 1, tzinfo=IST)))
    assert then.latest.quarter_end == date(2022, 9, 30) and then.year_ago.quarter_end == date(
        2021, 9, 30
    )
    assert then.pledge_change == pytest.approx(74.86 - 64.82, abs=0.02)
    assert then.pledge_change_basis == "pledged or encumbered"
    assert then.flags[0] == "74.9% of the promoters' shares are pledged or encumbered: above 25%."
    assert then.flags[1].startswith("Pledged or otherwise encumbered shares up sharply 10.0")


def test_known_quarters_never_sees_a_filing_before_its_broadcast():
    history = gmr_history()
    september = datetime(2026, 10, 19, 19, 19, 12, tzinfo=IST)  # its broadcast
    assert known_quarters(history, september)[-1].quarter_end == date(2026, 6, 30)
    assert known_quarters(history, september.replace(second=13))[-1].quarter_end == date(
        2026, 9, 30
    )
    # A revision is known only from its own broadcast; until then the original stands.
    original = dataclasses.replace(
        history[0], quarter_end=date(2026, 9, 30), broadcast_at=september, encumbered_shares=1
    )
    revision = dataclasses.replace(
        original, broadcast_at=datetime(2026, 11, 5, 10, 0, tzinfo=IST), encumbered_shares=2
    )
    rows = [original, revision]
    assert known_quarters(rows, datetime(2026, 11, 5, 9, 59, tzinfo=IST))[0].encumbered_shares == 1
    assert known_quarters(rows, datetime(2026, 11, 5, 10, 1, tzinfo=IST))[0].encumbered_shares == 2
    # A filing with a problem is never used.
    bad = dataclasses.replace(revision, problems=("Promoter holding off.",))
    assert known_quarters([original, bad], datetime(2027, 1, 1, tzinfo=IST))[0] is original


def _filing(quarter: date, filed: datetime, encumbered: int, promoter: str = "60") -> Holding:
    return Holding(
        "S01",
        quarter,
        filed,
        False,
        Decimal(promoter),
        promoter_shares=1000,
        total_shares=2000,
        encumbered_shares=encumbered,
        fii_pct=Decimal("10"),
        dii_pct=Decimal("5"),
    )


def test_the_backtester_uses_a_filing_from_the_session_after_its_broadcast():
    """The acceptance test of the brief: a day before a filing's broadcast never sees
    its numbers, the day of a broadcast neither (the backtest decides at the close), the
    next session does; a revision moves the series only from its own next session."""
    base = synthetic_inputs(n_days=300, n_stocks=3)
    rows = [
        _filing(date(2016, 3, 31), datetime(2016, 4, 20, 18, 0, tzinfo=IST), 300),
        _filing(date(2016, 6, 30), datetime(2016, 7, 23, 11, 0, tzinfo=IST), 100),  # a Saturday
        _filing(date(2016, 6, 30), datetime(2016, 8, 10, 10, 0, tzinfo=IST), 200),  # its revision
    ]
    m = build_market(dataclasses.replace(base, shareholding={"S01": rows}))
    s = m.symbols.index("S01")
    pledge = dict(zip(m.days, m.pledge_pct[s], strict=True))
    assert np.isnan(pledge[date(2016, 4, 19)]) and np.isnan(pledge[date(2016, 4, 20)])
    assert pledge[date(2016, 4, 21)] == 30.0
    assert pledge[date(2016, 7, 22)] == 30.0 and pledge[date(2016, 7, 25)] == 10.0
    assert pledge[date(2016, 8, 10)] == 10.0 and pledge[date(2016, 8, 11)] == 20.0
    others = [i for i, sym in enumerate(m.symbols) if sym != "S01"]
    assert np.isnan(m.pledge_pct[others]).all()
    # A year later: the change against the quarter a year before.
    later = rows + [
        _filing(date(2017, 3, 31), datetime(2017, 4, 19, 17, 0, tzinfo=IST), 400, promoter="55")
    ]
    m = build_market(
        dataclasses.replace(synthetic_inputs(n_days=400, n_stocks=3), shareholding={"S01": later})
    )
    t = m.days.index(date(2017, 4, 20))
    assert m.pledge_pct[s, t] == 40.0
    assert m.promoter_change[s, t] == -5.0 and m.institution_change[s, t] == 0.0
    # Nothing loaded: the fields are None and nothing else changes.
    assert build_market(base).pledge_pct is None


def test_fund_v2_rejects():
    assert pledge_reject(25.0, "pledged", None, None) is None
    assert pledge_reject(25.01, "pledged", None, None).startswith("25.0% of the promoters' shares")
    assert pledge_reject(10.0, "pledged", 9.99, "pledged") is None
    assert "rising sharply" in pledge_reject(10.0, "pledged", 10.0, "pledged or encumbered")
    v1 = FundScore(
        72.0, 50.0, 22.0, None, {}, ["Not covered yet: ROE, ROCE, debt, cash flow and pledges."]
    )
    v2 = fund_score_v2(v1, known=True, pledge_pct=40.0, basis="pledged or encumbered")
    assert (v2.version, v2.score, v2.quality, v2.valuation) == ("fund-v2", 72.0, 50.0, 22.0)
    assert v2.rejected == "40.0% of the promoters' shares are pledged or encumbered: above 25%."
    assert v2.notes == ["Not covered yet: ROE, ROCE, debt and cash flow."]
    # No shareholding known: nothing rejected, and the notes say pledges weren't checked.
    unknown = fund_score_v2(v1, known=False, pledge_pct=99.0)
    assert unknown.rejected is None and "pledges weren't checked" in unknown.notes[-1]
    # fund-v1's own reject (a qualified audit) stays.
    audited = dataclasses.replace(v1, rejected="Qualified audit opinion on the 2026-03-31 results.")
    assert fund_score_v2(audited, known=True, pledge_pct=0.0).rejected.startswith("Qualified")


def test_a_capital_change_filing_is_the_latest_but_not_a_quarter():
    """Companies file within 10 days of a capital change, dated that day: its figures are
    the newest, but promoters 'selling in 3 of 4 quarters' counts quarter ends only."""
    rows = [
        _filing(date(2025, 9, 30), datetime(2025, 10, 20, tzinfo=IST), 0, promoter="60"),
        _filing(date(2025, 12, 31), datetime(2026, 1, 20, tzinfo=IST), 0, promoter="59"),
        _filing(
            date(2026, 2, 14), datetime(2026, 2, 20, tzinfo=IST), 0, promoter="58"
        ),  # a rights issue
        _filing(date(2026, 3, 31), datetime(2026, 4, 20, tzinfo=IST), 0, promoter="58"),
        _filing(date(2026, 6, 30), datetime(2026, 7, 20, tzinfo=IST), 0, promoter="57"),
    ]
    t = trend(known_quarters(rows, datetime(2026, 3, 1, tzinfo=IST)))
    assert t.latest.quarter_end == date(2026, 2, 14)  # the newest figure, though not a quarter
    full = trend(known_quarters(rows, datetime(2026, 8, 1, tzinfo=IST)))
    # Quarter ends 60 -> 59 -> 58 -> 57: three falls, the capital change not a fourth.
    assert full.selling_quarters == 3
    assert "fell in 3 of the last 4 quarters" in full.flags[0]


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        (["2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"], 0),
        (["2024-12-31", "2025-03-31", "2025-09-30", "2025-12-31"], 2),
        (["2024-03-31", "2024-06-30", "2025-09-30", "2025-12-31"], 1),
        (["2025-02-14"], 0),
    ],
)
def test_missing_quarters_never_count_as_sales(dates, expected):
    rows = [
        _filing(
            date.fromisoformat(d), datetime.fromisoformat(d).replace(tzinfo=IST), 0, str(60 - i)
        )
        for i, d in enumerate(dates)
    ]
    result = trend(rows)
    assert result.selling_quarters == expected
    assert not result.flags


@pytest.mark.parametrize("increase", [30, 100])
def test_pledge_warning_names_the_comparable_measure(increase):
    old = _filing(date(2024, 12, 31), datetime(2025, 1, 10, tzinfo=IST), 0)
    new = _filing(date(2025, 12, 31), datetime(2026, 1, 10, tzinfo=IST), increase)
    mixed = trend([old, dataclasses.replace(new, pledged_shares=0)])
    assert mixed.flags[0].startswith("Pledged or otherwise encumbered shares")
    separate = trend(
        [
            dataclasses.replace(old, pledged_shares=0),
            dataclasses.replace(new, pledged_shares=increase),
        ]
    )
    assert separate.flags[0].startswith("Pledged shares up")

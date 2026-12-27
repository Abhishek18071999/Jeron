from dataclasses import replace
from datetime import date, datetime

from app.api.discovery import Candidate, analyze, peer_groups
from app.fundamentals.score import Quarter
from app.signals.build import IST


def history():
    return [
        Quarter(
            date(y, m, 30 if m in (6, 9) else 31),
            datetime(2026, 1, 1, tzinfo=IST),
            True,
            100 if y == 2024 else 110,
            10 if y == 2024 else 22,
            1 if y == 2024 else 2,
            None,
            None,
            None,
            None,
            ocf_ytd=48 if m == 3 else None,
        )
        for y in [2024, 2025]
        for m in [3, 6, 9, 12]
    ]


def test_growth_excludes_gaps_and_scope_changes():
    day = date(2026, 1, 10)
    qs = history()
    r = analyze("A", "IT", day, qs)
    assert round(r.sales, 4) == 0.1 and r.earnings == 1 and r.margin_change == 10
    # April to March includes three quarters at 10 and one at 22.
    assert r.conversion == 48 / 52
    assert analyze("A", "IT", day, qs[1:]).sales is None
    assert analyze("A", "IT", day, [replace(qs[0], consolidated=False), *qs[1:]]).sales is None
    assert analyze("A", "IT", date(2027, 1, 1), qs).sales is None
    lender = analyze("A", "Finance", day, [replace(q, financial=True) for q in qs])
    assert lender.conversion is None and lender.leverage is None and lender.margin_change is None


def test_peer_medians_exclude_self_other_periods_and_financials():
    rows = [
        Candidate(symbol=str(i), sector="IT", financial=False, period=date(2025, 12, 31), sales=i)
        for i in range(4)
    ]
    rows.extend(
        [
            rows[0].model_copy(update={"period": date(2025, 9, 30)}),
            rows[0].model_copy(update={"financial": True}),
        ]
    )
    peer_groups(rows)
    assert rows[0].median_sales == 2 and rows[3].median_sales == 1
    assert rows[4].median_sales is None and rows[5].peers == 0

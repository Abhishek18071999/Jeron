from dataclasses import replace

from app.fundamentals.working_capital import review
from tests.test_fundamentals import _quarters


def test_aligned_balance_and_revenue():
    qs = _quarters(8, grow=0)
    qs[-5] = replace(qs[-5], inventory=10, receivables=100)
    qs[-1] = replace(
        qs[-1], current_assets=100, current_liabilities=50, inventory=11, receivables=120
    )
    day = qs[-1].period_end
    notes, warnings = review(qs, day)
    assert "2.00x" in notes[0] and "Inventory" in notes[1]
    assert len(warnings) == 1 and "receivables" in warnings[0]
    assert not review(qs[1:], day)[1]
    assert not review([replace(qs[0], consolidated=False), *qs[1:]], day)[1]
    assert review([*qs[:-1], replace(qs[-1], financial=True)], day) == ([], [])
    assert not review(qs, day.replace(year=day.year + 2))[0]

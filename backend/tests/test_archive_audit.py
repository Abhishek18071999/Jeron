from datetime import date

import pytest

from app.backtest.archive_audit import compare, read_tri


def sample():
    return [
        dict(date=f"{year}-01-01", equity=value, sweep=100, benchmark=100)
        for year, value in enumerate([100, 110, 99], 2023)
    ]


def test_holdout_includes_first_return():
    test, hold = compare(sample(), date(2025, 1, 1))
    assert float(test[-1]) == pytest.approx(10, abs=0.03)
    assert float(hold[-1]) == pytest.approx(-10, abs=0.03)
    tri = {date.fromisoformat(r["date"]): r["equity"] for r in sample()}
    assert compare(sample(), date(2025, 1, 1), tri)[1][-1] == "0.00"


def test_bad_inputs():
    with pytest.raises(ValueError, match="Missing TRI"):
        compare(sample(), date(2025, 1, 1), {})
    with pytest.raises(ValueError, match="increasing"):
        compare(sample()[::-1], date(2025, 1, 1))
    rows = sample()
    rows[1]["equity"] = float("nan")
    with pytest.raises(ValueError, match="Invalid"):
        compare(rows, date(2025, 1, 1))


def test_duplicate_tri(tmp_path):
    path = tmp_path / "index.csv"
    path.write_text("date,close\n2024-01-01,10\n2024-01-01,11\n")
    with pytest.raises(ValueError, match="Duplicate"):
        read_tri(path)

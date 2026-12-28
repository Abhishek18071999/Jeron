from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np

from app.backtest.multiples import Counts, cohorts


def test_missing_exits_never_become_winners():
    r = Counts()
    for x in [0, float("nan"), 9, 20, 50, 100]:
        r.observe(10, x)
    assert r == Counts(6, 2, 1, 3, 2, 1)


def test_use_signal_day_members_and_next_open_without_hindsight():
    d = date(2021, 1, 1)
    m = SimpleNamespace(
        days=[d + timedelta(days=i - 252) for i in range(255)],
        universe=np.zeros((3, 255), bool),
        quality_fail=np.zeros(255, bool),
        open=np.ones((3, 255)),
        close=np.ones((3, 255)),
        fund_score=np.full((3, 255), np.nan),
    )
    m.universe[:2, 252] = True
    m.fund_score[0, 252] = 60
    m.fund_score[1, 253] = 90
    m.open[:, 253] = 10
    m.close[:, 254] = [20, np.nan, 100]
    result = cohorts(m, 2)
    assert result[d, "all"] == Counts(2, 1, 0, 1, 0, 0)
    assert result[d, "unknown"].unavailable == 1
    assert result[d, "60+"].doubled == 1
    assert not cohorts(m, 3)
    m.quality_fail[254] = True
    assert cohorts(m, 2)[d, "all"].unavailable == 2

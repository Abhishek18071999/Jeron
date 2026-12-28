"""Historical India price multiples. Offline research, no orders or saved scores."""

from dataclasses import dataclass
from datetime import date
from math import isfinite

import numpy as np

from app.backtest.market import Market


@dataclass
class Counts:
    eligible: int = 0
    unavailable: int = 0
    down: int = 0
    doubled: int = 0
    fivefold: int = 0
    tenfold: int = 0

    def observe(self, start: float, end: float) -> None:
        self.eligible += 1
        if not (isfinite(start) and start > 0 and isfinite(end) and end > 0):
            self.unavailable += 1
            return
        ratio = end / start
        self.down += int(ratio < 1)
        self.doubled += int(ratio >= 2)
        self.fivefold += int(ratio >= 5)
        self.tenfold += int(ratio >= 10)


def cohorts(m: Market, horizon: int = 756) -> dict[tuple[date, str], Counts]:
    """First January close after a year of warmup. Buy at next open.
    Evaluate exactly horizon sessions including entry. Missing exits stay in denominator.
    """
    if horizon < 1:
        raise ValueError("Positive session count required")
    out: dict[tuple[date, str], Counts] = {}
    for t in range(252, len(m.days) - horizon):
        day = m.days[t]
        if day.month != 1 or day.year == m.days[t - 1].year or m.quality_fail[t]:
            continue
        end = t + horizon
        for s in np.flatnonzero(m.universe[:, t]):
            score = float(m.fund_score[s, t]) if m.fund_score is not None else float("nan")
            group = "unknown" if not isfinite(score) else "60+" if score >= 60 else "below60"
            start = float(m.open[s, t + 1]) if not m.quality_fail[t + 1] else float("nan")
            finish = float(m.close[s, end]) if not m.quality_fail[end] else float("nan")
            for label in ("all", group):
                out.setdefault((day, label), Counts()).observe(start, finish)
    return out


def main() -> None:
    import csv
    import sys
    from dataclasses import astuple, fields

    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.backtest.job import load_inputs
    from app.backtest.market import build_market
    from app.config import get_settings
    from app.db import get_engine
    from app.markets import Market as Region

    if get_settings().market != Region.IN:
        raise SystemExit("India only")
    with Session(get_engine()) as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        inputs = load_inputs(db)
    market = build_market(inputs)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["observation", "group", *(f.name for f in fields(Counts))])
    for (day, label), row in sorted(cohorts(market).items()):
        writer.writerow([day, label, *astuple(row)])


if __name__ == "__main__":
    main()
